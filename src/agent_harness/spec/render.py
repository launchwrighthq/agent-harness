"""Render a spec Markdown file into the HTML review page.

    ah spec render [--strict] docs/specs/<name>.md [--out docs/specs/dist/review]

This module reads the header block above the first `##`, fills the page template, checks the
assets and runs the command. `agent_harness.spec.markdown` parses the body. docs/spec.md ("The
renderer") lists the language. A refusal is a `SpecError` that names the file and the 1-based
line. The header regexes copy JavaScript: `\\s` is the JavaScript whitespace set and `.` stops at
the four JavaScript line terminators. The page goes to the `out` folder (`dist`) of the spec
folder, and any `archive/` is mirrored there.
"""

from __future__ import annotations

import dataclasses
import functools
import os
import re
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import NoReturn

from agent_harness import HarnessError, config
from agent_harness.spec import board, repos
from agent_harness.spec.blocks import tabs
from agent_harness.spec.extension_loader import build_registry
from agent_harness.spec.extensions import (
    AssetCheck,
    Assets,
    AssetSource,
    ExtensionError,
    Registry,
)
from agent_harness.spec.html import esc
from agent_harness.spec.layout import Domain, Layout
from agent_harness.spec.markdown import (
    IMAGE_RE,
    MD_LINK_RE,
    Context,
    Dialect,
    SpecError,
    TocEntry,
    image_problem,
    inline,
    js_re,
    js_trim,
    link_problem,
    plain,
    render_body,
    slug,
)

__all__ = ["SpecError", "TocEntry", "esc", "inline", "slug"]

TEMPLATE = Path(__file__).resolve().parent / "spec-template.html"

# The statuses that `.claude/rules/lw/spec-format.md` defines: the active ones, then the settled.
STATUS_VALUES = (
    "draft",
    "approved",
    "in-progress",
    "analysis",
    "blocked",
    "implemented",
    "superseded-by",
    "abandoned",
    "answered",
)

# The chip of these statuses reads as live. The others read as not final. `tested` is a QA
# report whose pass is done.
LIVE_STATUSES = frozenset({"approved", "in-progress", "implemented", "tested"})

HEADER_FIELD_RE = js_re(r"^(Date|Status|Subject|Range):\s*(<DOT>*)\Z")
# `Status:` on a clean field line, in a sentence with prose after it, or in an HTML comment.
STATUS_TOKEN_RE = js_re(r"\bStatus:\s*([a-z-]+)([^\n]*)", re.IGNORECASE)
STATUS_WORD_RE = js_re(r"\bStatus:", re.IGNORECASE)
COMMENT_LINE_RE = js_re(r"^\s*<!--<DOT>*-->\s*\Z")
TAIL_COMMENT_RE = js_re(r"-->\s*\Z")
DATE_PREFIX_RE = js_re(r"^(\d{4}-\d{2}-\d{2})-")
TITLE_RE = js_re(r"^#\s")
# A header line that opens a block: a list item, an image, a table, a quote or a fence. The
# standfirst is one paragraph of prose, so the body starts at such a line.
HEADER_BLOCK_RE = re.compile(r"^ {0,3}(?:[-*+]\s|\d{1,9}[.)]\s|!\[|\||>|```|~~~)")
EXTENSION_RE = js_re(r"\.[^./]*\Z")
# A tag that carries the group attribute. Code text that shows such a tag holds `&lt;`.
GROUP_MARKUP_RE = re.compile(rf'<[a-z]+ [^>]*{re.escape(tabs.GROUP_ATTR)}="')

PLACEHOLDERS = (
    "{{NAV}}",
    "{{BODY}}",
    "{{TITLE}}",
    "{{DATE}}",
    "{{STATUS}}",
    "{{SUBJECT}}",
    "{{RANGE}}",
    "{{STANDFIRST}}",
    "{{KIND}}",
    "{{KIND_CLASS}}",
    "{{SOURCE}}",
    "{{WORDMARK}}",
    "{{FOOTER}}",
    "{{EXTENSION_CSS}}",
    "{{EXTENSION_SCRIPT}}",
)
STATUS_SLOT = '<li class="chip">{{STATUS}}</li>'
SUBJECT_SLOT = '<li class="chip">{{SUBJECT}}</li>'
RANGE_SLOT = '<li class="chip">{{RANGE}}</li>'
# One pass over the template, so a value that holds literal `{{X}}` text reaches the page as it
# is. The three chip alternatives come first, so they take the whole `<li>` at that position.
PLACEHOLDER_RE = re.compile(
    "|".join(re.escape(slot) for slot in (STATUS_SLOT, SUBJECT_SLOT, RANGE_SLOT))
    + r"|\{\{(\w+)\}\}",
    re.ASCII,
)


