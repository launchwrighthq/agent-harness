"""A sample project extension: the block kind `card`, the mark `tag` and the lexer `words`."""

from __future__ import annotations

import re

from lwfixture_helpers import card

from agent_harness.spec.extensions import Block, ExtensionError, Mark


def render_card(block: Block) -> str:
    if not block.lines:
        raise ExtensionError("a card needs a title line", block.line)
    title, *rest = block.lines
    return card(title, "".join(f"<p>{block.inline(line)}</p>" for line in rest))


def render_tag(mark: Mark) -> str:
    return f'<span class="fx-tag">{mark.content}</span>'


def words(source: str) -> list[tuple[str, str]]:
    return [
        ("k" if part in ("let", "set") else "text", part)
        for part in re.split(r"(\s+)", source)
        if part
    ]


BLOCKS = {"card": render_card}
INLINES = {"tag": render_tag}
LEXERS = {"words": words}
CSS = ".fx-card{border:1px solid var(--rule)}"
SCRIPT = "console.log('fx');"
