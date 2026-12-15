"""Which ID-shaped tokens of a reply are row IDs of this session's specs.

The shape test of `reply` also finds product names, such as the storage services of Amazon and
Cloudflare. A token is a row ID here when a spec that a tool call of the session or of its
subagents named has a table row with that ID, and the session never wrote the token as a name:
right after a capitalized word inside a sentence, or right before a word of `NAME_NOUNS`, such as
"bucket". `None` means no transcript to judge by, such as a Codex one: the shape test stands alone.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from agent_harness.spec import own_writes

MARKDOWN_PATH = re.compile(r"(?:/|\b)[\w./@-]*[\w-]\.md\b")
# The first cell of a table row is one ID, as in a Done means or a decisions table.
TABLE_ID = re.compile(r"^\|\s*\**([A-Z]\d{1,3})\**\s*\|", re.MULTILINE)
SPEC_MARK = re.compile(r"^Status:", re.MULTILINE)
SPEC_HEAD = 4096
NAME_NOUNS = (
    "account|accounts|API|bucket|buckets|console|credentials|driver|drivers|endpoint|endpoints|"
    "instance|instances|key|keys|object|objects|region|regions|service|storage|token|tokens"
)
# Mid-sentence, so the capitalized word before the token is a name and no sentence start.
NAME_AFTER = re.compile(r"(?<=[a-z,;:(] )[A-Z][A-Za-z]+ ([A-Z]\d{1,3})\b")
NAME_BEFORE = re.compile(rf"\b([A-Z]\d{{1,3}}) (?:{NAME_NOUNS})\b")


def _strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [text for item in value.values() for text in _strings(item)]
    if isinstance(value, list):
        return [text for item in value for text in _strings(item)]
    return []


def _spec_ids(path: Path, seen: dict[Path, set[str]]) -> set[str]:
    """The table row IDs of `path` when it is a spec, read once per path."""
    if path not in seen:
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            text = ""
        seen[path] = set(TABLE_ID.findall(text)) if SPEC_MARK.search(text[:SPEC_HEAD]) else set()
    return seen[path]


def _texts(record: dict[str, Any]) -> list[str]:
    """The words of the user and of the model in one record, without tool input or output."""
    message = record.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if record.get("type") == "user" and isinstance(content, str):
        return [content]
    if record.get("type") != "assistant" or not isinstance(content, list):
        return []
    return [b["text"] for b in content if isinstance(b, dict) and isinstance(b.get("text"), str)]


def names(text: str) -> set[str]:
    """The ID-shaped tokens that `text` writes as names."""
    return {*NAME_AFTER.findall(text), *NAME_BEFORE.findall(text)}


def row_ids(transcript: object, cwd: Path, reply: str) -> set[str] | None:
    """The row IDs of the session's specs, less the tokens the session or `reply` names."""
    if not isinstance(transcript, str) or not Path(transcript).is_file():
        return None
    main = Path(transcript)
    ids: set[str] = set()
    named = names(reply)
    seen: dict[Path, set[str]] = {}
    judged = False
    for file in own_writes.transcripts(main):
        try:
            handle = file.open("rb")
        except OSError:
            continue
        with handle:
            for line in handle:
                if own_writes.TOOL_USE in line:
                    judged = True
                    for _, tool_input in own_writes.tool_calls(line):
                        for text in _strings(tool_input):
                            for raw in MARKDOWN_PATH.findall(text):
                                ids |= _spec_ids((cwd / raw).resolve(), seen)
                if file == main and (b'"text"' in line or b'"type":"user"' in line):
                    named |= _named_in(line)
    return ids - named if judged else None


def _named_in(line: bytes) -> set[str]:
    try:
        record = json.loads(line)
    except ValueError:
        return set()
    texts = _texts(record) if isinstance(record, dict) else []
    return {token for text in texts for token in names(text)}