@dataclass(frozen=True)
class Head:
    title: str
    date: str
    status: str
    status_text: str
    subject: str | None
    range: str | None
    standfirst: str


@dataclass(frozen=True)
class HeadFields:
    """The H1 and the fields of a header, and the header lines that they take."""

    title: str
    date: str
    status: str
    status_text: str
    subject: str | None
    range: str | None
    consumed: frozenset[int]


def _posix(path: str) -> str:
    return path.replace("\\", "/")


def _basename(path: str) -> str:
    return path.rstrip("/").rsplit("/", 1)[-1]


def domain_of(source: str, layout: Layout) -> Domain:
    """The spec folder of `source`: the longest folder of the layout that holds it. A source
    outside every folder has no kind, so it fails."""
    found = layout.domain_at(source)
    if found is None:
        listed = ", ".join(f"{folder}/" for folder in layout.dirs)
        raise SpecError(f"{source}: not under {listed}, so it has no document kind")
    return found


def dist_for(source: str, layout: Layout) -> str:
    """The page of `source`: `docs/specs/a.md` gives `docs/specs/dist/a.html`."""
    domain_of(source, layout)
    inserted = layout.folder_re().sub(lambda m: f"{m.group(0)}{layout.out}/", _posix(source), 1)
    return EXTENSION_RE.sub("", inserted, 1) + ".html"


def source_for(page: str, layout: Layout) -> str:
    """The source of a page: the inverse of `dist_for` for a `.md` source."""
    names = "|".join(re.escape(folder) for folder in layout.longest_first())
    out = re.escape(layout.out)
    page = re.sub(rf"(/(?:{names})/){out}/", r"\1", page, count=1)
    return re.sub(r"\.html\Z", ".md", page, count=1)


def inside_out(dst: str, layout: Layout) -> bool:
    """Whether `dst` sits inside an `out` folder. The renderer writes nowhere else."""
    return re.search(rf"(?:^|/){re.escape(layout.out)}/", _posix(dst)) is not None


def asset_prefix_for(source: str, layout: Layout) -> str:
    """The `../` walk from the page back to the folder's `assets/`."""
    domain = domain_of(source, layout)
    posix = _posix(source)
    relative = posix[posix.find(f"{domain.dir}/") + len(domain.dir) + 1 :]
    return "../" * len(relative.split("/"))


def asset_folder(source: str, layout: Layout) -> str:
    """The spec folder whose `assets/` the images of `source` live in."""
    domain = domain_of(source, layout)
    posix = _posix(source)
    return posix[: posix.find(f"{domain.dir}/") + len(domain.dir)]


def check_images(
    line: str,
    fail: Callable[[str], NoReturn],
    asset_check: AssetCheck | None = None,
    warn: Callable[[str], None] | None = None,
) -> None:
    """Fail on the first image or link of the line that `image_problem`, `asset_check` or
    `link_problem` refuses. With `warn`, an image that `asset_check` refuses goes to `warn`."""
    for match in IMAGE_RE.finditer(line):
        problem = image_problem(match.group(2))
        if problem:
            fail(problem)
        missing = asset_check(match.group(2)) if asset_check is not None else None
        if missing and warn is not None:
            warn(missing)
        elif missing:
            fail(missing)
    for match in MD_LINK_RE.finditer(IMAGE_RE.sub("", line)):
        problem = link_problem(match.group(2))
        if problem:
            fail(problem)


