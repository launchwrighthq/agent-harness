"""The frozen v0.8.4 parser of a spec source: the oracle of `ah spec compat`, and nothing else.

It renders a source to the page that agent-harness v0.8.4 wrote, so `ah spec compat` can compare
that page with the page of the current engine. `ah spec render` never imports this module. The
regexes copy JavaScript, as the v0.8.4 renderer did. This module goes in agent-harness 0.10.0.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import NoReturn

from agent_harness.spec.extensions import AssetCheck, AssetSource
from agent_harness.spec.html import esc
from agent_harness.spec.layout import Layout
from agent_harness.spec.markdown import (
    FENCE_LEAVES_ITEM,
    TocEntry,
    image_problem,
    js_re,
    js_trim,
    js_trim_start,
    link_problem,
    plain,
    slug,
)
from agent_harness.spec.render import (
    LIVE_STATUSES,
    Head,
    SpecError,
    asset_prefix_for,
    check_images,
    domain_of,
    head_fields,
    standfirst_text,
)

IMAGE_RE = js_re(r"!\[([^\]]*)\]\(([^)]*)\)")
MD_LINK_RE = js_re(r"\[([^\]]*)\]\(([^)]*)\)")
# A paragraph whose whole content is one image or one video.
LONE_IMAGE_RE = js_re(r"^<(?:img [^>]*>|video [^>]*>[^<]*</video>)\Z")
VIDEO_RE = js_re(r"\.(?:mp4|webm)\Z", re.IGNORECASE)
ASSET_RE = js_re(r"^assets/[^/]")
NUMBERED_RE = js_re(r"^(\d+(?:\.\d+)*)(\.?)\s+(<DOT>*)\Z")
PARA_STOP_RE = js_re(r"^(```|#|\||- |\d+\. |>)")
QUOTE_MARK_RE = js_re(r"^>\s?")
UL_RE = js_re(r"^- ")
OL_RE = js_re(r"^\d+\. ")
NESTED_UL_RE = js_re(r"^\s*- ")
NESTED_OL_RE = js_re(r"^\s*\d+\. ")
ANY_ITEM_RE = js_re(r"^\s*(- |\d+\. )")
LEADING_WS_RE = js_re(r"^\s+")
BOLD_RE = js_re(r"\*\*(<DOT>+?)\*\*")
STRIKE_RE = js_re(r"~~(<DOT>+?)~~")
ITALIC_RE = js_re(r"\*(<DOT>+?)\*")
UNDERSCORE_RE = js_re(r"(?<![A-Za-z0-9_])_(<DOT>+?)_(?![A-Za-z0-9_])")
LINK_MARK_RE = js_re("\x01(\\d+)\x01")
CODE_MARK_RE = js_re("\x00(\\d+)\x00")


def emphasis(text: str) -> str:
    """Bold, strikethrough and italic over escaped text with no code span left in it.

    Bold runs first and its inner text goes through this function again, so the outer pair of
    `**bold *and italic* text**` stays one `<strong>`. An `_` opens italic only when no word
    character touches it, so `snake_case_names` stay plain.
    """
    out = BOLD_RE.sub(lambda m: f"<strong>{emphasis(m.group(1))}</strong>", text)
    out = STRIKE_RE.sub(r"<s>\1</s>", out)
    out = ITALIC_RE.sub(r"<em>\1</em>", out)
    return UNDERSCORE_RE.sub(r"<em>\1</em>", out)


@dataclass(frozen=True)
class Piece:
    code: bool
    text: str


def split_code_spans(text: str) -> list[Piece]:
    """Split a line into code spans and the text between them, the longest backtick run first.

    A run of N backticks opens a span that only a run of exactly N closes, so a span in two
    backticks can hold one. An unclosed run stays text, and the scan goes on after it.
    """
    pieces: list[Piece] = []
    buffer = ""
    i = 0
    size = len(text)

    def run_length(at: int) -> int:
        n = 0
        while at + n < size and text[at + n] == "`":
            n += 1
        return n

    while i < size:
        if text[i] != "`":
            buffer += text[i]
            i += 1
            continue
        opened = run_length(i)
        content_start = i + opened
        j = content_start
        close = -1
        while j < size:
            if text[j] != "`":
                j += 1
                continue
            run = run_length(j)
            if run == opened:
                close = j
                break
            j += run
        if close == -1:
            buffer += text[i:content_start]
            i = content_start
            continue
        if buffer:
            pieces.append(Piece(False, buffer))
            buffer = ""
        # One leading and one trailing space go, as in CommonMark, so a span can start or end
        # with a backtick.
        content = text[content_start:close]
        if (
            len(content) > 1
            and content.startswith(" ")
            and content.endswith(" ")
            and js_trim(content)
        ):
            content = content[1:-1]
        pieces.append(Piece(True, content))
        i = close + opened
    if buffer:
        pieces.append(Piece(False, buffer))
    return pieces


def without_code_spans(text: str) -> str:
    return "".join(piece.text for piece in split_code_spans(text) if not piece.code)


def inline(
    text: str,
    asset_prefix: str = "",
    missing: AssetCheck | None = None,
    asset_source: AssetSource | None = None,
) -> str:
    """Escape, then apply the inline marks. Code spans, images and links are kept apart first.

    An image that `missing` names becomes the placeholder box. An image that `asset_source`
    knows takes that `src`."""
    codes: list[str] = []
    links: list[str] = []

    staged = ""
    for piece in split_code_spans(text):
        if piece.code:
            codes.append(piece.text)
            staged += f"\x00{len(codes) - 1}\x00"
        else:
            staged += piece.text

    def image(match: re.Match[str]) -> str:
        alt, url = match.group(1), match.group(2)
        problem = image_problem(url)
        if problem:
            raise SpecError(problem)
        if missing is not None and missing(url):
            links.append(f'<span class="missing-asset">image missing: {esc(url)}</span>')
            return f"\x01{len(links) - 1}\x01"
        own = asset_source(url) if asset_source is not None else None
        src = esc(asset_prefix + url if own is None else own, True)
        if VIDEO_RE.search(url):
            links.append(
                f'<video src="{src}" controls playsinline preload="metadata">{esc(alt)}</video>'
            )
        else:
            links.append(f'<img src="{src}" alt="{esc(alt, True)}" loading="lazy">')
        return f"\x01{len(links) - 1}\x01"

    def link(match: re.Match[str]) -> str:
        label, url = match.group(1), match.group(2)
        problem = link_problem(url)
        if problem:
            raise SpecError(problem)
        # A link into `assets/` takes the same walk as an image, because the page sits one or
        # two folders below the source.
        href = asset_prefix + url if ASSET_RE.search(url) else url
        links.append(f'<a href="{esc(href, True)}">{emphasis(esc(label))}</a>')
        return f"\x01{len(links) - 1}\x01"

    def stored(items: list[str], index: str) -> str:
        n = int(index)
        # JavaScript prints `undefined` for a missing array item.
        return items[n] if n < len(items) else "undefined"

    staged = IMAGE_RE.sub(image, staged)
    staged = MD_LINK_RE.sub(link, staged)
    staged = emphasis(esc(staged))
    staged = LINK_MARK_RE.sub(lambda m: stored(links, m.group(1)), staged)
    return CODE_MARK_RE.sub(lambda m: f"<code>{esc(stored(codes, m.group(1)))}</code>", staged)


def parse_head(
    lines: list[str],
    source: str,
    layout: Layout,
    asset_check: AssetCheck | None = None,
    warnings: list[str] | None = None,
    asset_source: AssetSource | None = None,
) -> tuple[Head, int]:
    """The H1, the fields and the standfirst, and the index of the first body line. The header
    fields read as they do in `render`, which keeps them. The standfirst takes the v0.8.4
    inline marks."""
    end = next((n for n, line in enumerate(lines) if line.startswith("##")), len(lines))
    header = lines[:end]
    fields = head_fields(header, source, domain_of(source, layout))
    text, _ = standfirst_text(header, fields, source, asset_check, warnings)
    missing = None if warnings is None else asset_check
    standfirst = inline(text, asset_prefix_for(source, layout), missing, asset_source)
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


def _indent_of(line: str) -> int:
    return len(line) - len(LEADING_WS_RE.sub("", line, 1))


def _opens_block(line: str) -> bool:
    """True for the first line of a fenced code block or a blockquote, at any indent."""
    return js_trim_start(line).startswith(("```", ">"))


def _as_block(html: str) -> str:
    """A lone image or video takes the wide figure track. Any other paragraph keeps the measure."""
    return (
        f'<figure class="figure">{html}</figure>'
        if LONE_IMAGE_RE.search(html)
        else f"<p>{html}</p>"
    )


class Renderer:
    """The body below the header, block by block."""

    def __init__(
        self,
        lines: list[str],
        source: str,
        start: int,
        asset_prefix: str,
        asset_check: AssetCheck | None = None,
        warnings: list[str] | None = None,
        asset_source: AssetSource | None = None,
    ) -> None:
        self.lines = lines
        self.asset_check = asset_check
        self.asset_source = asset_source
        # A list turns the refusal of `asset_check` into a warning and a placeholder box.
        self.warnings = warnings
        self.source = source
        self.start = start
        self.asset_prefix = asset_prefix
        self.i = 0
        self.out: list[str] = []
        self.toc: list[TocEntry] = []
        self.anchors: set[str] = set()

    def peek(self) -> str | None:
        return self.lines[self.i] if self.i < len(self.lines) else None

    def run(self) -> str:
        while self.i < len(self.lines):
            line = self.lines[self.i]
            if not js_trim(line):
                self.i += 1
            elif line.startswith("```"):
                self.out.append(self.code())
            elif line.startswith(">"):
                self.out.append(self.quote())
            elif line.startswith("#"):
                self.heading()
            elif line.startswith("| "):
                self.table()
            elif UL_RE.search(line):
                self.ulist(0)
            elif OL_RE.search(line):
                self.olist(0)
            else:
                self.para()
        return "\n".join(self.out)

    def fail(self, index: int, message: str) -> NoReturn:
        raise SpecError(f"{self.source}:{self.start + index + 1}: {message}")

    def warn(self, index: int, message: str) -> None:
        assert self.warnings is not None
        self.warnings.append(f"{self.source}:{self.start + index + 1}: {message}")

    def check_line(self, line: str, index: int) -> None:
        check_images(
            without_code_spans(line),
            lambda message: self.fail(index, message),
            self.asset_check,
            None if self.warnings is None else lambda message: self.warn(index, message),
        )

    def inline(self, text: str) -> str:
        missing = None if self.warnings is None else self.asset_check
        return inline(text, self.asset_prefix, missing, self.asset_source)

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

    def heading(self) -> None:
        index = self.i
        line = self.lines[self.i]
        self.i += 1
        self.check_line(line, index)
        level = len(line) - len(line.lstrip("#"))
        text = js_trim(line[level:])
        numbered = NUMBERED_RE.search(text)
        anchor = self.anchor(text)
        eyebrow = numbered.group(1) if numbered else ""
        dot = numbered.group(2) if numbered else ""
        title = numbered.group(3) if numbered else text
        if level == 2:
            self.toc.append(TocEntry(anchor, eyebrow, title))
        # The heading text spells the source line, so a copied selection pastes as one line.
        eb = f'<span class="eyebrow">{eyebrow}{dot} </span>' if eyebrow else ""
        no_eyebrow = "" if eyebrow else " no-eyebrow"
        self.out.append(
            f'<h{level} id="{anchor}" class="h{level}{no_eyebrow}">'
            f"{eb}{self.inline(title)}</h{level}>"
        )

    def para(self) -> None:
        # The first line is taken before any test, so this always moves on.
        self.check_line(self.lines[self.i], self.i)
        buffer = [js_trim(self.lines[self.i])]
        self.i += 1
        while True:
            line = self.peek()
            if line is None or not js_trim(line) or PARA_STOP_RE.search(line):
                break
            self.check_line(line, self.i)
            buffer.append(js_trim(line))
            self.i += 1
        self.out.append(_as_block(self.inline(" ".join(buffer))))

    def quote(self, marker: int = -1) -> str:
        """A blockquote. In a list item, `marker` is the column of the item marker: each line
        sits right of it, and its indent is stripped."""
        buffer: list[str] = []
        while True:
            line = self.peek()
            if line is None or (marker >= 0 and _indent_of(line) <= marker):
                break
            text = js_trim_start(line) if marker >= 0 else line
            if not text.startswith(">"):
                break
            self.check_line(line, self.i)
            stripped = js_trim(QUOTE_MARK_RE.sub("", text, 1))
            if stripped:
                buffer.append(stripped)
            self.i += 1
        return f"<blockquote><p>{self.inline(' '.join(buffer))}</p></blockquote>"

    def code(self, marker: int = -1) -> str:
        """A fenced code block. In a list item, `marker` is the column of the item marker. Each
        body line loses the indent of the opening fence, as in CommonMark, and a line at or left
        of the marker is refused."""
        opening = self.lines[self.i]
        width = _indent_of(opening) if marker >= 0 else 0
        lang = js_trim(opening[width + 3 :]) or "text"
        self.i += 1
        body: list[str] = []
        while True:
            line = self.peek()
            if line is None:
                break
            if marker >= 0 and js_trim(line) and _indent_of(line) <= marker:
                self.fail(self.i, FENCE_LEAVES_ITEM)
            text = line[min(width, _indent_of(line)) :]
            if (js_trim_start(text) if marker >= 0 else text).startswith("```"):
                break
            body.append(text)
            self.i += 1
        self.i += 1
        return (
            f'<div class="code" data-lang="{esc(lang, True)}"><pre><code>'
            f"{esc(chr(10).join(body))}</code></pre></div>"
        )

    def table(self) -> None:
        rows: list[list[str]] = []
        while True:
            line = self.peek()
            if line is None or not line.startswith("|"):
                break
            self.check_line(line, self.i)
            body = re.sub(r"\|\Z", "", re.sub(r"^\|", "", js_trim(line), count=1), count=1)
            rows.append([js_trim(cell) for cell in body.split("|")])
            self.i += 1
        th = "".join(f"<th>{self.inline(cell)}</th>" for cell in rows[0])
        trs = "".join(
            "<tr>" + "".join(f"<td>{self.inline(cell)}</td>" for cell in row) + "</tr>"
            for row in rows[2:]
        )
        self.out.append(
            f'<div class="scroller"><table><thead><tr>{th}</tr></thead>'
            f"<tbody>{trs}</tbody></table></div>"
        )

    def item_text(self, marker: re.Pattern[str]) -> str:
        """One list item's own text with the lines it wraps onto. Any list marker ends it."""
        index = self.i
        line = self.lines[self.i]
        self.check_line(line, index)
        text = marker.sub("", js_trim(line), 1)
        self.i += 1
        cont: list[str] = []
        while True:
            following = self.peek()
            if following is None or not js_trim(following):
                break
            if ANY_ITEM_RE.search(following):
                break
            if following.startswith(("#", "|")) or _opens_block(following):
                break
            self.check_line(following, self.i)
            cont.append(js_trim(following))
            self.i += 1
        return " ".join([text, *cont])

    def item_blocks(self, indent: int) -> str:
        """The nested lists, fenced code blocks, blockquotes and continuation paragraphs that
        belong to an open item.

        A line indented deeper than the item's marker belongs to the item and keeps the list
        open, so an ordered list does not restart its numbers.
        """
        html = ""
        while True:
            j = self.i
            while j < len(self.lines) and not js_trim(self.lines[j]):
                j += 1
            if j >= len(self.lines):
                break
            line = self.lines[j]
            cur = _indent_of(line)
            if cur <= indent:
                break
            self.i = j
            if js_trim_start(line).startswith("```"):
                html += self.code(indent)
            elif js_trim_start(line).startswith(">"):
                html += self.quote(indent)
            elif NESTED_UL_RE.search(line):
                html += self.ulist(cur)
            elif NESTED_OL_RE.search(line):
                html += self.olist(cur)
            else:
                html += self.item_paragraph(indent)
        return html

    def item_paragraph(self, indent: int) -> str:
        buffer: list[str] = []
        while True:
            line = self.peek()
            if line is None or not js_trim(line) or _indent_of(line) <= indent:
                break
            if buffer and (ANY_ITEM_RE.search(line) or _opens_block(line)):
                break
            self.check_line(line, self.i)
            buffer.append(js_trim(line))
            self.i += 1
        return f"<p>{self.inline(' '.join(buffer))}</p>"

    def _list(self, indent: int, nested: re.Pattern[str], marker: re.Pattern[str], tag: str) -> str:
        """A list at `indent`. A nested list returns its markup, a top-level one appends it."""
        items: list[str] = []
        while True:
            line = self.peek()
            if line is None:
                break
            if not js_trim(line):
                following = self.lines[self.i + 1] if self.i + 1 < len(self.lines) else ""
                if not nested.search(following) or _indent_of(following) != indent:
                    break
                self.i += 1
                continue
            if not nested.search(line) or _indent_of(line) != indent:
                break
            text = self.inline(self.item_text(marker))
            items.append(f"<li>{text}{self.item_blocks(indent)}")
        chunk = f"<{tag}>" + "".join(f"{item}</li>" for item in items) + f"</{tag}>"
        if indent:
            return chunk
        self.out.append(chunk)
        return ""

    def ulist(self, indent: int) -> str:
        return self._list(indent, NESTED_UL_RE, UL_RE, "ul")

    def olist(self, indent: int) -> str:
        return self._list(indent, NESTED_OL_RE, OL_RE, "ol")



