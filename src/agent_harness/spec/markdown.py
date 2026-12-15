"""The body of a spec source: CommonMark with GitHub tables and strikethrough, plus the dialect.

The vendored markdown-it-py wheel parses the text as standard CommonMark. Raw HTML, indented
code, headings by underline and entities stay off. A fence goes to a block kind or to the code
block of `agent_harness.spec.blocks.code`. An inline mark `:name[text]{key="value"}` goes to the
registry. The walk writes the page markup of each construct.
"""

from __future__ import annotations

import functools
import importlib
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, NoReturn, TypeVar


def _vendor_on_path() -> None:
    vendor = Path(__file__).resolve().parents[3] / "vendor"
    for wheel in sorted(vendor.glob("*/*/*.whl"), reverse=True):
        if str(wheel) not in sys.path:
            sys.path.insert(0, str(wheel))


_vendor_on_path()

from markdown_it import (  # type: ignore[import-not-found, unused-ignore]  # noqa: E402
    MarkdownIt,
    rules_block,
)
from markdown_it.tree import (  # type: ignore[import-not-found, unused-ignore]  # noqa: E402
    SyntaxTreeNode,
)

from agent_harness.spec import old_reading  # noqa: E402
from agent_harness.spec.blocks import BUILTIN_MODULES  # noqa: E402
from agent_harness.spec.blocks.code import render_code, render_group  # noqa: E402
from agent_harness.spec.blocks.info import parse_info  # noqa: E402
from agent_harness.spec.extensions import (  # noqa: E402
    AssetCheck,
    Assets,
    AssetSource,
    Block,
    Extension,
    ExtensionError,
    Info,
    Lexer,
    Mark,
    Registry,
)
from agent_harness.spec.html import esc  # noqa: E402

CODE_ORIGIN = "agent_harness.spec.blocks.code"
T = TypeVar("T")

# The JavaScript whitespace set (`\s` and `trim`) and its line terminators (what `.` stops at).
_WS_CHARS = (
    "\t\n\x0b\x0c\r \u00a0\u1680"
    + "".join(chr(c) for c in range(0x2000, 0x200B))
    + "\u2028\u2029\u202f\u205f\u3000\ufeff"
)
WS = r"[\t\n\x0b\x0c\r \u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff]"
DOT = r"[^\n\r\u2028\u2029]"


def js_re(pattern: str, flags: int = 0) -> re.Pattern[str]:
    """A regex whose `\\s` is the JavaScript whitespace set and whose `<DOT>` stops at the four
    JavaScript line terminators, as the header and the anchors of a page have always read."""
    return re.compile(pattern.replace(r"\s", WS).replace("<DOT>", DOT), re.ASCII | flags)


def js_trim(text: str) -> str:
    return text.strip(_WS_CHARS)


IMAGE_RE = js_re(r"!\[([^\]]*)\]\(([^)]*)\)")
MD_LINK_RE = js_re(r"\[([^\]]*)\]\(([^)]*)\)")
# A paragraph whose whole content is one image or one video.
LONE_IMAGE_RE = js_re(r"^<(?:img [^>]*>|video [^>]*>[^<]*</video>)\Z")
VIDEO_RE = js_re(r"\.(?:mp4|webm)\Z", re.IGNORECASE)
DATA_URI_RE = js_re(r"^data:", re.IGNORECASE)
ASSET_RE = js_re(r"^assets/[^/]")
LINK_SCHEMES = ("http", "https", "mailto")
SCHEME_RE = re.compile(r"^([A-Za-z][A-Za-z0-9+.-]*):")
# The characters a browser drops from a URL before it reads the scheme.
LINK_NOISE_RE = re.compile(r"[\x00-\x20\x7f]")
# `//host` or `\\host`: a browser reads it as a link to another host.
NETWORK_PATH_RE = re.compile(r"^[/\\]{2}")
NUMBERED_RE = js_re(r"^(\d+(?:\.\d+)*)(\.?)\s+(<DOT>*)\Z")
PLAIN_CODE_RE = js_re(r"`([^`]+)`")
PLAIN_BOLD_RE = js_re(r"\*\*([^*]+)\*\*")
PLAIN_MARK_RE = re.compile(r"(^|[\s(]):[a-z][a-z0-9-]*\[([^\]\n]*)\](?:\{[^}\n]*\})?")
SLUG_RE = js_re(r"[^a-z0-9]+")
SLUG_EDGE_RE = js_re(r"^-+|-+\Z")
CELL_SPLIT_RE = re.compile(r"(?<!\\)\|")
MARK_NAME_RE = re.compile(r"[a-z][a-z0-9-]*")
MARK_ATTRS_RE = re.compile(r'\{((?:\s*[A-Za-z][\w-]*="[^"\n]*")*)\s*\}')
MARK_ATTR_RE = re.compile(r'([A-Za-z][\w-]*)="([^"\n]*)"')
TAGS = {
    "em_open": "<em>",
    "em_close": "</em>",
    "strong_open": "<strong>",
    "strong_close": "</strong>",
    "s_open": "<s>",
    "s_close": "</s>",
    "link_close": "</a>",
}