def head_fields(header: list[str], source: str, domain: Domain) -> HeadFields:
    """The H1 and the fields of the header lines. The fields are searched across all of them,
    because a spec can write `Status:` above its title."""
    title_index = next((n for n, line in enumerate(header) if TITLE_RE.search(line)), -1)
    if title_index == -1:
        raise SpecError(f"{source}: missing a '# H1' at the top of the file")
    fields: dict[str, str] = {}
    consumed = {title_index}
    for n, line in enumerate(header):
        match = HEADER_FIELD_RE.search(line)
        if match:
            fields.setdefault(match.group(1), js_trim(match.group(2)))
            consumed.add(n)
    date = fields.get("Date")
    if date is None:
        prefix = DATE_PREFIX_RE.search(_basename(source))
        date = prefix.group(1) if prefix else None
    if date is None:
        raise SpecError(
            f"{source}: missing 'Date:' below the H1, and '{_basename(source)}' has no "
            "YYYY-MM-DD- prefix"
        )
    status_match = (
        STATUS_TOKEN_RE.search(f"Status: {fields['Status']}") if "Status" in fields else None
    )
    if not status_match:
        status_match = STATUS_TOKEN_RE.search("\n".join(header))
        for n, line in enumerate(header):
            if STATUS_WORD_RE.search(line) and COMMENT_LINE_RE.search(line):
                consumed.add(n)
    if not status_match:
        raise SpecError(f"{source}: missing 'Status:' below the H1")
    token = status_match.group(1).lower()
    allowed = domain.statuses or STATUS_VALUES
    if token not in allowed:
        raise SpecError(
            f"{source}: Status '{token}' is not one of {', '.join(allowed)} for a document "
            f"in {domain.dir}/"
        )
    # `superseded-by` keeps the path after it. Any other status is one word.
    tail = js_trim(TAIL_COMMENT_RE.sub("", status_match.group(2), 1))
    status_text = f"{token} {tail}" if token == "superseded-by" and tail else token
    title = js_trim(header[title_index][1:])
    return HeadFields(
        title, date, token, status_text, fields.get("Subject"), fields.get("Range"),
        frozenset(consumed),
    )


def standfirst_text(
    header: list[str],
    fields: HeadFields,
    source: str,
    asset_check: AssetCheck | None = None,
    warnings: list[str] | None = None,
) -> tuple[str, int]:
    """The standfirst Markdown, its paragraphs joined, and the 1-based line of its first line.
    Each line passes the image and link checks first."""
    paragraphs: list[str] = []
    current: list[str] = []
    first = 0
    for n, line in enumerate(header):
        if n in fields.consumed:
            continue

        def fail(message: str, n: int = n) -> NoReturn:
            raise SpecError(f"{source}:{n + 1}: {message}")

        def warn(message: str, n: int = n) -> None:
            assert warnings is not None
            warnings.append(f"{source}:{n + 1}: {message}")

        check_images(line, fail, asset_check, None if warnings is None else warn)
        if js_trim(line):
            first = first or n + 1
            current.append(js_trim(line))
        elif current:
            paragraphs.append(" ".join(current))
            current = []
    if current:
        paragraphs.append(" ".join(current))
    return " ".join(paragraphs), first


def builtin_dialect(strict: bool = False) -> Dialect:
    """A dialect with the built-in parts only, for a caller with no project config."""
    return Dialect(build_registry(Path.cwd(), ""), strict=strict)


def parse_head(
    lines: list[str],
    source: str,
    layout: Layout,
    asset_check: AssetCheck | None = None,
    warnings: list[str] | None = None,
    asset_source: AssetSource | None = None,
    dialect: Dialect | None = None,
) -> tuple[Head, int]:
    """The H1, the fields and the standfirst, and the index of the first body line. The header
    is everything above the first `##`. Its first block line and the lines after it start the
    body."""
    end = next((n for n, line in enumerate(lines) if line.startswith("##")), len(lines))
    fields = head_fields(lines[:end], source, domain_of(source, layout))
    end = next(
        (
            n
            for n, line in enumerate(lines[:end])
            if n not in fields.consumed and HEADER_BLOCK_RE.match(line)
        ),
        end,
    )
    header = lines[:end]
    text, line = standfirst_text(header, fields, source, asset_check, warnings)
    missing = None if warnings is None else asset_check
    prefix = asset_prefix_for(source, layout)
    standfirst = inline(text, prefix, missing, asset_source, dialect, source, line)
    head = Head(
        fields.title,
        fields.date,
        fields.status,
        fields.status_text,
        fields.subject,
        fields.range,
        standfirst,
    )
    return head, end


