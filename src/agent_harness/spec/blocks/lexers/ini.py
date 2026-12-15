"""Env and INI files: sections, keys, quoted and plain values, references and comments."""

from __future__ import annotations

from agent_harness.spec.blocks.highlight import lexer, rule

KEY_LINE = r"^([ \t]*)(?:(export)([ \t]+))?([^\s=:#;\[][^=:\n]*?)([ \t]*)([=:])"
VALUE_END = r"(?=[ \t]*(?:$|[#;]))"

STATES = {
    "root": [
        rule(r"^([ \t]*)([#;][^\n]*)", ("text", "c")),
        rule(r"^([ \t]*)(\[[^\]\n]*\]?)", ("text", "t")),
        rule(KEY_LINE, ("text", "k", "text", "p", "text", "o")),
        rule(r"\n|[ \t]+", "text"),
        rule(r"(?<=\s)[#;][^\n]*", "c"),
        rule(r"\"(?:\\.|[^\"\\])*\"?", "s"),
        rule(r"'[^']*'?", "s"),
        rule(r"\$\{[^}\n]*\}?|\$[A-Za-z_]\w*", "v"),
        rule(r"(?<=[=:\s])[-+]?\d+(?:\.\d+)?" + VALUE_END, "n"),
        rule(r"(?<=[=:\s])(?i:true|false|yes|no|on|off)" + VALUE_END, "k"),
        rule(r"[^\s\"'$#;]+", "s"),
    ],
}

lex = lexer(STATES)
