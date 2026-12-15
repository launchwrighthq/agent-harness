"""TOML: tables, keys, the four string forms, dates, numbers, booleans and comments."""

from __future__ import annotations

from agent_harness.spec.blocks.highlight import WS, lexer, rule

PART = r"(?:[A-Za-z0-9_-]+|\"(?:\\.|[^\"\\\n])*\"|'[^'\n]*')"
KEY = PART + r"(?:[ \t]*\.[ \t]*" + PART + r")*"
DATE = (
    r"\d{4}-\d{2}-\d{2}(?:[Tt ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:[Zz]|[+-]\d{2}:\d{2})?)?"
    r"|\d{2}:\d{2}:\d{2}(?:\.\d+)?"
)
NUMBER = (
    r"[+-]?(?:0x[\da-fA-F_]+|0o[0-7_]+|0b[01_]+|inf|nan"
    r"|\d[\d_]*(?:\.[\d_]+)?(?:[eE][+-]?\d[\d_]*)?)(?![\w.:-])"
)

STATES = {
    "root": [
        rule(r"^([ \t]*)(\[\[?)([^\]\n]*)(\]\]?)", ("text", "text", "t", "text")),
        rule(r"(^[ \t]*|(?<=[{,])[ \t]*)(" + KEY + r")([ \t]*)(=)", ("text", "p", "text", "o")),
        rule(WS, "text"),
        rule(r"#[^\n]*", "c"),
        rule(r'"""[\s\S]*?(?:"""|\Z)', "s"),
        rule(r"'''[\s\S]*?(?:'''|\Z)", "s"),
        rule(r'"(?:\\.|[^"\\\n])*"?', "s"),
        rule(r"'[^'\n]*'?", "s"),
        rule(DATE, "n"),
        rule(NUMBER, "n"),
        rule(r"\b(?:true|false)\b", "k"),
        rule(r"[A-Za-z_][\w-]*", "text"),
    ],
}

lex = lexer(STATES)