def extension_fills(body: str, registry: Registry) -> tuple[str, str]:
    """The CSS and the script of the parts that the page uses, with the tab switch when an
    element of the body carries the group attribute."""
    grouped = GROUP_MARKUP_RE.search(body) is not None
    css = [tabs.CSS] if grouped else []
    script = [tabs.SCRIPT] if grouped else []
    css += [registry.css()] if registry.css() else []
    script += [registry.script()] if registry.script() else []
    return "\n".join(css), "\n".join(script)


def render_with_template(
    markdown: str,
    source: str,
    shell: str,
    layout: Layout,
    asset_check: AssetCheck | None = None,
    warnings: list[str] | None = None,
    asset_source: AssetSource | None = None,
    dialect: Dialect | None = None,
) -> tuple[str, int]:
    """The page for `markdown` in `shell`, and its number of `##` sections.

    With a `warnings` list, an image that `asset_check` refuses renders as a placeholder box
    and adds one line to the list. `dialect` holds the extensions and gets the dialect
    warnings. Without it, the page has the built-in parts only."""
    missing = [slot for slot in PLACEHOLDERS if slot not in shell]
    if missing:
        raise SpecError(f"{TEMPLATE}: missing {', '.join(missing)} placeholder(s)")

    dialect = dialect or builtin_dialect()
    domain = domain_of(source, layout)
    lines = markdown.split("\n")
    head, start = parse_head(lines, source, layout, asset_check, warnings, asset_source, dialect)
    prefix = asset_prefix_for(source, layout)
    assets = Assets(prefix, asset_check, asset_source, warnings is not None)
    body, toc = render_body(lines[start:], Context(source, start, assets, dialect, warnings))
    nav = "".join(
        f'<li><a href="#{entry.anchor}"><span class="n">{entry.eyebrow}</span>'
        f"{esc(plain(entry.title))}</a></li>"
        for entry in toc
    )
    css, script = extension_fills(body, dialect.registry)
    values = {
        "NAV": nav,
        "BODY": body,
        "TITLE": esc(head.title),
        "DATE": esc(head.date),
        "STATUS": esc(head.status_text),
        "SUBJECT": "" if head.subject is None else esc(head.subject),
        "RANGE": "" if head.range is None else esc(head.range),
        "STANDFIRST": head.standfirst,
        "KIND": esc(domain.label),
        "KIND_CLASS": f"kind-{domain.kind}",
        "SOURCE": esc(source),
        "WORDMARK": esc(layout.wordmark),
        "FOOTER": esc(layout.footer),
        "EXTENSION_CSS": css,
        "EXTENSION_SCRIPT": script,
    }
    return fill_template(shell, head, values), len(toc)


def fill_template(shell: str, head: Head, values: dict[str, str]) -> str:
    chip = "chip is-live" if head.status in LIVE_STATUSES else "chip"
    chips = {
        STATUS_SLOT: f'<li class="{chip}">{values["STATUS"]}</li>',
        SUBJECT_SLOT: "" if head.subject is None else f'<li class="chip">{values["SUBJECT"]}</li>',
        RANGE_SLOT: "" if head.range is None else f'<li class="chip">{values["RANGE"]}</li>',
    }

    def fill(match: re.Match[str]) -> str:
        whole = match.group(0)
        if whole in chips:
            return chips[whole]
        name = match.group(1)
        if name not in values:
            raise SpecError(f"{TEMPLATE}: {{{{{name}}}}} has no substitution")
        return values[name]

    return PLACEHOLDER_RE.sub(fill, shell)


def render(
    markdown: str,
    source: str,
    layout: Layout,
    asset_check: AssetCheck | None = None,
    warnings: list[str] | None = None,
    asset_source: AssetSource | None = None,
    dialect: Dialect | None = None,
) -> tuple[str, int]:
    shell = TEMPLATE.read_text(encoding="utf-8")
    return render_with_template(
        markdown, source, shell, layout, asset_check, warnings, asset_source, dialect
    )


MISSING_ASSETS = ("refuse", "placeholder")


def placeholder_mode(cfg: config.Config) -> bool:
    """Whether `specs.missingAssets` asks for a placeholder in place of a refusal."""
    mode = cfg.get("specs.missingAssets")
    if mode not in MISSING_ASSETS:
        raise HarnessError(
            f"specs.missingAssets must be one of {', '.join(MISSING_ASSETS)}, got {mode!r}"
        )
    return bool(mode == "placeholder")


