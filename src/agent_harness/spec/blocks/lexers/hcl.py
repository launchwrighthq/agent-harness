"""HCL and Terraform: block types, attributes, interpolated strings, heredocs and comments."""

from __future__ import annotations

from agent_harness.spec.blocks.highlight import (
    BLOCK_COMMENT,
    NUMBER,
    WS,
    Rule,
    Words,
    lexer,
    rule,
    words,
)

KEYWORDS = words("k", "true false null for in if else endif endfor")
VARIABLES = words("v", "var local module data each count self path terraform")
IDENT = r"[A-Za-z_][\w-]*"
HEREDOC = r"(<<-?)(" + IDENT + r")([^\n]*\n(?:[^\n]*\n)*?)([ \t]*)(\2)(?=\n|\Z)"
BLOCK_HEAD = r"^([ \t]*)(" + IDENT + r")(?=(?:[ \t]+(?:\"[^\"\n]*\"|" + IDENT + r"))*[ \t]*\{)"

ROOT: list[Rule] = [
    rule(BLOCK_HEAD, ("text", "k")),
    rule(WS, "text"),
    rule(r"(?:#|//)[^\n]*", "c"),
    rule(BLOCK_COMMENT, "c"),
    rule(HEREDOC, ("o", "k", "s", "text", "k")),
    rule('"', "s", push="string"),
    rule(r"(" + IDENT + r")([ \t]*)(=)(?![=>])", ("p", "text", "o")),
    rule(NUMBER + r"(?![\w.])", "n"),
    rule(IDENT + r"(?:::" + IDENT + r")*(?=\()", Words(KEYWORDS, "f")),
    rule(IDENT, Words({**KEYWORDS, **VARIABLES})),
    rule(r"=>|[-+*/%=<>!&|?:]+", "o"),
]

STATES = {
    "root": ROOT,
    "string": [
        rule(r"\\.", "s"),
        rule(r"[$%]\{", "o", push="interpolation"),
        rule('"', "s", pop=True),
        rule(r"[^\"\\$%\n]+", "s"),
        rule(r"[$%]", "s"),
        rule(r"\n", "text", pop=True),
    ],
    "interpolation": [
        rule(r"\}", "o", pop=True),
        rule(r"\{", "text", push="braces"),
        *ROOT,
    ],
    "braces": [rule(r"\}", "text", pop=True), rule(r"\{", "text", push="braces"), *ROOT],
}

lex = lexer(STATES)