STATUS_SLOT = '<li class="chip">{{STATUS}}</li>'
SUBJECT_SLOT = '<li class="chip">{{SUBJECT}}</li>'
RANGE_SLOT = '<li class="chip">{{RANGE}}</li>'
PLACEHOLDER_RE = re.compile(
    "|".join(re.escape(slot) for slot in (STATUS_SLOT, SUBJECT_SLOT, RANGE_SLOT))
    + r"|\{\{(\w+)\}\}",
    re.ASCII,
)


def render_page(
    markdown: str,
    source: str,
    shell: str,
    layout: Layout,
    asset_check: AssetCheck | None = None,
    warnings: list[str] | None = None,
    asset_source: AssetSource | None = None,
) -> str:
    """The v0.8.4 page of `markdown` in `shell`. A placeholder that v0.8.4 did not know, such as
    one that a later template adds, fills with nothing."""
    domain = domain_of(source, layout)
    lines = markdown.split("\n")
    head, start = parse_head(lines, source, layout, asset_check, warnings, asset_source)
    renderer = Renderer(
        lines[start:],
        source,
        start,
        asset_prefix_for(source, layout),
        asset_check,
        warnings,
        asset_source,
    )
    body = renderer.run()
    nav = "".join(
        f'<li><a href="#{entry.anchor}"><span class="n">{entry.eyebrow}</span>'
        f"{esc(plain(entry.title))}</a></li>"
        for entry in renderer.toc
    )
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
    }
    chip = "chip is-live" if head.status in LIVE_STATUSES else "chip"
    chips = {
        STATUS_SLOT: f'<li class="{chip}">{values["STATUS"]}</li>',
        SUBJECT_SLOT: "" if head.subject is None else f'<li class="chip">{values["SUBJECT"]}</li>',
        RANGE_SLOT: "" if head.range is None else f'<li class="chip">{values["RANGE"]}</li>',
    }

    def fill(match: re.Match[str]) -> str:
        whole = match.group(0)
        return chips[whole] if whole in chips else values.get(match.group(1), "")

    return PLACEHOLDER_RE.sub(fill, shell)