def checkout_registry(cfg: config.Config) -> Registry:
    """The built-in parts and the parts of the folder that `specs.extensions` of `cfg` names.
    `Registry.notes` holds one `note:` line per replaced built-in. A folder that fails raises
    `ExtensionError` at line 0."""
    return build_registry(cfg.root, str(cfg.get("specs.extensions") or ""))


def checkout_dialect(cfg: config.Config, strict: bool = False) -> Dialect:
    """A dialect for one `render_file` call with the parts of `checkout_registry`. It raises
    as `checkout_registry` does."""
    return fresh(checkout_registry(cfg), strict)


def load_registry(cfg: config.Config, src: str | None) -> Registry | None:
    """The parts of `checkout_registry`, after one `note:` line per replaced built-in. A folder
    that fails prints its refusal and gives None."""
    try:
        registry = checkout_registry(cfg)
    except ExtensionError as error:
        print(f"{src}: {error.message}" if src else error.message, file=sys.stderr)
        return None
    for note in registry.notes:
        print(note, file=sys.stderr)
    return registry


def _tracked(dst: str, cwd: Path | None) -> bool:
    """Whether git already tracks `dst`, which makes it a hand-written page. git runs in the
    nearest folder of `dst` that exists, so a page in a nested repository asks that one."""
    full = Path(os.path.abspath((cwd or Path.cwd()) / dst))
    folder = repos.nearest_folder(full.parent)
    try:
        done = subprocess.run(
            ["git", "ls-files", "--error-unmatch", "--", os.path.relpath(full, folder)],
            cwd=folder,
            capture_output=True,
            check=False,
        )
    except FileNotFoundError:
        return False
    return done.returncode == 0


def asset_hooks(
    src: str, layout: Layout, base: Path, board_warnings: list[str] | None = None
) -> tuple[AssetCheck, AssetSource]:
    """The asset check and the board source of `src`. With a `board_warnings` list, a board
    with a linked file that the page cannot hold adds one line to it. Without the list, the
    check refuses such a board."""
    folder = asset_folder(src, layout)

    @functools.cache
    def board_of(url: str) -> tuple[str | None, str | None]:
        """The page `src` of a board that links picture files, and why it has none."""
        if not url.lower().endswith(".svg") or not (base / folder / url).is_file():
            return None, None
        try:
            return board.page_source(base, folder, url), None
        except board.BoardError as error:
            if board_warnings is not None:
                board_warnings.append(f"{src}: {error}")
            return None, str(error)

    def asset_check(url: str) -> str | None:
        if (base / folder / url).is_file():
            return board_of(url)[1] if board_warnings is None else None
        return f"the image {url} has no file at {folder}/{url}"

    return asset_check, lambda url: board_of(url)[0]


def render_file(
    src: str,
    layout: Layout,
    dst: str | None = None,
    cwd: Path | None = None,
    warnings: list[str] | None = None,
    board_warnings: list[str] | None = None,
    dialect: Dialect | None = None,
) -> tuple[str, int]:
    """Render `src` to `dst`, or to its derived page. Paths resolve against `cwd`.

    Returns the page path as given or derived, and the number of sections. With a `warnings`
    list, an image with no file renders as a placeholder box and adds one line to the list.
    With a `board_warnings` list, a board with a linked file that the page cannot hold keeps
    its plain `<img src>` and adds one line to the list. Without the list, such a board refuses.
    `dialect` holds the block kinds, inline marks and lexers, and gets the dialect warnings.
    `checkout_dialect(config.load(root))` gives the one of a checkout. Without it, the page has
    the built-in parts only.
    """
    page = dst if dst is not None else dist_for(src, layout)
    if not inside_out(page, layout):
        raise SpecError(
            f"{page}: a rendered page belongs under its domain's {layout.out}/, and this path is "
            f"outside one. Pass no destination and it is derived, or name one inside a "
            f"{layout.out}/."
        )
    if _tracked(page, cwd):
        raise SpecError(
            f"{page}: already tracked by git; rendering would overwrite a hand-written page. "
            "If it should now be generated, `git rm` it first; "
            "otherwise render to a different path."
        )
    base = cwd or Path.cwd()
    try:
        markdown = (base / src).read_text(encoding="utf-8", errors="replace")
    except OSError as error:
        raise SpecError(f"{src}: {error.strerror or error}") from error
    asset_check, asset_source = asset_hooks(src, layout, base, board_warnings)
    html, sections = render(markdown, src, layout, asset_check, warnings, asset_source, dialect)
    target = base / page
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("w", encoding="utf-8", newline="") as out:
            out.write(html)
    except OSError as error:
        raise SpecError(f"{src}: cannot write {page}: {error.strerror or error}") from error
    return page, sections


