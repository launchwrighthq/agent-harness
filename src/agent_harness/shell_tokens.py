"""The words and operators of a Bash command, read as bash reads them, for `git_scan`.

A word keeps two texts: the text with its quotes removed, and the unquoted characters alone. So
a caller can tell `'*.ts'` from `*.ts`. The text of each substitution is given apart, because
bash runs it as a command of its own.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Shell operators, longest first.
OPERATORS = (
    "&>>",
    "<<<",
    "<<-",
    ";;&",
    "&&",
    "||",
    ";;",
    ";&",
    "|&",
    "&>",
    "<<",
    "<>",
    "<&",
    ">>",
    ">&",
    ">|",
    ";",
    "&",
    "|",
    "(",
    ")",
    "<",
    ">",
    "\n",
)
# Operators that end a simple command. Every other operator is a redirection.
SEPARATORS = {"&&", ";", "\n", "||", ";;", ";&", ";;&", "&", "|", "|&", "(", ")"}
ASSIGNMENT = re.compile(r"^([A-Za-z_]\w*)\+?=")
# A word bash expands to other words: a glob, or a brace list or range.
EXPANDS = re.compile(r"[*?\[]|\{[^{}]*(,|\.\.)[^{}]*\}")
# A heredoc delimiter: one word of quoted, backslashed and plain parts, such as `'E'OF`.
DELIMITER = re.compile(
    r"""[ \t]*((?:'[^'\n]*'|"[^"\n]*"|\\[A-Za-z0-9_.\-]|[A-Za-z0-9_.\-])+)(?=[\s;&|()<>]|$)"""
)
DELIMITER_PART = re.compile(r"""'([^']*)'|"([^"]*)"|\\(.)""")
# In a `(` substitution, a `#` after one of these starts a comment.
WORD_START = " \t\n;&|()<>"
# The words that open and close a `case`, whose patterns end in an unmatched `)`.
CASE_WORD = re.compile(r"(case|esac)(?=[\s;&|()<>]|$)")
# The keywords after which a word names a command.
KEYWORD_BEFORE = {"then", "do", "else", "elif", "if", "while", "until", "{", "!", "time"}
# `$` starts an expansion only before one of these.
EXPANSION_START = re.compile(r"[A-Za-z0-9_{(@*#?$!-]")


@dataclass
class Token:
    """A word (`op` is None) or an operator. A heredoc operator holds its delimiter as `text`."""

    op: str | None = None
    # The word as bash reads it, quotes removed, expansions left as written.
    text: str = ""
    # The unquoted characters of the word; each quoted character is a NUL.
    bare: str = ""
    # True when bash substitutes part of the word: `$`, a backtick, `$( )`, `${ }`, `$'...'`. For
    # a heredoc: an unquoted delimiter and a body with `$` or a backtick.
    dynamic: bool = False
    # A heredoc body as written. A shell that reads it runs it as a script.
    body: str = ""


class ParseError(ValueError):
    """A command the tokenizer cannot read. `tokens` and `subs` hold the complete lines before
    the bad one, because bash runs them."""

    def __init__(
        self, detail: str, tokens: list[Token] | None = None, subs: list[str] | None = None
    ) -> None:
        super().__init__(detail)
        self.tokens = tokens or []
        self.subs = subs or []


def literal(word: Token) -> bool:
    """True for a word bash passes on as written: no expansion, glob, brace list or leading `~`."""
    return not word.dynamic and not EXPANDS.search(word.bare) and not word.bare.startswith("~")


def home_path(word: Token) -> bool:
    """True for an unquoted `~` or `~/...` with no other expansion: bash puts the home folder in."""
    return (
        not word.dynamic
        and not EXPANDS.search(word.bare)
        and (word.bare == "~" or word.bare.startswith("~/"))
    )


def is_heredoc(token: Token) -> bool:
    return token.op is not None and token.op.lstrip("0123456789") in ("<<", "<<-")


def unquote(text: str) -> str:
    return re.sub(r"[\"'\\]", "", text)


def command_position(before: str) -> bool:
    """True when a word after the text `before` names a command: `case` there opens a case."""
    before = before.rstrip(" \t")
    return not before or before[-1] in "(;&|\n" or before.split()[-1] in KEYWORD_BEFORE


def delimiter_at(text: str, i: int) -> tuple[str, bool, int]:
    """The heredoc delimiter at `i`, whether it is quoted, and the index after it."""
    found = DELIMITER.match(text, i)
    if not found:
        raise ParseError("a heredoc delimiter it cannot read")
    raw = found.group(1)
    name = DELIMITER_PART.sub(lambda part: next(g for g in part.groups() if g is not None), raw)
    return name, re.search(r"""['"\\]""", raw) is not None, found.end()


