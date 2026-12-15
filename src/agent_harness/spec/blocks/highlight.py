"""The regex tokenizer that the built-in code lexers share.

A lexer is a table of states. A state is an ordered list of rules, and the first rule whose
pattern matches at the current position wins. A rule gives one token kind for its match, or one
action per top-level group, and it can push or pop a state. The tokenizer reads the whole block
at once, so a string or a comment that spans lines keeps its colour. Text that no rule matches
becomes a `text` token, so the joined texts of the result always equal the input.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from agent_harness.spec.extensions import Lexer

Token = tuple[str, str]

# After this many empty matches in a row the next character is text, so a push and pop loop ends.
_MAX_STALLS = 4

WS = r"\n|[ \t\r\f\v]+"
BLOCK_COMMENT = r"/\*[\s\S]*?(?:\*/|\Z)"
DQ_LINE = r'"(?:\\.|[^"\\\n])*"?'
SQ_LINE = r"'(?:\\.|[^'\\\n])*'?"
NUMBER = (
    r"(?:0[xX][\da-fA-F_]+|0[bB][01_]+|0[oO][0-7_]+"
    r"|(?:\d[\d_]*(?:\.[\d_]*)?|\.\d[\d_]*)(?:[eE][+-]?\d[\d_]*)?)"
)


@dataclass(frozen=True)
class Words:
    """A kind chosen by the matched word: `table[word]`, else `default`."""

    table: Mapping[str, str]
    default: str = "text"
    fold: bool = False

    def kind(self, word: str) -> str:
        return self.table.get(word.lower() if self.fold else word, self.default)


@dataclass(frozen=True)
class Sub:
    """The match goes through another lexer, such as a script inside an HTML tag."""

    lexer: Lexer


Action = str | Words | Sub


@dataclass(frozen=True)
class Rule:
    pattern: re.Pattern[str]
    action: Action | tuple[Action, ...]
    push: str | None = None
    pop: bool = False


States = Mapping[str, Sequence[Rule]]


def rule(
    pattern: str,
    action: Action | tuple[Action, ...],
    push: str | None = None,
    pop: bool = False,
    flags: int = 0,
) -> Rule:
    """A rule. `^` and `$` match at each line. Pop and push together replace the top state."""
    return Rule(re.compile(pattern, re.MULTILINE | flags), action, push, pop)


def words(kind: str, names: str) -> dict[str, str]:
    """A `Words` table that gives `kind` to each space-separated name."""
    return dict.fromkeys(names.split(), kind)


def merge(tokens: Sequence[Token]) -> list[Token]:
    """The tokens with empty texts dropped and neighbours of one kind joined."""
    out: list[Token] = []
    for kind, text in tokens:
        if not text:
            continue
        if out and out[-1][0] == kind:
            out[-1] = (kind, out[-1][1] + text)
        else:
            out.append((kind, text))
    return out


def _apply(action: Action, text: str) -> list[Token]:
    if isinstance(action, str):
        return [(action, text)]
    if isinstance(action, Words):
        return [(action.kind(text), text)]
    inner = action.lexer(text)
    return inner if "".join(part for _, part in inner) == text else [("text", text)]


def _emit(out: list[Token], action: Action | tuple[Action, ...], match: re.Match[str]) -> None:
    if not isinstance(action, tuple):
        out.extend(_apply(action, match.group(0)))
        return
    cursor = match.start()
    for group, part in enumerate(action, 1):
        start, end = match.span(group)
        if start < cursor:
            continue
        out.append(("text", match.string[cursor:start]))
        out.extend(_apply(part, match.group(group)))
        cursor = end
    out.append(("text", match.string[cursor : match.end()]))


def _find(source: str, pos: int, rules: Sequence[Rule]) -> tuple[Rule, re.Match[str]] | None:
    for item in rules:
        found = item.pattern.match(source, pos)
        if found is not None and (found.end() > pos or item.push or item.pop):
            return item, found
    return None


def tokenize(source: str, states: States, start: str = "root") -> list[Token]:
    """The tokens of `source`. The bottom state never pops."""
    out: list[Token] = []
    stack = [start]
    pos = 0
    stalls = 0
    while pos < len(source):
        hit = _find(source, pos, states[stack[-1]]) if stalls < _MAX_STALLS else None
        if hit is None:
            out.append(("text", source[pos]))
            pos += 1
            stalls = 0
            continue
        item, found = hit
        _emit(out, item.action, found)
        stalls = stalls + 1 if found.end() == pos else 0
        pos = found.end()
        if item.pop and len(stack) > 1:
            stack.pop()
        if item.push:
            stack.append(item.push)
    return merge(out)


def lexer(states: States, start: str = "root") -> Lexer:
    """A lexer function over a state table."""

    def tokens(source: str) -> list[Token]:
        return tokenize(source, states, start)

    return tokens
