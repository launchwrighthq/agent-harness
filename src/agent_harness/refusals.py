"""`ah refusals`: the Bash calls that a hook refused, counted from the transcripts on this machine.

The transcripts of the main checkout and of its worktrees are read. A refused call is a tool result
that carries the refusal of a PreToolUse hook. The report prints counts. `--show` also prints the
commands, which can hold a private value, so it is for the terminal of the user.
"""

from __future__ import annotations

import argparse
import re
from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from agent_harness import HarnessError, config
from agent_harness.work import status
from agent_harness.worktree import main_checkout

# How the client opens the result of a call that a hook refused. A hook that refuses with exit 2
# also gets its command line in brackets.
REFUSED = re.compile(r"PreToolUse:Bash hook error: (?:\[[^\]\n]*\]: )?")

# A transcript names no hook, so the reason of a refusal tells which one gave it. The first match
# wins. The two env guards share the reasons of an `ah env` step.
ENV_GUARDS = "deny-env-reads or bash-read-guard"
OTHER = "another hook"
REASONS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "deny-foreign-branch-moves",
        re.compile(r"landing is yours|joins lines with a backslash and also holds"),
    ),
    ("worktree-path-guard", re.compile(r"^A worktree goes in ")),
    ("local-run-guard", re.compile(r"runs? on the remote runner")),
    (ENV_GUARDS, re.compile(r"^ah env ")),
    (
        "deny-env-reads",
        re.compile(r"is a credential backup in the tree|holds live production credentials"),
    ),
    ("bash-read-guard", re.compile(r"bash-read-guard|secrets\.md` forbids reading")),
    (
        "workspace-guard",
        re.compile(
            r"workspace-guard|^git would (?:run|change|write)|^Cannot check Git|^Mutate only"
            r"|^Never (?:move|stash|expire)"
            r"|^Do not (?:set|pass|change|add a remote|move a worktree)|^Stage the named files"
            r"|^Restore only|^Create worktrees|^Name the (?:new )?worktree|^`git "
            r"|^Run `git worktree move`|^Move a worktree|update the local base branch"
            r"|^Write the value of `git|^Use a worktree path|(?:would|what would) (?:lose|be lost)"
        ),
    ),
)


@dataclass(frozen=True)
class Refusal:
    """One refused Bash call: what it was, where and in which session it ran, and who refused it."""

    at: datetime
    command: str
    cwd: str
    session: str
    hook: str
    reason: str


@dataclass
class Reading:
    calls: int = 0
    refusals: list[Refusal] = field(default_factory=list)


def hook_of(reason: str) -> str:
    """The hook that gives refusals with this reason."""
    return next((hook for hook, pattern in REASONS if pattern.search(reason)), OTHER)


def transcript_folders(root: Path, projects_root: Path) -> list[Path]:
    """The transcript folders of the main checkout of `root` and of its worktrees.

    The client names a folder after the path, with one `-` for each character that is no letter
    and no digit.
    """
    name = re.sub(r"[^A-Za-z0-9]", "-", str(main_checkout(root)))
    if not projects_root.is_dir():
        return []
    return sorted(
        folder
        for folder in projects_root.iterdir()
        if folder.is_dir()
        and (folder.name == name or folder.name.startswith(f"{name}--claude-worktrees-"))
    )


def _files(folders: Iterable[Path], since: datetime) -> Iterator[Path]:
    """The transcripts, subagents included, that were written after `since`."""
    for folder in folders:
        for path in sorted(folder.rglob("*.jsonl")):
            if datetime.fromtimestamp(path.stat().st_mtime, UTC) >= since:
                yield path


def _blocks(record: status.Record, kind: str) -> Iterator[dict[str, Any]]:
    message = record.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    for block in content if isinstance(content, list) else []:
        if isinstance(block, dict) and block.get("type") == kind:
            yield block


