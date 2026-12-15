"""Shell script and shell session: commands, options, quotes, variables, heredocs and comments.

The script lexer has a `command` state, where the next word is a command name, and an `args`
state after it. A `console` block is a session: a line that starts with `$ ` or `# ` is a prompt
and a command, a line that ends in a backslash takes the next line with it, and every other line
is output.
"""

from __future__ import annotations

from agent_harness.spec.blocks.highlight import Rule, Sub, Token, merge, rule, tokenize

KEYWORD = (
    r"(?:if|then|else|elif|fi|for|while|until|do|done|case|esac|in|function|select|time"
    r"|coproc|\[\[|\]\]|[!{}])(?![^\s;|&()])"
)
DECLARE = r"(?:export|local|readonly|declare|typeset)(?![^\s;|&()])"
WORD = r"[^\s;|&()<>'\"`$\\]+"
VARIABLE = r"\$\{[^}\n]*\}?|\$(?:[A-Za-z_]\w*|[0-9@*#?$!-])"
COMMENT = r"(?<![^\s;|&(])#[^\n]*"
HEREDOC = (
    r"(<<-?)([ \t]*['\"]?)([A-Za-z_]\w*)(['\"]?)([^\n]*)"
    r"(\n(?:[^\n]*\n)*?)([ \t]*)(\3)(?=\n|\Z)"
)


def _args_line(text: str) -> list[Token]:
    return tokenize(text, STATES, "args")


SHARED: list[Rule] = [
    rule(r"\\\n|\\.", "text"),
    rule(COMMENT, "c"),
    rule(r"<<<", "o"),
    rule(HEREDOC, ("o", "s", "k", "s", Sub(_args_line), "s", "text", "k")),
    rule(r"'[^']*'?", "s"),
    rule(r"\$'(?:\\.|[^'\\])*'?", "s"),
    rule('"', "s", push="quoted"),
    rule(r"\$\(", "o", push="command"),
    rule(r"`[^`]*`?", "s"),
    rule(VARIABLE, "v"),
    rule(r"(?:\d*>>?|\d*<|&>)(?:&\d|&-)?", "o"),
    rule(r"\)", "o", pop=True),
    rule(r"\(", "o", push="command"),
]
SEPARATOR = r"\|\||&&|;;|[|;&]"

STATES = {
    "command": [
        rule(r"[ \t]+|\n", "text"),
        rule(COMMENT, "c"),
        rule(
            r"([A-Za-z_]\w*)(\+?=)((?:'[^']*'|\"(?:\\.|[^\"\\])*\"|[^\s;|&()<>'\"`])*)",
            ("v", "o", "s"),
        ),
        rule(DECLARE, "k", pop=True, push="args"),
        rule(KEYWORD, "k"),
        rule(SEPARATOR, "o"),
        rule(WORD, "f", pop=True, push="args"),
        *SHARED,
    ],
    "args": [
        rule(r"[ \t]+", "text"),
        rule(r"\n", "text", pop=True, push="command"),
        rule(SEPARATOR, "o", pop=True, push="command"),
        rule(r"(?<!\S)--?[A-Za-z0-9][\w.-]*=?", "p"),
        rule(r"(?<![^\s=])\d+(?:\.\d+)?(?![^\s;|&)])", "n"),
        *SHARED,
        rule(WORD, "text"),
    ],
    "quoted": [
        rule(r"\\[\s\S]", "s"),
        rule(r"\$\(", "o", push="command"),
        rule(VARIABLE, "v"),
        rule('"', "s", pop=True),
        rule(r"[^\"\\$]+", "s"),
        rule(r"\$", "s"),
    ],
}


def bash(source: str) -> list[Token]:
    return tokenize(source, STATES, "command")


def _command_end(lines: list[str], index: int) -> int:
    while lines[index].endswith("\\") and index + 1 < len(lines):
        index += 1
    return index


def console(source: str) -> list[Token]:
    out: list[Token] = []
    lines = source.split("\n")
    index = 0
    while index < len(lines):
        line = lines[index]
        if line.startswith(("$ ", "# ")):
            end = _command_end(lines, index)
            out.append(("prompt", line[:2]))
            out.extend(bash("\n".join([line[2:], *lines[index + 1 : end + 1]])))
            index = end
        else:
            out.append(("out", line))
        if index + 1 < len(lines):
            out.append(("text", "\n"))
        index += 1
    return merge(out)
