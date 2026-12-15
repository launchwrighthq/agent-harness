"""Compare each old spec under the agent-harness v0.8.4 parser and the current engine.

    ah spec compat [--all | <file> ...]

It renders each source twice: with the frozen v0.8.4 parser and with the current engine and the
project extensions. A finding is a word that only the v0.8.4 page shows, or a refusal of either
engine. A note is a count of headings, tables, code blocks, list items or images that differs:
the engine reads CommonMark, so a count can change for a good reason, and a person reads it. It
prints one line per finding and per note and a count line, and exits 1 on any finding. The word
check is the one of `ah spec verify`.
"""

from __future__ import annotations

import sys
from pathlib import Path

from agent_harness import config
from agent_harness.spec import compat_v084, layout, render, verify
from agent_harness.spec.extensions import Registry

USAGE = "usage: ah spec compat --all | <file.md> [<file.md> ...]"
# The constructs whose count a note compares. `div.code` is a div with the class `code`, and a
# code group with `data-blocks="<n>"` counts as n code blocks.
CONSTRUCTS = ("h2", "h3", "h4", "table", "div.code", "li", "img")
SHOWN = 20
# The tags that add no space to the text: the token spans of a coloured code block.
INLINE_TAGS = frozenset({"span"})


class Constructs(verify.VisibleText):
    """The visible text of a page and the count of each construct outside the hidden parts.

    A `span` adds no space, so a coloured token inside `app.get` keeps one word. Every other
    tag adds one, as in `ah spec verify`."""

    def __init__(self) -> None:
        super().__init__()
        self.counts = dict.fromkeys(CONSTRUCTS, 0)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if not self.hidden:
            values = dict(attrs)
            classes = (values.get("class") or "").split()
            key = "div.code" if tag == "div" and "code" in classes else tag
            blocks = values.get("data-blocks") or ""
            if key in self.counts:
                self.counts[key] += int(blocks) if key == "div.code" and blocks.isdigit() else 1
        self.hidden += tag in verify.HIDDEN
        if tag not in INLINE_TAGS:
            self.parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag in verify.HIDDEN and self.hidden:
            self.hidden -= 1
        if tag not in INLINE_TAGS:
            self.parts.append(" ")


def read_page(page: str) -> tuple[dict[str, int], dict[str, int]]:
    """The words of the visible text of `page` and the count of each construct."""
    body = verify.BODY_RE.search(page)
    if body:
        page = page[page.find(">", body.start()) + 1 :]
    parser = Constructs()
    parser.feed(page)
    parser.close()
    return verify.words("".join(parser.parts)), parser.counts


def page_findings(old: str, new: str) -> tuple[list[str], list[str]]:
    """The findings and the notes of the v0.8.4 page and the current page of one source: the
    words that only the v0.8.4 page shows, then each construct whose count differs."""
    before, old_counts = read_page(old)
    after, new_counts = read_page(new)
    lost = sorted(w for w in before if w not in after and w not in verify.HEADER_WORDS)
    found: list[str] = []
    if lost:
        more = f" and {len(lost) - SHOWN} more" if len(lost) > SHOWN else ""
        found.append(f"words only v0.8.4 shows: {', '.join(lost[:SHOWN])}{more}")
    notes = [
        f"{construct} {old_counts[construct]} -> {new_counts[construct]}"
        for construct in CONSTRUCTS
        if old_counts[construct] != new_counts[construct]
    ]
    return found, notes


def check_source(
    src: str, spec_layout: layout.Layout, base: Path, placeholder: bool, registry: Registry
) -> tuple[list[str], list[str]]:
    """The finding lines and the note lines of one source, each of them names the source."""
    try:
        markdown = (base / src).read_text(encoding="utf-8", errors="replace")
        asset_check, asset_source = render.asset_hooks(src, spec_layout, base, [])
    except OSError as error:
        return [f"{src}: cannot read the source: {error.strerror or error}"], []
    except render.SpecError as error:
        return [f"{src}: {error}"], []
    shell = render.TEMPLATE.read_text(encoding="utf-8")
    found: list[str] = []
    old = new = None
    try:
        old = compat_v084.render_page(
            markdown, src, shell, spec_layout, asset_check, [] if placeholder else None,
            asset_source,
        )
    except compat_v084.SpecError as error:
        found.append(f"{src}: v0.8.4 refuses it: {error}")
    try:
        new, _ = render.render_with_template(
            markdown, src, shell, spec_layout, asset_check, [] if placeholder else None,
            asset_source, render.fresh(registry, strict=False),
        )
    except render.SpecError as error:
        found.append(f"{src}: the engine refuses it: {error}")
    if old is None or new is None:
        return found, []
    words, counts = page_findings(old, new)
    return found + [f"{src}: {line}" for line in words], [f"note: {src}: {n}" for n in counts]


def main(argv: list[str]) -> int:
    args = list(argv)
    if not args or (args != ["--all"] and any(arg.startswith("-") for arg in args)):
        print(USAGE, file=sys.stderr)
        return 2
    cfg = config.load()
    spec_layout = layout.from_config(cfg)
    placeholder = render.placeholder_mode(cfg)
    registry = render.load_registry(cfg, None)
    if registry is None:
        return 1
    base = Path.cwd()
    sources = spec_layout.sources(base) if args == ["--all"] else args
    findings = notes = flagged = 0
    for src in sources:
        found, noted = check_source(src, spec_layout, base, placeholder, registry)
        for line in (*found, *noted):
            print(line)
        findings += len(found)
        notes += len(noted)
        flagged += bool(found or noted)
    print(f"compat: {findings} findings and {notes} notes in {flagged} of {len(sources)} specs")
    return 1 if findings else 0