def heredoc_body(text: str, i: int, delimiter: str, strip: bool) -> tuple[str, int]:
    """The body that starts at `i`, and the index of the line after its delimiter line."""
    lines: list[str] = []
    while i < len(text):
        end = text.find("\n", i)
        end = len(text) if end < 0 else end
        line = text[i:end]
        i = end + 1
        if (line.lstrip("\t") if strip else line) == delimiter:
            break
        lines.append(line)
    return "\n".join(lines), min(i, len(text))


def quote_end(text: str, i: int) -> int:
    """The index after the quoted part that starts at `i`."""
    end = i + 1
    while end < len(text) and text[end] != text[i]:
        end += 2 if text[i] == '"' and text[end] == "\\" else 1
    return end + 1


def closing(text: str, start: int, open_: str, close: str) -> int:
    """The index of the `close` that matches `text[start]`, skipping quotes, escapes and heredoc
    bodies.

    In a `(` substitution a `#` that starts a word opens a comment, and the `)` after a `case`
    pattern closes nothing, as in bash: `$(echo # )` runs on to the next line.
    """
    depth = 0
    cases: list[int] = []
    waiting: list[tuple[str, bool]] = []
    script = open_ == "(" and not text.startswith("((", start)
    i = start
    while i < len(text):
        char = text[i]
        if char == "\\":
            i += 2
            continue
        if char in "'\"":
            i = quote_end(text, i)
            continue
        if script and text.startswith("<<", i):
            if text.startswith("<<<", i):
                i += 3
                continue
            strip = text.startswith("<<-", i)
            delimiter, _, i = delimiter_at(text, i + (3 if strip else 2))
            waiting.append((delimiter, strip))
            continue
        if char == "\n" and waiting:
            i += 1
            for delimiter, strip in waiting:
                _, i = heredoc_body(text, i, delimiter, strip)
            waiting.clear()
            continue
        if script and i > start and text[i - 1] in WORD_START:
            if char == "#":
                newline = text.find("\n", i)
                i = len(text) if newline < 0 else newline
                continue
            if (keyword := CASE_WORD.match(text, i)) and command_position(text[start + 1 : i]):
                if keyword.group(1) == "case":
                    cases.append(depth)
                elif cases:
                    cases.pop()
                i = keyword.end()
                continue
        if char == open_:
            depth += 1
        elif char == close and not (cases and depth == cases[-1]):
            depth -= 1
            if depth == 0:
                return i
        i += 1
    raise ParseError(f"an unclosed `{open_}`")


def backtick_end(text: str, i: int) -> int:
    """The index of the backtick that closes the one at `i`."""
    end = i + 1
    while end < len(text) and text[end] != "`":
        end += 2 if text[end] == "\\" else 1
    if end >= len(text):
        raise ParseError("an unclosed backtick")
    return end


def substitutions(text: str) -> list[str]:
    """The commands that bash substitutes in `text`, which is itself data: a heredoc body or the
    inside of `${ }`."""
    out: list[str] = []
    i = 0
    while i < len(text):
        if text[i] == "\\":
            i += 2
        elif text.startswith("$(", i):
            end = closing(text, i + 1, "(", ")")
            out.append(text[i + 2 : end])
            i = end + 1
        elif text[i] == "`":
            end = backtick_end(text, i)
            out.append(text[i + 1 : end])
            i = end + 1
        else:
            i += 1
    return out


def parse(command: str) -> tuple[list[Token], list[str]]:
    """The tokens of the command, and the text of each substitution in it.

    A substitution stays inside its word. Raises ParseError on text that bash cannot read.
    """
    reader = _Tokenizer(command)
    try:
        reader.run()
    except ParseError as error:
        lines = [k for k, token in enumerate(reader.tokens) if token.op == "\n"]
        done = reader.tokens[: lines[-1]] if lines else []
        raise ParseError(str(error), done, reader.subs) from error
    return reader.tokens, reader.subs