FENCE_LEAVES_ITEM = (
    "a fenced code block in a list item has a line at or left of the item marker. Indent every"
    " line of the block, the closing fence too, under the item text, or end the list with a"
    " blank line and start the fence at the left margin below it"
)


class SpecError(Exception):
    """A refusal. The message names the file, and the line where there is one."""


@dataclass(frozen=True)
class TocEntry:
    anchor: str
    eyebrow: str
    title: str


def image_problem(url: str) -> str | None:
    if DATA_URI_RE.search(url):
        return (
            "an inline data: image belongs in the domain's assets/, where it can be seen and reused"
        )
    if not ASSET_RE.search(url):
        return f"an image must be referenced as assets/<file>, not '{url}'"
    return None


def link_problem(url: str) -> str | None:
    """Why a link href is refused, or None for a relative path, a `#fragment`, an `assets/` path
    or an `http:`, `https:` or `mailto:` URL. The check reads the href without the whitespace
    and control characters that a browser drops, so `java\\tscript:` is refused too."""
    bare = LINK_NOISE_RE.sub("", url)
    scheme = SCHEME_RE.search(bare)
    if scheme and scheme.group(1).lower() not in LINK_SCHEMES:
        return (
            f"a link must be a relative path, a #fragment, an assets/ path or an http:, https: "
            f"or mailto: URL, not '{url}'"
        )
    if NETWORK_PATH_RE.search(bare):
        return f"a link to another host must name http: or https:, not '{url}'"
    return None


def slug(text: str) -> str:
    return SLUG_EDGE_RE.sub("", SLUG_RE.sub("-", text.lower()))


def plain(text: str) -> str:
    """Strip inline marks for a place that cannot show them, such as a nav label."""
    text = PLAIN_MARK_RE.sub(r"\1\2", text)
    return PLAIN_BOLD_RE.sub(r"\1", PLAIN_CODE_RE.sub(r"\1", text))


def _where(source: str, line: int) -> str:
    return f"{source}:{line}: " if line else f"{source}: "


@dataclass
class Dialect:
    """The parts that one render may use, its dialect warnings and the `--strict` switch. A
    warning reads `<source>:<line>: <message>`, and with `strict` it refuses the render."""

    registry: Registry
    warnings: list[str] = field(default_factory=list)
    strict: bool = False

    def warn(self, source: str, line: int, message: str) -> None:
        text = f"{_where(source, line)}{message}"
        if self.strict:
            raise SpecError(text)
        self.warnings.append(text)


