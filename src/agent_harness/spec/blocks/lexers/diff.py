"""Unified diff: file headers, hunk headers, added lines, removed lines and notes."""

from __future__ import annotations

from agent_harness.spec.blocks.highlight import lexer, rule

HEADER = (
    r"^(?:diff |index |--- |\+\+\+ |new file|deleted file|similarity |rename |old mode|"
    r"new mode|Binary files )[^\n]*"
)

STATES = {
    "root": [
        rule(HEADER, "k"),
        rule(r"^(@@[^\n]*?@@)([^\n]*)", ("t", "c")),
        rule(r"^\+[^\n]*", "s"),
        rule(r"^-[^\n]*", "r"),
        rule(r"^![^\n]*", "n"),
        rule(r"^\\[^\n]*", "c"),
        rule(r"[^\n]+|\n", "text"),
    ],
}

lex = lexer(STATES)
