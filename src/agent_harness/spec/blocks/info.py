"""The info string of a fence: `<word>`, then an optional `[Label]` and `title="<text>"`.

An empty info string is `text`. Any other part warns and stays in `Info.extra`, so an old info
string never stops a render.
"""

from __future__ import annotations

import re
from collections.abc import Callable

from agent_harness.spec.extensions import Info

WORD_RE = re.compile(r"[^\s\[]+")
PART_RE = re.compile(r'\s*(?:\[(?P<label>[^\]\n]+)\]|title="(?P<title>[^"\n]*)"|(?P<other>\S+))')


def parse_info(info: str, line: int, warn: Callable[[str, int], None]) -> Info:
    """The parts of `info`. `warn(message, line)` gets one call per part it does not know."""
    text = info.strip()
    word = WORD_RE.match(text)
    rest = text[word.end() :] if word else text
    label: str | None = None
    title: str | None = None
    extra: list[str] = []
    for part in PART_RE.finditer(rest):
        named = (part["label"] or "").strip()
        if named and label is None:
            label = named
        elif part["title"] is not None and title is None:
            title = part["title"]
        else:
            raw = part.group(0).strip()
            warn(
                f"the info string part '{raw}' is no [Label] and no title=\"...\"; "
                "it stays in the label",
                line,
            )
            extra.append(raw)
    return Info(
        word=word.group(0).lower() if word else "text",
        label=label,
        title=title,
        extra=tuple(extra),
    )