@dataclass
class Context:
    """One render: the source and the 0-based index of its first parsed line, the assets, the
    dialect, and the list of missing-asset warnings in placeholder mode (None refuses)."""

    source: str
    offset: int
    assets: Assets
    dialect: Dialect
    asset_warnings: list[str] | None = None

    def fail(self, line: int, message: str) -> NoReturn:
        raise SpecError(f"{_where(self.source, line)}{message}")

    def refused(self, error: ExtensionError, line: int = 0) -> SpecError:
        """The refusal of a part. An error at line 0 takes `line`, the line of the part."""
        return SpecError(f"{_where(self.source, error.line or line)}{error.message}")

    def warn(self, message: str, line: int) -> None:
        self.dialect.warn(self.source, line, message)

    def run_part(
        self, noun: str, name: str, extension: Extension, line: int, call: Callable[[], T]
    ) -> T:
        """`call` of one part at `line`. An `ExtensionError` refuses with its line. Any other
        error of a project part refuses with its origin, so a project bug shows no traceback."""
        try:
            return call()
        except ExtensionError as error:
            raise self.refused(error, line) from error
        except SpecError:
            raise
        except Exception as error:
            if extension.origin in BUILTIN_MODULES:
                raise
            raise SpecError(
                f"{_where(self.source, line)}the {noun} '{name}' of {extension.origin} failed: "
                f"{type(error).__name__}: {error}"
            ) from error


def _mark_rule(state: Any, silent: bool) -> bool:
    """The inline rule of `:name[content]{key="value"}`. A known name becomes an `lw_mark` token
    and an unknown name an `lw_mark_text` token. The children of each hold the parsed content.
    `malformed` holds a `{...}` that is no list of `key="value"` pairs: a known mark refuses it,
    and after an unknown mark it stays text."""
    src: str = state.src
    pos: int = state.pos
    if src[pos] != ":" or (pos > 0 and not (src[pos - 1].isspace() or src[pos - 1] == "(")):
        return False
    name = MARK_NAME_RE.match(src, pos + 1)
    if name is None or name.end() >= state.posMax or src[name.end()] != "[":
        return False
    label_end: int = state.md.helpers.parseLinkLabel(state, name.end(), False)
    if label_end < 0:
        return False
    end = label_end + 1
    attrs: dict[str, str] = {}
    malformed = ""
    if end < state.posMax and src[end] == "{":
        found = MARK_ATTRS_RE.match(src, end)
        if found is None or found.end() > state.posMax:
            close = src.find("}", end, state.posMax)
            malformed = src[end : close + 1 if close >= 0 else state.posMax]
        else:
            attrs = dict(MARK_ATTR_RE.findall(found.group(1)))
            end = found.end()
    if not silent:
        dialect: Dialect | None = state.env.get("lw_dialect")
        known = dialect is not None and name.group(0) in dialect.registry.inlines
        token = state.push("lw_mark" if known else "lw_mark_text", "", 0)
        token.children = []
        content = src[name.end() + 1 : label_end]
        state.md.inline.parse(content, state.md, state.env, token.children)
        token.meta = {
            "name": name.group(0),
            "attrs": attrs,
            "malformed": malformed,
            "tail": src[label_end:end],
        }
    state.pos = end
    return True


def _line_text(state: Any, line: int) -> str:
    """The text of `line` after the marks and the indent of its list items and quotes."""
    return str(state.src[state.bMarks[line] + state.tShift[line] : state.eMarks[line]])


def _table_rule(state: Any, start: int, end: int, silent: bool) -> bool:
    """The CommonMark table rule. The `table_open` token keeps the text of each table line in
    `meta["rows"]`, so the walk writes the cells past the header count too."""
    count = len(state.tokens)
    if not rules_block.table(state, start, end, silent):
        return False
    if not silent:
        rows = [_line_text(state, line) for line in range(start, state.line)]
        state.tokens[count].meta = {"rows": rows}
    return True


def _closes_fence(state: Any, line: int, markup: str) -> bool:
    text = _line_text(state, line).rstrip(" \t")
    fill = len(text) >= len(markup) and text == markup[0] * len(text)
    return fill and not state.is_code_block(line)


def _fence_rule(state: Any, start: int, end: int, silent: bool) -> bool:
    """The CommonMark fence rule. `meta["cut"]` is True when a line left of the container
    indent ends the fence before its closing line."""
    if not rules_block.fence(state, start, end, silent):
        return False
    if not silent:
        token = state.tokens[-1]
        last = state.line - 1
        closed = last > start and _closes_fence(state, last, str(token.markup))
        token.meta = {"cut": not closed and state.line < end and not state.isEmpty(state.line)}
    return True


