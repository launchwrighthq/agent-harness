"""Which of some files the writing tool calls of one session named.

Several sessions share one checkout, so `git status` lists the specs of every session. A file is
this session's when a tool call of the session or of one of its subagents names it: the path of a
Write, Edit, MultiEdit or NotebookEdit call, or a shell command that holds its file name. A
transcript with no tool call in the Claude Code format, such as a Codex one, filters nothing.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

FILE_TOOLS = frozenset({"Write", "Edit", "MultiEdit", "NotebookEdit"})
SHELL_TOOLS = frozenset({"Bash"})
TOOL_USE = b'"tool_use"'


def transcripts(main: Path) -> list[Path]:
    """The session transcript, then each subagent transcript in its folder."""
    folder = main.with_suffix("") / "subagents"
    return [main, *sorted(folder.rglob("*.jsonl"))] if folder.is_dir() else [main]


def tool_calls(line: bytes) -> Iterator[tuple[str, dict[str, Any]]]:
    """The name and the input of each tool call of one transcript record."""
    try:
        record = json.loads(line)
    except ValueError:
        return
    message = record.get("message") if isinstance(record, dict) else None
    content = message.get("content") if isinstance(message, dict) else None
    for block in content if isinstance(content, list) else []:
        if (
            isinstance(block, dict)
            and block.get("type") == "tool_use"
            and isinstance(block.get("input"), dict)
        ):
            yield str(block.get("name")), block["input"]


def names(tool: str, tool_input: dict[str, Any], path: Path) -> bool:
    if tool in FILE_TOOLS:
        raw = tool_input.get("file_path") or tool_input.get("notebook_path")
        return isinstance(raw, str) and os.path.realpath(raw) == os.path.realpath(path)
    if tool in SHELL_TOOLS:
        command = tool_input.get("command")
        return isinstance(command, str) and path.name in command
    return False


def written(transcript: object, candidates: list[Path]) -> list[Path]:
    """The `candidates` that a writing tool call of the session names, in their order.

    Every candidate when `transcript` is no readable file or holds no tool call to judge by.
    """
    if not candidates or not isinstance(transcript, str) or not Path(transcript).is_file():
        return candidates
    keys = {path: path.name.encode() for path in candidates}
    found: set[Path] = set()
    judged = False
    for file in transcripts(Path(transcript)):
        try:
            handle = file.open("rb")
        except OSError:
            continue
        with handle:
            for line in handle:
                if TOOL_USE not in line:
                    continue
                judged = True
                hits = [path for path, key in keys.items() if path not in found and key in line]
                for tool, tool_input in tool_calls(line) if hits else ():
                    found.update(path for path in hits if names(tool, tool_input, path))
        if len(found) == len(candidates):
            break
    return [path for path in candidates if path in found] if judged else candidates
