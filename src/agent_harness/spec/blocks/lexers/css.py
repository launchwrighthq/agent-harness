"""CSS: selectors, at-rules, properties, custom properties, values, colours and comments.

The `root` state reads selectors. A `{` enters the `rules` state, where a name before a colon is
a property, and the text before a nested `{` is a selector again.
"""

from __future__ import annotations

from agent_harness.spec.blocks.highlight import (
    BLOCK_COMMENT,
    DQ_LINE,
    SQ_LINE,
    WS,
    Rule,
    Sub,
    Token,
    lexer,
    rule,
    tokenize,
)


def _selector(text: str) -> list[Token]:
    return tokenize(text, STATES, "root")


NUMBER = r"(?<![\w-])[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:%|[A-Za-z]+)?"
SHARED: list[Rule] = [
    rule(WS, "text"),
    rule(BLOCK_COMMENT, "c"),
    rule(DQ_LINE, "s"),
    rule(SQ_LINE, "s"),
    rule(r"\{", "text", push="rules"),
    rule(r"\}", "text", pop=True),
    rule(r"@[\w-]+", "k"),
]

STATES = {
    "root": [
        *SHARED,
        rule(r"\.[\w-]+", "t"),
        rule(r"#[\w-]+", "v"),
        rule(r"::?[\w-]+", "f"),
        rule(r"\[[^\]\n]*\]?", "p"),
        rule(NUMBER, "n"),
        rule(r"[A-Za-z][\w-]*", "k"),
        rule(r"[>+~*&]", "o"),
    ],
    "rules": [
        *SHARED,
        rule(r"[^;{}]++(?=\{)", Sub(_selector)),
        rule(r"--[\w-]+", "v"),
        rule(r"([A-Za-z-][\w-]*)([ \t]*)(:)(?!:)", ("p", "text", "text")),
        rule(r"!important\b", "k"),
        rule(r"#[\da-fA-F]{3,8}\b", "n"),
        rule(r"(url)(\()([^)'\"\n]*)(\))", ("f", "text", "s", "text")),
        rule(r"[\w-]+(?=\()", "f"),
        rule(NUMBER, "n"),
        rule(r"[A-Za-z_-][\w-]*", "text"),
    ],
}

lex = lexer(STATES)