class _Tokenizer:
    def __init__(self, command: str) -> None:
        self.command = command
        self.tokens: list[Token] = []
        self.subs: list[str] = []
        self.pending: list[tuple[Token, bool, bool]] = []
        self.word: Token | None = None

    def run(self) -> None:
        i = 0
        while i < len(self.command):
            i = self._step(i)
        self._flush()

    def _put(self, text: str, quoted: bool = False, dynamic: bool = False) -> None:
        if self.word is None:
            self.word = Token()
        self.word.text += text
        self.word.bare += "\0" * len(text) if quoted else text
        self.word.dynamic |= dynamic

    def _flush(self) -> None:
        if self.word is not None:
            self.tokens.append(self.word)
            self.word = None

    def _step(self, i: int) -> int:
        command = self.command
        char = command[i]
        if char in " \t\r":
            self._flush()
            return i + 1
        if char == "#" and self.word is None:
            newline = command.find("\n", i)
            return len(command) if newline < 0 else newline
        if char == "\\":
            if command[i + 1 : i + 2] != "\n":
                self._put(command[i + 1 : i + 2] or "\\", quoted=True)
            return i + 2
        if char == "'":
            end = command.find("'", i + 1)
            if end < 0:
                raise ParseError("an unclosed single quote")
            self._put(command[i + 1 : end], quoted=True)
            return end + 1
        if command.startswith("$'", i):
            return self._ansi(i)
        if char == '"':
            return self._double(i + 1)
        if char == "$":
            return self._dollar(i)
        if char == "`":
            return self._backtick(i)
        if char in "<>" and command[i + 1 : i + 2] == "(":
            end = closing(command, i + 1, "(", ")")
            self.subs.append(command[i + 2 : end])
            self._put(command[i : end + 1], dynamic=True)
            return end + 1
        if self.word is None and command.startswith("((", i):
            end = closing(command, i, "(", ")")
            if command[end - 1] == ")":
                self.subs.extend(substitutions(command[i:end]))
                self._put(command[i : end + 1], quoted=True)
                return end + 1
        return self._operator(i)

    def _operator(self, i: int) -> int:
        command = self.command
        op = next((o for o in OPERATORS if command.startswith(o, i)), None)
        if op is None:
            self._put(command[i])
            return i + 1
        prefix = ""
        if op[0] in "<>" and self.word is not None and self.word.bare.isdigit():
            prefix, self.word = self.word.text, None
        self._flush()
        i += len(op)
        if op in ("<<", "<<-"):
            delimiter, quoted, i = delimiter_at(command, i)
            token = Token(op=prefix + op, text=delimiter)
            self.tokens.append(token)
            self.pending.append((token, quoted, op == "<<-"))
            return i
        self.tokens.append(Token(op=prefix + op))
        if op == "\n" and self.pending:
            return self._bodies(i)
        return i

    def _bodies(self, i: int) -> int:
        for token, quoted, strip in self.pending:
            token.body, i = heredoc_body(self.command, i, token.text, strip)
            if not quoted and ("$" in token.body or "`" in token.body):
                token.dynamic = True
                self.subs.extend(substitutions(token.body))
        self.pending.clear()
        return i

    def _dollar(self, i: int) -> int:
        command = self.command
        following = command[i + 1 : i + 2]
        if following not in ("(", "{"):
            self._put("$", dynamic=bool(EXPANSION_START.match(following)))
            return i + 1
        end = closing(command, i + 1, following, ")" if following == "(" else "}")
        inner = command[i + 2 : end]
        arithmetic = command.startswith("$((", i) and command[end - 1] == ")"
        if following == "(" and not arithmetic:
            self.subs.append(inner)
        else:
            self.subs.extend(substitutions(inner))
        self._put(command[i : end + 1], dynamic=True)
        return end + 1

    def _backtick(self, i: int) -> int:
        end = backtick_end(self.command, i)
        self.subs.append(self.command[i + 1 : end])
        self._put(self.command[i : end + 1], dynamic=True)
        return end + 1

    def _ansi(self, i: int) -> int:
        end = i + 2
        while end < len(self.command) and self.command[end] != "'":
            end += 2 if self.command[end] == "\\" else 1
        if end >= len(self.command):
            raise ParseError("an unclosed $' quote")
        self._put(self.command[i : end + 1], dynamic=True)
        return end + 1

    def _double(self, i: int) -> int:
        command = self.command
        self._put("", quoted=True)
        while i < len(command):
            char = command[i]
            if char == '"':
                return i + 1
            if char == "\\" and i + 1 < len(command) and command[i + 1] in '$`"\\\n':
                if command[i + 1] != "\n":
                    self._put(command[i + 1], quoted=True)
                i += 2
            elif char == "$":
                i = self._dollar(i)
            elif char == "`":
                i = self._backtick(i)
            else:
                self._put(char, quoted=True)
                i += 1
        raise ParseError("an unclosed double quote")
