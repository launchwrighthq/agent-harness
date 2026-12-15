"""Block rules that keep the reading of the v0.8.4 renderer where CommonMark reads otherwise.

`ah spec compat` finds each such place in the old specs. A rule here makes the engine read it as
v0.8.4 did, so an old spec keeps its words and its construct counts.
"""

from __future__ import annotations

import re
from typing import Any

from markdown_it import rules_block  # type: ignore[import-not-found, unused-ignore]

ORDERED_ITEM_RE = re.compile(r"\d+\.[ \t]")
BACKTICKS = "```"


def ordered_break(state: Any, start: int, end: int, silent: bool) -> bool:
    """A line `N. text` ends the paragraph above it for any N. CommonMark lets only `1.`
    interrupt a paragraph. The rule runs only as a paragraph terminator."""
    if not silent or state.sCount[start] - state.blkIndent >= 4:
        return False
    begin = int(state.bMarks[start] + state.tShift[start])
    return ORDERED_ITEM_RE.match(state.src, begin, int(state.eMarks[start])) is not None


def top_level_table(state: Any, start: int, end: int, silent: bool) -> bool:
    """A table only outside a list item and a quote. Inside one, its rows stay text."""
    if state.level > 0:
        return False
    return bool(rules_block.table(state, start, end, silent))


def _line_text(state: Any, line: int) -> str:
    return str(state.src[state.bMarks[line] + state.tShift[line] : state.eMarks[line]])


def backtick_fence(state: Any, start: int, end: int, silent: bool) -> bool:
    """A backtick fence ends at the first line that starts with three backticks, whatever its
    length and whatever follows them. A tilde fence keeps the CommonMark rule, so a fence that
    shows other fences inside it is a `~~~~` fence."""
    opening = _line_text(state, start)
    if not opening.startswith(BACKTICKS) or state.is_code_block(start):
        return bool(rules_block.fence(state, start, end, silent))
    markup = opening[: len(opening) - len(opening.lstrip("`"))]
    params = opening[len(markup) :]
    if "`" in params:
        return False
    if silent:
        return True
    line = start + 1
    closed = False
    while line < end:
        text = _line_text(state, line)
        if text and state.sCount[line] < state.blkIndent:
            break
        if text.startswith(BACKTICKS) and not state.is_code_block(line):
            closed = True
            break
        line += 1
    state.line = line + (1 if closed else 0)
    token = state.push("fence", "code", 0)
    token.info = params
    token.content = state.getLines(start + 1, line, state.sCount[start], True)
    token.markup = markup
    token.map = [start, state.line]
    return True
