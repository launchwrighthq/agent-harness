"""The words, the quotes and the command borders of a command line, each with its place in the text.

`shell_steps` gives the words that bash passes to a command. This module gives what stands
between the commands: the pipes, the groups and the lists. `outline` blanks what is no
command of the line itself, so a caller can split the rest on its operators.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import NamedTuple

from agent_harness import shell_steps

# The characters that end a word and stand for themselves.
OPERATORS = {";", "|", "&", "(", ")", "{", "}", "<", ">", "\n"}


class Word(NamedTuple):
    """One word of the command line and where it sits in the raw text."""

    text: str
    start: int
    end: int
    # The raw word holds a `*`, `?` or `[` outside quotes and not escaped, which bash expands.
    open_glob: bool
    # A shell operator such as `|` or `;`, not a quoted or escaped `|` or `;`.
    operator: bool = False


def word_spans(text: str) -> list[Word]:
    """Every word of the command line, quoting honoured, each shell operator its own word."""
    out: list[Word] = []
    current = ""
    quoted = False
    open_glob = False
    start: int | None = None
    quote: str | None = None

    def flush(end: int) -> None:
        nonlocal current, quoted, open_glob, start
        if current != "" or quoted:
            out.append(Word(current, end if start is None else start, end, open_glob))
        current = ""
        quoted = False
        open_glob = False
        start = None

    i = 0
    while i < len(text):
        char = text[i]
        if quote is None and start is None and char not in OPERATORS and not char.isspace():
            start = i
        if quote is not None:
            if char == quote:
                quote = None
            elif quote == '"' and char == "\\" and i + 1 < len(text):
                i += 1
                current += text[i]
            else:
                current += char
        elif char in ("'", '"'):
            quote = char
            quoted = True
        elif char == "\\" and i + 1 < len(text):
            i += 1
            current += text[i]
        elif char in OPERATORS:
            flush(i)
            out.append(Word(char, i, i + 1, False, True))
        elif re.match(r"\s", char):
            flush(i)
        else:
            open_glob = open_glob or char in "*?["
            current += char
        i += 1
    flush(len(text))
    return out


def words(text: str) -> list[str]:
    """Every word of the command line, quoting honoured, each shell operator its own word."""
    return [word.text for word in word_spans(text)]


def blanked(text: str, spans: list[tuple[int, int]]) -> str:
    """`text` with every character of `spans` but a newline turned into a blank."""
    chars = list(text)
    for start, end in spans:
        for k in range(start, end):
            if chars[k] != "\n":
                chars[k] = " "
    return "".join(chars)


# A heredoc operator and its delimiter. `<<<` is a here string, and `$((1<<3))` a shift.
HEREDOC_OPEN = re.compile(r"(?<!<)<<(?!<)(-?)\s*(['\"]?)\\?([A-Za-z_][A-Za-z0-9_]*)\2")


def heredoc_masked(text: str) -> str:
    """`text` with each heredoc body and its closing delimiter blanked, newlines kept.

    A body line is data or a program, never a command line of this shell. A body that never
    closes blanks every line after it, which makes fewer words patterns.
    """
    out: list[str] = []
    pending: list[tuple[str, bool]] = []
    for line in text.split("\n"):
        if pending:
            delimiter, tabs = pending[0]
            if (line.lstrip("\t") if tabs else line) == delimiter:
                pending.pop(0)
            out.append(" " * len(line))
            continue
        out.append(line)
        pending.extend((m.group(3), m.group(1) == "-") for m in HEREDOC_OPEN.finditer(line))
    return "\n".join(out)


def substitutions(text: str, backticks: bool = False) -> list[tuple[int, int]]:
    """The inner span of each outermost `$(...)` of `text` that is not in single quotes, and of
    each backtick, `<(...)` and `>(...)` substitution with `backticks`."""
    return [(start, end) for kind, start, end in regions(text, backticks) if kind == "command"]


def regions(text: str, backticks: bool) -> Iterator[tuple[str, int, int]]:
    """The inner span of each outermost substitution (`command`) of `text`, and the whole span of
    each `$((...))` (`number`) and each `# ...` (`comment`)."""
    quote: str | None = None
    at = 0
    while at < len(text):
        char = text[at]
        if quote == "'":
            quote = None if char == "'" else quote
        elif char == "\\":
            at += 1
        elif char == "'" and quote is None:
            quote = "'"
        elif char == '"':
            quote = None if quote == '"' else '"'
        elif char == "#" and quote is None and (at == 0 or text[at - 1] in " \t\n;&|()"):
            end = text.find("\n", at)
            end = len(text) if end < 0 else end
            yield "comment", at, end
            at = end - 1
        elif text.startswith("$((", at):
            closed = closing_paren(text, at + 2)
            if closed is not None:
                yield "number", at, closed + 1
            at += 2
        elif text.startswith("$(", at) or (
            backticks and quote is None and text.startswith(("<(", ">("), at)
        ):
            closed = closing_paren(text, at + 2)
            if closed is None:
                return
            yield "command", at + 2, closed
            at = closed
        elif backticks and char == "`":
            end = text.find("`", at + 1)
            end = len(text) if end < 0 else end
            yield "command", at + 1, end
            at = end
        at += 1


def closing_paren(text: str, at: int) -> int | None:
    """The index of the `)` that closes a `$(` whose body starts at `at`, quotes honoured."""
    depth = 1
    quote: str | None = None
    while at < len(text):
        char = text[at]
        if quote == "'":
            quote = None if char == "'" else quote
        elif char == "\\":
            at += 1
        elif quote == '"':
            quote = None if char == '"' else quote
        elif char in "'\"":
            quote = char
        elif char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                return at
        at += 1
    return None


# The words, the redirections and the joiner of one simple command.
SimpleCommand = tuple[list[Word], list[str], str]


def simple_commands(spans: list[Word]) -> list[SimpleCommand]:
    """The words, the redirections and the joiner after each simple command of `spans`.

    A redirection is one text such as `2>/dev/null` or `2>&1`. A joiner is `|`, `||`, `&&`,
    `|&`, `;`, `&`, a newline, or empty at the end.
    """
    out: list[SimpleCommand] = []
    words: list[Word] = []
    redirects: list[str] = []
    k = 0
    while k < len(spans):
        word = spans[k]
        if not word.operator:
            words.append(word)
            k += 1
            continue
        both = word.text == "&" and k + 1 < len(spans) and spans[k + 1].text == ">"
        if word.text in "<>" or (both and spans[k + 1].start == word.end):
            number = words and words[-1].text.isdigit() and words[-1].end == word.start
            redirect = words.pop().text if number else ""
            redirect += word.text
            k += 1
            while k < len(spans) and spans[k].operator and spans[k].text in "<>&":
                redirect += spans[k].text
                k += 1
            if k < len(spans) and not spans[k].operator:
                redirect += spans[k].text
                k += 1
            redirects.append(redirect)
            continue
        joiner = word.text
        k += 1
        if joiner in "|&" and k < len(spans) and spans[k].text in "|&" and spans[k].operator:
            joiner += spans[k].text
            k += 1
        out.append((words, redirects, joiner))
        words, redirects = [], []
    out.append((words, redirects, ""))
    return out


def without_substitutions(text: str) -> str:
    """`text` with each command substitution as the unknown variable `${_}`."""
    text = re.sub(r"\$\(\([^()]*\)\)", "0", text)
    for start, end in reversed(substitutions(text, backticks=True)):
        opening = 1 if text[start - 1] == "`" else 2
        text = text[: start - opening] + "${_}" + text[end + 1 :]
    return text


@dataclass(frozen=True)
class Outline:
    """The parts of a command line."""

    # The steps, or None when the parser cannot read the line.
    steps: list[shell_steps.Step] | None
    # The line at its own length: each heredoc body and comment blank, each substitution `_`.
    masked: str
    # The inner span of each substitution.
    substitutions: list[tuple[int, int]]


def outline(text: str) -> Outline:
    steps: list[shell_steps.Step] | None
    try:
        steps = shell_steps.parse(text)
        known = heredoc_spans(steps, text)
        bare = blanked(text, known)
        # The parser gives no step for the heredoc of a loop or a group: `done <<EOF`.
        if len(HEREDOC_OPEN.findall(bare)) > len(known):
            bare = heredoc_masked(bare)
    except shell_steps.ShellSyntaxError:
        steps = None
        bare = heredoc_masked(text)
    chars = list(bare)
    inner: list[tuple[int, int]] = []
    for kind, start, end in regions(bare, backticks=True):
        fill = " " if kind == "comment" else "_"
        if kind == "command":
            inner.append((start, end))
            start, end = start - (1 if bare[start - 1] == "`" else 2), min(end + 1, len(bare))
        chars[start:end] = fill * (end - start)
    return Outline(steps, "".join(chars), inner)


def heredoc_spans(steps: list[shell_steps.Step], text: str) -> list[tuple[int, int]]:
    """The span of each heredoc body of `steps` in `text`, those of its substitutions too.

    The parser reads a backtick substitution as a text of its own, so a span counts only when it
    holds the body.
    """
    out: list[tuple[int, int]] = []
    for step in steps:
        for doc in step.heredocs:
            lines = text[doc.start : doc.end].split("\n")
            shown = doc.body.split("\n")[:-1]
            if doc.end > doc.start and [x.lstrip("\t") for x in lines] == [
                x.lstrip("\t") for x in shown
            ]:
                out.append((doc.start, doc.end))
        for nested in step.nested:
            out.extend(heredoc_spans(nested, text))
    return out
