"""Python: keywords, prefixed and triple-quoted strings, decorators, numbers and comments."""

from __future__ import annotations

from agent_harness.spec.blocks.highlight import NUMBER, WS, Words, lexer, rule, words

KEYWORDS = words(
    "k",
    "False None True and as assert async await break case class continue def del elif else "
    "except finally for from global if import in is lambda match nonlocal not or pass raise "
    "return try type while with yield",
)
TYPES = words("t", "bool bytes complex dict float frozenset int list object set str tuple type")
SELF = words("v", "self cls")
IDENT = r"[A-Za-z_]\w*"
STRING = (
    r"(?i:rb|br|fr|rf|[rbuf])?"
    r"(?:\"\"\"[\s\S]*?(?:\"\"\"|\Z)|'''[\s\S]*?(?:'''|\Z)"
    r"|\"(?:\\.|[^\"\\\n])*\"?|'(?:\\.|[^'\\\n])*'?)"
)

STATES = {
    "root": [
        rule(WS, "text"),
        rule(r"#[^\n]*", "c"),
        rule(STRING, "s"),
        rule(r"@[\w.]+", "f"),
        rule(r"(def)(\s+)(" + IDENT + ")", ("k", "text", "f")),
        rule(r"(class)(\s+)(" + IDENT + ")", ("k", "text", "t")),
        rule(NUMBER + r"[jJ]?(?!\w)", "n"),
        rule(IDENT + r"(?=\s*\()", Words({**KEYWORDS, **TYPES}, "f")),
        rule(r"[A-Z](?:\w*[a-z]\w*)?(?!\w)", Words(KEYWORDS, "t")),
        rule(IDENT, Words({**KEYWORDS, **TYPES, **SELF})),
        rule(r"->|:=|[-+*/%=<>!&|^~]+", "o"),
    ],
}

lex = lexer(STATES)
