"""The footprint of an audit row: the files and line ranges its evidence read at one commit.

A `paths` item is `<path>`, `<path>:<line>` or `<path>:<first>-<last>`, relative to the root of
the repository that holds the base branch. A path with no lines covers the whole file. An audit
saved before rows had `paths` gives each row the paths its `evidence` text names, file-level.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

ITEM = re.compile(r"^(?P<path>[^\s:]+)(?::(?P<first>\d+)(?:-(?P<last>\d+))?)?$")
# A relative path with one folder at least and a file extension, as evidence text writes it.
EVIDENCE_PATH = re.compile(r"[A-Za-z0-9_.@-]+(?:/[A-Za-z0-9_.@\[\]-]+)+\.[A-Za-z0-9]+")


@dataclass(frozen=True, slots=True)
class Cited:
    path: str
    lines: tuple[int, int] | None = None


def parse(item: str) -> Cited:
    """One `paths` item. ValueError names the item when it is no path or its range is empty."""
    found = ITEM.match(item.strip())
    if found is None or found["path"].startswith("/") or ".." in found["path"].split("/"):
        raise ValueError(f"the path {item!r} is no relative file path with an optional :line range")
    if found["first"] is None:
        return Cited(found["path"])
    first = int(found["first"])
    last = int(found["last"] or first)
    if first < 1 or last < first:
        raise ValueError(f"the path {item!r} has an empty line range")
    return Cited(found["path"], (first, last))


def from_evidence(text: str) -> list[Cited]:
    """The files that evidence text names, each as a whole file, in order and once each."""
    return [Cited(path) for path in dict.fromkeys(EVIDENCE_PATH.findall(text))]


def of_row(row: dict[str, Any]) -> list[Cited]:
    """The footprint of one row: its `paths` when it has them, else the paths of its evidence."""
    paths = row.get("paths")
    if isinstance(paths, list) and paths:
        return [parse(str(item)) for item in paths]
    return from_evidence(str(row.get("evidence", "")))
