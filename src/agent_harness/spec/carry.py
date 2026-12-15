"""The carry check: whether a move of the base branch touched the rows that a saved audit closed.

A `done` row is touched when the diff from its read commit to the base head changes a cited line
range, changes a file cited whole, or deletes or renames a cited file. A row that cites no file is
touched by every move. The whole audit is stale when a read commit is unknown, when a move is
longer than the cap, or when the move changes the spec file.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from agent_harness import config
from agent_harness.spec import footprint, store

WATCHED = "done"
# The old-side start line and line count of one hunk. A count of 0 adds lines after the start.
Span = tuple[int, int]
Git = Callable[[list[str]], str | None]

# A file with spaces keeps its name, and explicit prefixes override `diff.noprefix` of the user.
DIFF = [
    "-c",
    "core.quotePath=false",
    "diff",
    "--raw",
    "--patch",
    "--unified=0",
    "--inter-hunk-context=0",
    "-M",
    "--no-color",
    "--no-ext-diff",
    "--no-textconv",
    "--src-prefix=a/",
    "--dst-prefix=b/",
]
RAW = re.compile(
    r"^:\d+ \d+ [0-9a-f]+ [0-9a-f]+ (?P<status>[A-Z])\d*\t(?P<old>[^\t]+)(?:\t[^\t]+)?$"
)
HUNK = re.compile(r"^@@ -(?P<start>\d+)(?:,(?P<count>\d+))? \+")
KINDS = {"D": "deleted", "R": "renamed", "A": "added"}
REQUIREMENT_WIDTH = 60


@dataclass(frozen=True, slots=True)
class Change:
    """What a diff did to one file at its read path. `spans` is None when the diff names no old
    line, as for a binary file or a mode change."""

    kind: str
    spans: tuple[Span, ...] | None = None


@dataclass(frozen=True, slots=True)
class TouchedRow:
    id: str
    requirement: str
    read: str
    reasons: tuple[str, ...]
    files: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Carry:
    """`stale` is `base` or `spec` when the whole audit needs a fresh pass. `counts` holds the
    commits from each moved read commit to the base head."""

    stale: str | None = None
    counts: dict[str, int] = field(default_factory=dict)
    rows: tuple[TouchedRow, ...] = ()


def parse_diff(text: str) -> dict[str, Change]:
    """The changes of `git diff --raw --patch --unified=0 -M`, keyed by the path at the old side."""
    kinds: dict[str, str] = {}
    spans: dict[str, list[Span]] = {}
    patch = header = False
    current: str | None = None
    for line in text.splitlines():
        raw = None if patch else RAW.match(line)
        if raw:
            kinds[raw["old"]] = KINDS.get(raw["status"], "changed")
        elif line.startswith("diff --git "):
            patch, header, current = True, True, None
        elif header and line.startswith("--- "):
            name = line[4:].rstrip("\t")
            current = name[2:] if name.startswith("a/") else None
        elif line.startswith("@@") and (hunk := HUNK.match(line)):
            header = False
            if current is not None:
                count = 1 if hunk["count"] is None else int(hunk["count"])
                spans.setdefault(current, []).append((int(hunk["start"]), count))
    return {
        path: Change(kind, tuple(spans[path]) if path in spans else None)
        for path, kind in kinds.items()
    }


def _bounds(span: Span) -> tuple[int, int]:
    start, count = span
    low = max(start, 1)
    return low, max(start + count - 1, low)


def _hits(span: Span, lines: tuple[int, int]) -> bool:
    (start, count), (first, last) = span, lines
    if count == 0:
        return first - 1 <= start <= last
    return start <= last and start + count - 1 >= first


def touch(cited: footprint.Cited, change: Change | None) -> str | None:
    """How `change` touched one cited path, or None when it did not."""
    if change is None:
        return None
    if change.kind != "changed":
        return f"{cited.path} {change.kind}"
    if cited.lines is None or change.spans is None:
        return f"{cited.path} changed"
    hit = [_bounds(span) for span in change.spans if _hits(span, cited.lines)]
    if not hit:
        return None
    low, high = min(b[0] for b in hit), max(b[1] for b in hit)
    lines = f"line {low}" if low == high else f"lines {low}-{high}"
    return f"{cited.path} {lines} changed"


def read_of(row: dict[str, Any], audit: dict[str, Any]) -> str | None:
    """The commit a row was read at: its own `read`, else the head of the audit."""
    read = row.get("read") or store.head_of(audit)
    return str(read) if read else None


def _touched_row(
    row: dict[str, Any], read: str, changes: Mapping[str, Change]
) -> TouchedRow | None:
    reasons: tuple[str, ...]
    files: tuple[str, ...]
    try:
        cited = footprint.of_row(row)
    except ValueError as error:
        reasons, files = (str(error),), ()
    else:
        found = [(c.path, why) for c in cited if (why := touch(c, changes.get(c.path)))]
        reasons = tuple(why for _, why in found) if cited else ("the evidence cites no file",)
        files = tuple(dict.fromkeys(path for path, _ in found))
    if not reasons:
        return None
    return TouchedRow(str(row["id"]), str(row.get("requirement", "")), read, reasons, files)


def touched_rows(
    audit: dict[str, Any], head: str, changes: Mapping[str, Mapping[str, Change]]
) -> tuple[TouchedRow, ...]:
    """The `done` rows that the diff of their read commit touched. `changes` maps each read commit
    other than `head` to its parsed diff."""
    out: list[TouchedRow] = []
    for row in audit.get("rows", []):
        read = read_of(row, audit)
        if row.get("state") != WATCHED or read is None or read == head:
            continue
        touched = _touched_row(row, read, changes.get(read, {}))
        if touched is not None:
            out.append(touched)
    return tuple(out)


def max_commits(cwd: Path | None = None) -> int:
    """`specs.carryMaxCommits` of the project that holds `cwd`."""
    cap = config.load(config.find_root(cwd)).get("specs.carryMaxCommits")
    if isinstance(cap, bool) or not isinstance(cap, int) or cap < 0:
        raise SystemExit(f"ah spec: specs.carryMaxCommits is {cap!r}, not a count of commits")
    return cap


def check(audit: dict[str, Any], head: str | None, git: Git, cap: Callable[[], int]) -> Carry:
    """The carry of one audit to `head`. `git` runs git in the base repository and gives its
    output, or None on a failure. It runs only for a read commit other than `head`."""
    if head is None:
        return Carry(stale="base")
    reads = {read_of(row, audit) for row in audit.get("rows", []) if row.get("state") == WATCHED}
    reads.discard(head)
    if not reads:
        return Carry()
    limit = cap()
    counts: dict[str, int] = {}
    changes: dict[str, dict[str, Change]] = {}
    for read in sorted(reads, key=str):
        counted = git(["rev-list", "--count", f"{read}..{head}"]) if read else None
        if counted is None or not counted.isdigit() or int(counted) > limit:
            return Carry(stale="base")
        diff = git([*DIFF, str(read), head])
        if diff is None:
            return Carry(stale="base")
        counts[str(read)] = int(counted)
        changes[str(read)] = parse_diff(diff)
    spec = None if audit.get("spec_repo") else audit.get("spec")
    if spec and any(spec in found for found in changes.values()):
        return Carry(stale="spec", counts=counts)
    return Carry(counts=counts, rows=touched_rows(audit, head, changes))


def _and(ids: list[str]) -> str:
    return ids[0] if len(ids) == 1 else f"{', '.join(ids[:-1])} and {ids[-1]}"


def _cut(text: str) -> str:
    flat = " ".join(text.split())
    if len(flat) <= REQUIREMENT_WIDTH:
        return flat
    cut = flat[: REQUIREMENT_WIDTH - 3]
    return (cut.rsplit(" ", 1)[0] if " " in cut else cut).rstrip(" ,;:") + "..."


def commits(count: int) -> str:
    return f"{count} commit" if count == 1 else f"{count} commits"


def hold_note(carried: Carry, base: str) -> str:
    """The lines of one spec in the `rows-touched` hold: the move, then each row and its files."""
    ids = [row.id for row in carried.rows]
    moved = max(carried.counts.get(row.read, 0) for row in carried.rows)
    verb = "was" if len(ids) == 1 else "were"
    lines = [f"{base} moved {commits(moved)} since {_and(ids)} {verb} read"]
    lines += [
        f"  {row.id} ({_cut(row.requirement)}): {'; '.join(row.reasons)}" for row in carried.rows
    ]
    return "\n".join(lines)


def touched_line(carried: Carry) -> str:
    """The touched row IDs and how many files touched them, for a status line and a verdict note."""
    ids = ", ".join(row.id for row in carried.rows)
    files = {path for row in carried.rows for path in row.files}
    if not files:
        return f"{ids} touched, no cited file"
    return f"{ids} touched by {len(files)} {'file' if len(files) == 1 else 'files'}"