@functools.cache
def parser() -> Any:
    md = MarkdownIt("commonmark", {"html": False})
    md.enable(["table", "strikethrough"])
    md.disable(["html_block", "html_inline", "code", "lheading", "entity"])
    md.block.ruler.before(
        "list", "lw_ordered_break", old_reading.ordered_break, {"alt": ["paragraph"]}
    )
    md.block.ruler.at("table", _table_rule, {"alt": ["paragraph", "reference"]})
    fence_ends = ["paragraph", "reference", "blockquote", "list"]
    md.block.ruler.at("fence", _fence_rule, {"alt": fence_ends})
    # A `---` line under a paragraph line stays paragraph text. After a blank line it is a rule.
    md.block.ruler.at("hr", rules_block.hr, {"alt": ["reference", "blockquote", "list"]})
    md.inline.ruler.before("link", "lw_mark", _mark_rule)
    # The renderer checks each href itself and writes it as the source spells it.
    md.validateLink = lambda url: True
    md.normalizeLink = lambda url: url
    md.normalizeLinkText = lambda url: url
    return md


class InlineWriter:
    """The HTML of one inline token list. `line` follows each line break, so a refusal names
    the source line. Without `report_assets`, a missing asset shows a box and adds no warning,
    because the header check already gave one."""

    def __init__(self, ctx: Context, line: int, report_assets: bool = True) -> None:
        self.ctx = ctx
        self.line = line
        self.report_assets = report_assets

    def render(self, tokens: list[Any]) -> str:
        out: list[str] = []
        for token in tokens:
            kind: str = token.type
            if kind == "text":
                out.append(self.text(str(token.content)))
            elif kind in ("softbreak", "hardbreak"):
                self.line += 1
                out.append(" ")
            elif kind == "code_inline":
                out.append(f"<code>{esc(str(token.content))}</code>")
            elif kind in TAGS:
                out.append(TAGS[kind])
            elif kind == "link_open":
                out.append(self.link(str(token.attrGet("href"))))
            elif kind == "image":
                out.append(self.image(str(token.attrGet("src")), str(token.content)))
            elif kind == "lw_mark":
                out.append(self.mark(token))
            elif kind == "lw_mark_text":
                out.append(self.mark_text(token))
            else:
                out.append(esc(str(token.content)))
        return "".join(out)

    def text(self, text: str) -> str:
        """Text keeps the refusals of a link or image form that CommonMark reads as text."""
        for match in IMAGE_RE.finditer(text):
            problem = image_problem(match.group(2))
            if problem:
                self.ctx.fail(self.line, problem)
        for match in MD_LINK_RE.finditer(IMAGE_RE.sub("", text)):
            problem = link_problem(match.group(2))
            if problem:
                self.ctx.fail(self.line, problem)
        return esc(text)

    def link(self, url: str) -> str:
        problem = link_problem(url)
        if problem:
            self.ctx.fail(self.line, problem)
        # A link into `assets/` takes the walk back from the page, as an image does.
        href = self.ctx.assets.prefix + url if ASSET_RE.search(url) else url
        return f'<a href="{esc(href, True)}">'

    def image(self, url: str, alt: str) -> str:
        problem = image_problem(url)
        if problem:
            self.ctx.fail(self.line, problem)
        assets = self.ctx.assets
        missing = assets.check(url) if assets.check is not None else None
        if missing:
            if not assets.placeholder:
                self.ctx.fail(self.line, missing)
            if self.report_assets and self.ctx.asset_warnings is not None:
                self.ctx.asset_warnings.append(f"{self.ctx.source}:{self.line}: {missing}")
            return f'<span class="missing-asset">image missing: {esc(url)}</span>'
        own = assets.source(url) if assets.source is not None else None
        src = esc(assets.prefix + url if own is None else own, True)
        if VIDEO_RE.search(url):
            return f'<video src="{src}" controls playsinline preload="metadata">{esc(alt)}</video>'
        return f'<img src="{src}" alt="{esc(alt, True)}" loading="lazy">'

    def mark(self, token: Any) -> str:
        name: str = token.meta["name"]
        line = self.line
        if token.meta["malformed"]:
            self.ctx.fail(
                line,
                f"the inline mark '{name}' has malformed attributes '{token.meta['malformed']}';"
                ' write each one as key="value"',
            )
        render, extension = self.ctx.dialect.registry.inlines[name]
        content = self.render(list(token.children or []))
        mark = Mark(name, content, dict(token.meta["attrs"]), line)
        html = self.ctx.run_part("inline mark", name, extension, line, lambda: render(mark))
        self.ctx.dialect.registry.use(extension)
        return html

    def mark_text(self, token: Any) -> str:
        """The source text of an unknown mark, with inline Markdown in its content."""
        name: str = token.meta["name"]
        self.ctx.warn(f"no inline mark '{name}'; it renders as text", self.line)
        content = self.render(list(token.children or []))
        return f"{esc(f':{name}[')}{content}{esc(str(token.meta['tail']))}"