def read(folders: Iterable[Path], since: datetime = status.NO_TIME) -> Reading:
    """The Bash calls since `since` and the ones that a hook refused.

    A resumed session copies the records of the session before it, so a call counts once per id.
    """
    calls: dict[str, tuple[status.Record, str]] = {}
    reasons: dict[str, str] = {}
    for path in _files(folders, since):
        for record in status.load_records([path]):
            if record["_ts"] < since:
                continue
            if record.get("type") == "assistant":
                for block in _blocks(record, "tool_use"):
                    command = (block.get("input") or {}).get("command")
                    if block.get("name") == "Bash" and isinstance(command, str):
                        calls.setdefault(str(block.get("id")), (record, command))
            elif record.get("type") == "user":
                for block in _blocks(record, "tool_result"):
                    text = status.text_of(block.get("content"))
                    found = REFUSED.match(text) if block.get("is_error") else None
                    if found:
                        reasons.setdefault(str(block.get("tool_use_id")), text[found.end() :])
    refusals = [
        Refusal(
            at=record["_ts"],
            command=command,
            cwd=str(record.get("cwd") or ""),
            session=str(record.get("sessionId") or ""),
            hook=hook_of(reasons[call]),
            reason=reasons[call],
        )
        for call, (record, command) in calls.items()
        if call in reasons
    ]
    return Reading(len(calls), sorted(refusals, key=lambda refusal: refusal.at))


def share(part: int, whole: int) -> str:
    return f"{part:,} of {whole:,} ({part / whole:.1%})" if whole else "0 of 0"


def hook_lines(hooks: Iterable[str]) -> list[str]:
    """One line per hook with its count, the largest first."""
    counts = Counter(hooks).most_common()
    width = max((len(hook) for hook, _ in counts), default=0)
    return [f"  {hook.ljust(width)}  {count:,}" for hook, count in counts]


def shown(refusal: Refusal, hook: str, reason: str) -> str:
    """One refused command with its hook, its folder and the start of the reason."""
    command = refusal.command.replace("\n", "\n    ")
    return f"\n{hook}, in {refusal.cwd}\n    {command}\n  {status.excerpt(reason)}"


def _days(text: str) -> int:
    if not text.isdecimal() or int(text) == 0:
        raise argparse.ArgumentTypeError(f"{text!r} is no number of days, such as 7")
    return int(text)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ah refusals",
        description="Count the Bash calls of this project that a hook refused.",
    )
    parser.add_argument(
        "--since", type=_days, metavar="DAYS", help="only the last DAYS days; default: all"
    )
    parser.add_argument(
        "--replay",
        action="store_true",
        help="give each refused command to the installed guards again, and run none of them",
    )
    parser.add_argument(
        "--show",
        action="store_true",
        help="print the refused commands, with --replay the ones that are still refused",
    )
    parser.add_argument(
        "--projects-root",
        type=Path,
        default=status.PROJECTS_ROOT,
        help="where transcripts live",
    )
    return parser


def _replay(root: Path, refusals: Sequence[Refusal], show: bool) -> int:
    """Print what the installed guards say now. Returns 1 when a guard gave no verdict."""
    from agent_harness import refusals_replay

    answers = refusals_replay.replay(root, refusals)
    denied = [(r, a) for r, a in zip(refusals, answers, strict=True) if a.verdict == "deny"]
    print(f"\nstill refused: {share(len(denied), len(refusals))}")
    for line in hook_lines(answer.hook for _, answer in denied):
        print(line)
    if asked := sum(answer.verdict == "ask" for answer in answers):
        print(f"now a question: {asked:,}")
    if gone := sum(not Path(refusal.cwd).is_dir() for refusal, _ in denied):
        print(f"still refused, from a folder that is gone: {gone:,}")
    if show:
        for refusal, answer in denied:
            print(shown(refusal, answer.hook, answer.reason))
    failed = [answer for answer in answers if answer.verdict == "failed"]
    if failed:
        print(f"no verdict: {len(failed):,}, such as {failed[0].hook}: {failed[0].reason}")
    return 1 if failed else 0


def main(argv: list[str]) -> int:
    args = _parser().parse_args(argv)
    root = config.find_root()
    folders = transcript_folders(root, args.projects_root)
    if not folders:
        raise HarnessError(f"no transcript of {root} is under {args.projects_root}")
    since = datetime.now(UTC) - timedelta(days=args.since) if args.since else status.NO_TIME
    reading = read(folders, since)
    period = f"since {since:%Y-%m-%d %H:%M} UTC" if args.since else "in every transcript"
    print(f"Bash calls {period}: {reading.calls:,}")
    print(f"refused by a hook: {share(len(reading.refusals), reading.calls)}")
    for line in hook_lines(refusal.hook for refusal in reading.refusals):
        print(line)
    if args.replay:
        return _replay(root, reading.refusals, args.show)
    if args.show:
        for refusal in reading.refusals:
            print(shown(refusal, refusal.hook, refusal.reason))
    return 0
