"""The one block rule where the engine reads a spec otherwise than CommonMark.

An ordered list item of any number ends the paragraph above it, so a step list right under its
lead-in line stays a list.
"""

from __future__ import annotations

import re
from typing import Any

ORDERED_ITEM_RE = re.compile(r"\d+\.[ \t]")


def ordered_break(state: Any, start: int, end: int, silent: bool) -> bool:
    """A line `N. text` ends the paragraph above it for any N. CommonMark lets only `1.`
    interrupt a paragraph. The rule runs only as a paragraph terminator."""
    if not silent or state.sCount[start] - state.blkIndent >= 4:
        return False
    begin = int(state.bMarks[start] + state.tShift[start])
    return ORDERED_ITEM_RE.match(state.src, begin, int(state.eMarks[start])) is not None