def render_inline(text: str, ctx: Context, line: int, report_assets: bool = True) -> str:
    """The HTML of one line of inline Markdown, such as a heading title or a table cell."""
    tokens = parser().parseInline(text, {"lw_dialect": ctx.dialect})
    children = list(tokens[0].children or []) if tokens else []
    return InlineWriter(ctx, line, report_assets).render(children)


def inline(
    text: str,
    asset_prefix: str = "",
    missing: AssetCheck | None = None,
    asset_source: AssetSource | None = None,
    dialect: Dialect | None = None,
    source: str = "",
    line: int = 0,
) -> str:
    """Inline Markdown outside the body, such as the standfirst. An image that `missing` names
    becomes the placeholder box, and an image that `asset_source` knows takes that `src`."""
    assets = Assets(asset_prefix, missing, asset_source, placeholder=missing is not None)
    ctx = Context(source, 0, assets, dialect or Dialect(Registry()), None)
    return render_inline(text, ctx, line, report_assets=False)


def _as_block(html: str) -> str:
    """A lone image or video takes the wide figure track. Any other paragraph keeps the measure."""
    if LONE_IMAGE_RE.search(html):
        return f'<figure class="figure">{html}</figure>'
    return f"<p>{html}</p>"


@functools.cache
def _builtin_code_extension() -> Extension:
    module = importlib.import_module(CODE_ORIGIN)
    return Extension(
        CODE_ORIGIN, css=getattr(module, "CSS", ""), script=getattr(module, "SCRIPT", "")
    )


def code_extension(registry: Registry) -> Extension:
    """The extension of the built-in code block, whose CSS and script every code block needs."""
    for table in (registry.lexers, registry.blocks, registry.inlines):
        for _, extension in table.values():
            if extension.origin == CODE_ORIGIN:
                return extension
    return _builtin_code_extension()