USAGE = "usage: ah spec render [--strict] <file.md> [--out <dir>] | --all"


def refusal_line(src: str, error: SpecError) -> str:
    """The line of one refusal of `--all`: it names `src` and never comes out empty."""
    text = str(error).strip() or f"{type(error).__name__} gave no reason"
    return text if text.startswith(src) else f"{src}: {text}"


def warning_lines(
    warnings: list[str], board_warnings: list[str] | None = None, dialect: list[str] | None = None
) -> list[str]:
    """The line of each missing image, then of each board problem, then of each dialect
    warning, such as an unknown inline mark."""
    boards = board_warnings or []
    return [
        *(f"warning: {line}; the page shows a placeholder" for line in warnings),
        *(f"warning: {line}; the page shows the board file as it is" for line in boards),
        *(f"warning: {line}" for line in dialect or []),
    ]


def fresh(registry: Registry, strict: bool) -> Dialect:
    """A dialect for one render: the parts of `registry` and no use recorded yet."""
    return Dialect(dataclasses.replace(registry, used=[]), strict=strict)


def render_all(
    layout: Layout,
    cwd: Path,
    placeholder: bool = False,
    strict: bool = False,
    registry: Registry | None = None,
) -> int:
    """Render every source of every spec folder. A refused source does not stop the rest."""
    found = layout.sources(cwd)
    parts = registry if registry is not None else build_registry(cwd, "")
    written = 0
    for src in found:
        warnings: list[str] | None = [] if placeholder else None
        boards: list[str] | None = None if strict else []
        dialect = fresh(parts, strict)
        try:
            page, sections = render_file(
                src, layout, cwd=cwd, warnings=warnings, board_warnings=boards, dialect=dialect
            )
        except SpecError as error:
            print(refusal_line(src, error), file=sys.stderr)
            continue
        for line in warning_lines(warnings or [], boards, dialect.warnings):
            print(line, file=sys.stderr)
        written += 1
        print(f"wrote {page} ({sections} sections)")
    print(f"rendered {written} of {len(found)} specs")
    return 0 if written == len(found) else 1


def main(argv: list[str], layout: Layout) -> int:
    args = list(argv)
    cfg = config.load()
    placeholder = placeholder_mode(cfg)
    strict = "--strict" in args
    if strict:
        args.remove("--strict")
        placeholder = False
    if args == ["--all"]:
        parts = load_registry(cfg, None)
        return 1 if parts is None else render_all(layout, Path.cwd(), placeholder, strict, parts)
    out_dir: str | None = None
    if "--out" in args:
        at = args.index("--out")
        if at + 1 >= len(args):
            print(USAGE, file=sys.stderr)
            return 2
        out_dir = args[at + 1]
        del args[at : at + 2]
    if len(args) != 1 or args[0].startswith("-"):
        print(USAGE, file=sys.stderr)
        return 2
    src = args[0]
    dst: str | None = None
    if out_dir is not None:
        stem = EXTENSION_RE.sub("", _basename(src))
        dst = f"{out_dir.rstrip('/')}/{stem}.html"
    registry = load_registry(cfg, src)
    if registry is None:
        return 1
    warnings: list[str] | None = [] if placeholder else None
    boards: list[str] | None = None if strict else []
    dialect = fresh(registry, strict)
    try:
        page, sections = render_file(
            src, layout, dst, warnings=warnings, board_warnings=boards, dialect=dialect
        )
    except SpecError as error:
        print(str(error), file=sys.stderr)
        return 1
    for line in warning_lines(warnings or [], boards, dialect.warnings):
        print(line, file=sys.stderr)
    print(f"wrote {page} ({sections} sections)")
    return 0
