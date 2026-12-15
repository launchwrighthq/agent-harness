"""JSON and JSON with comments: keys, strings, numbers, literals and comments."""

from __future__ import annotations

from agent_harness.spec.blocks.highlight import BLOCK_COMMENT, DQ_LINE, WS, lexer, rule

STATES = {
    "root": [
        rule(WS, "text"),
        rule(r"//[^\n]*", "c"),
        rule(BLOCK_COMMENT, "c"),
        rule(r"(" + DQ_LINE + r")(\s*)(:)", ("p", "text", "text")),
        rule(DQ_LINE, "s"),
        rule(r"-?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?(?![\w.])", "n"),
        rule(r"\b(?:true|false|null)\b", "k"),
        rule(r"[A-Za-z_$][\w$]*", "text"),
    ],
}

lex = lexer(STATES)
