"""YAML: keys, block scalars, quoted strings, numbers, literals, anchors, tags and comments."""

from __future__ import annotations

from agent_harness.spec.blocks.highlight import lexer, rule

KEY = r"(?:[^\s#'\"\-?\[\]{},][^:\n#]*?|\"(?:\\.|[^\"\\\n])*\"|'[^'\n]*')"
LEAD = r"^([ \t]*)((?:-[ \t]+)*)"
# The lines of a block scalar: blank, or indented deeper than its key.
SCALAR_LINES = r"((?:\n(?:\1[ \t]+[^\n]*|[ \t]*(?=\n)))*)"
VALUE_START = r"(?<![^\s:\[{,])"
VALUE_END = r"(?=[ \t]*(?:$|[,\]}#]))"
LITERAL = r"(?:true|false|yes|no|on|off|null|True|False|Null|~)"
NUMBER = r"[-+]?(?:0x[\da-fA-F]+|\.inf|\.nan|(?:\d[\d_]*(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)"

STATES = {
    "root": [
        rule(r"^(?:---|\.\.\.)(?=\s|$)", "o"),
        rule(
            LEAD + "(" + KEY + r")([ \t]*:[ \t]+)([|>][-+0-9]*)([^\n]*)" + SCALAR_LINES,
            ("text", "o", "p", "text", "o", "c", "s"),
        ),
        rule(LEAD + "(" + KEY + r")([ \t]*)(:)(?=[ \t]|$)", ("text", "o", "p", "text", "o")),
        rule(r"^([ \t]*)(-)(?=[ \t]|$)", ("text", "o")),
        rule(r"\n|[ \t\r\f\v]+", "text"),
        rule(r"(?<!\S)#[^\n]*", "c"),
        rule(VALUE_START + r"\"(?:\\.|[^\"\\])*\"?", "s"),
        rule(VALUE_START + r"'(?:''|[^'])*'?", "s"),
        rule(VALUE_START + r"[&*][^\s,\[\]{}]+", "v"),
        rule(VALUE_START + r"![^\s,\[\]{}]*", "t"),
        rule(VALUE_START + LITERAL + VALUE_END, "k"),
        rule(VALUE_START + NUMBER + VALUE_END, "n"),
        rule(r"[^\s,\[\]{}]+", "text"),
    ],
}

lex = lexer(STATES)