class BodyWriter:
    """The blocks of the body, in the markup of the page. `lines` are the parsed
    source lines, and line `n` of them sits at source line `ctx.offset + n + 1`."""

    def __init__(self, ctx: Context, lines: list[str]) -> None:
        self.ctx = ctx
        self.lines = lines
        self.toc: list[TocEntry] = []
        self.anchors: set[str] = set()
        self.depth = 0
        # Blockquotes and lists around the block: a heading in one joins no contents list.
        self.nested = 0
        self.infos: dict[int, Info] = {}

    def line_of(self, node: Any) -> int:
        return self.ctx.offset + int(node.map[0]) + 1

    def run(self) -> str:
        tokens = parser().parse("\n".join(self.lines), {"lw_dialect": self.ctx.dialect})
        return "\n".join(self.blocks(list(SyntaxTreeNode(tokens).children)))

    def blocks(self, nodes: list[Any], figure: bool = True) -> list[str]:
        """The HTML of each block. Without `figure`, as in a list item, a lone image stays in
        its paragraph."""
        out: list[str] = []
        n = 0
        while n < len(nodes):
            node = nodes[n]
            if node.type == "paragraph" and not figure:
                out.append(f"<p>{self.inline_node(node.children[0])}</p>")
                n += 1
            elif node.type != "fence":
                out.append(self.block(node))
                n += 1
            else:
                run = self.fence_run(nodes, n)
                out.append(self.fences(run))
                n += len(run)
        return out

    def block(self, node: Any) -> str:
        kind: str = node.type
        if kind == "heading":
            return self.heading(node)
        if kind == "paragraph":
            return _as_block(self.inline_node(node.children[0]))
        if kind in ("bullet_list", "ordered_list"):
            return self.listing(node)
        if kind == "blockquote":
            return self.quote(node)
        if kind == "table":
            return self.table(node)
        if kind == "hr":
            return "<hr>"
        return esc(str(node.content))

    def inline_node(self, node: Any) -> str:
        tokens = list(node.token.children or [])
        return InlineWriter(self.ctx, self.line_of(node)).render(tokens)

    def anchor(self, text: str) -> str:
        """A slug unique in this page: a repeated heading gets `-2`, `-3` and so on."""
        base = slug(text)
        anchor = base
        n = 2
        while anchor in self.anchors:
            anchor = f"{base}-{n}"
            n += 1
        self.anchors.add(anchor)
        return anchor

    def heading(self, node: Any) -> str:
        level = int(str(node.tag)[1:])
        text = js_trim(str(node.children[0].content)) if node.children else ""
        numbered = NUMBERED_RE.search(text)
        anchor = self.anchor(text)
        eyebrow = numbered.group(1) if numbered else ""
        dot = numbered.group(2) if numbered else ""
        title = numbered.group(3) if numbered else text
        if level == 2 and not self.nested:
            self.toc.append(TocEntry(anchor, eyebrow, title))
        # The heading text spells the source line, so a copied selection pastes as one line.
        eb = f'<span class="eyebrow">{eyebrow}{dot} </span>' if eyebrow else ""
        no_eyebrow = "" if eyebrow else " no-eyebrow"
        html = render_inline(title, self.ctx, self.line_of(node))
        return f'<h{level} id="{anchor}" class="h{level}{no_eyebrow}">{eb}{html}</h{level}>'

    def listing(self, node: Any) -> str:
        tag = "ol" if node.type == "ordered_list" else "ul"
        start = node.attrs.get("start") if tag == "ol" else None
        opening = f'<ol start="{start}">' if start not in (None, 1) else f"<{tag}>"
        self.depth += 1
        self.nested += 1
        items = "".join(f"<li>{self.item(item)}</li>" for item in node.children)
        self.depth -= 1
        self.nested -= 1
        return f"{opening}{items}</{tag}>"

    def item(self, node: Any) -> str:
        """The first paragraph of an item is its own text. A later paragraph takes `<p>`."""
        children = list(node.children)
        head = ""
        if children and children[0].type == "paragraph":
            head = self.inline_node(children[0].children[0])
            children = children[1:]
        return head + "".join(self.blocks(children, figure=False))

    def quote(self, node: Any) -> str:
        """A blockquote holds blocks. A lone image in it stays in its paragraph."""
        self.nested += 1
        inner = "".join(self.blocks(list(node.children), figure=False))
        self.nested -= 1
        return f"<blockquote>{inner}</blockquote>"

    def table(self, node: Any) -> str:
        """A table writes every cell of each source row, so a cell past the header count keeps
        its words. A cell ends at each `|` without a backslash before it, and `\\|` is a `|`."""
        rows: list[tuple[int, list[str]]] = []
        texts: list[str] = node.meta["rows"]
        for section in node.children:
            for row in section.children:
                index = int(row.map[0])
                text = js_trim(texts[index - int(node.map[0])])
                text = re.sub(r"\|\Z", "", re.sub(r"^\|", "", text, count=1), count=1)
                cells = [js_trim(cell).replace("\\|", "|") for cell in CELL_SPLIT_RE.split(text)]
                rows.append((self.ctx.offset + index + 1, cells))
        if not rows:
            return ""
        head_line, head = rows[0]
        th = "".join(f"<th>{render_inline(cell, self.ctx, head_line)}</th>" for cell in head)
        trs = "".join(
            "<tr>"
            + "".join(f"<td>{render_inline(cell, self.ctx, line)}</td>" for cell in cells)
            + "</tr>"
            for line, cells in rows[1:]
        )
        return (
            f'<div class="scroller"><table><thead><tr>{th}</tr></thead>'
            f"<tbody>{trs}</tbody></table></div>"
        )

    def info(self, node: Any) -> Info:
        """The parts of the info string of a fence, parsed once, so each warning shows once.
        Only a code block warns of an extra part. A block kind reads `Info.extra` itself."""
        key = id(node)
        if key not in self.infos:
            notes: list[tuple[str, int]] = []
            found = parse_info(
                str(node.info), self.line_of(node), lambda text, at: notes.append((text, at))
            )
            if found.word not in self.ctx.dialect.registry.blocks:
                for text, at in notes:
                    self.ctx.warn(text, at)
            self.infos[key] = found
        return self.infos[key]

    def fence_run(self, nodes: list[Any], start: int) -> list[tuple[Any, Info]]:
        """The fence at `start`, or the adjacent fenced code blocks from it that each carry a
        `[Label]`. Only blank lines sit between two siblings, so siblings are adjacent."""
        first = (nodes[start], self.info(nodes[start]))
        if first[1].label is None or first[1].word in self.ctx.dialect.registry.blocks:
            return [first]
        run = [first]
        n = start + 1
        while n < len(nodes) and nodes[n].type == "fence":
            found = self.info(nodes[n])
            if found.label is None or found.word in self.ctx.dialect.registry.blocks:
                break
            run.append((nodes[n], found))
            n += 1
        return run

    def check_closed(self, node: Any) -> None:
        """In a list item, a fence that a line at or left of the item marker ends early is
        refused."""
        if self.depth and node.meta.get("cut"):
            self.ctx.fail(self.ctx.offset + int(node.map[1]) + 1, FENCE_LEAVES_ITEM)

    def block_of(self, node: Any, info: Info) -> Block:
        content = str(node.content)
        lines = tuple(content.removesuffix("\n").split("\n")) if content else ()
        line = self.line_of(node)
        return Block(
            lines=lines,
            line=line,
            info=info,
            assets=self.ctx.assets,
            inline=lambda text: render_inline(text, self.ctx, line),
            warn=self.ctx.warn,
        )

    def guarded_lexer(self, word: str, line: int) -> Lexer | None:
        """The lexer of `word`, whose refusals and errors name the fence `line`."""
        entry = self.ctx.dialect.registry.lexers.get(word)
        if entry is None:
            return None
        lexer, extension = entry
        self.ctx.dialect.registry.use(extension)

        def tokens(source: str) -> list[tuple[str, str]]:
            return self.ctx.run_part("lexer", word, extension, line, lambda: lexer(source))

        return tokens

    def fences(self, run: list[tuple[Any, Info]]) -> str:
        """A block kind, one code block, or a group of label code blocks."""
        for node, _ in run:
            self.check_closed(node)
        registry = self.ctx.dialect.registry
        blocks = [self.block_of(node, info) for node, info in run]
        first = blocks[0]
        if len(run) == 1 and first.info.word in registry.blocks:
            render, extension = registry.blocks[first.info.word]
            html = self.ctx.run_part(
                "block kind", first.info.word, extension, first.line, lambda: render(first)
            )
            registry.use(extension)
            return html
        registry.use(code_extension(registry))
        lexers = [self.guarded_lexer(block.info.word, block.line) for block in blocks]
        try:
            if len(run) == 1:
                return render_code(first, lexers[0])
            return render_group(blocks, lexers)
        except ExtensionError as error:
            raise self.ctx.refused(error, first.line) from error


def render_body(lines: list[str], ctx: Context) -> tuple[str, list[TocEntry]]:
    """The HTML of the body lines and the entries of its contents list."""
    writer = BodyWriter(ctx, lines)
    return writer.run(), writer.toc
