"""TypeScript and JavaScript: keywords, strings, template literals, regex literals and comments."""

from __future__ import annotations

from agent_harness.spec.blocks.highlight import (
    BLOCK_COMMENT,
    DQ_LINE,
    NUMBER,
    SQ_LINE,
    WS,
    Rule,
    Words,
    lexer,
    rule,
    words,
)

KEYWORDS = words(
    "k",
    "abstract as async await break case catch class const continue debugger declare default "
    "delete do else enum export extends false finally for from function if implements import "
    "in infer instanceof interface is keyof let namespace new null of override private "
    "protected public readonly return satisfies static super switch this throw true try type "
    "typeof undefined var void while with yield",
)
TYPES = words("t", "any bigint boolean never number object string symbol unknown")
IDENT = r"[A-Za-z_$][\w$]*"
# A slash starts a regex literal only where a value can start: after these marks or words.
REGEX = r"/(?![/*])(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\n\[])+/[a-z]*"
VALUE_MARKS = Words(words("o", "= : ! & | ? =>"))

ROOT: list[Rule] = [
    rule(r"(^)([ \t]*)(" + REGEX + ")", ("text", "text", "r")),
    rule(WS, "text"),
    rule(r"//[^\n]*", "c"),
    rule(BLOCK_COMMENT, "c"),
    rule("`", "s", push="template"),
    rule(DQ_LINE, "s"),
    rule(SQ_LINE, "s"),
    rule(r"(=>|[(,=:\[!&|?{};])(\s*)(" + REGEX + ")", (VALUE_MARKS, "text", "r")),
    rule(
        r"\b(return|typeof|case|yield|void|delete|in|of)\b(\s*)(" + REGEX + ")",
        ("k", "text", "r"),
    ),
    rule(NUMBER + r"n?(?![\w$])", "n"),
    rule(r"@" + IDENT, "f"),
    rule(
        r"(" + IDENT + r")(\s*)(\??:)(?!:)(?:(\s*)(" + REGEX + "))?",
        (Words(KEYWORDS, "p"), "text", "o", "text", "r"),
    ),
    rule(IDENT + r"(?=\s*\()", Words(KEYWORDS, "f")),
    rule(r"[A-Z](?:[\w$]*[a-z][\w$]*)?(?![\w$])", Words(KEYWORDS, "t")),
    rule(IDENT, Words({**KEYWORDS, **TYPES})),
    rule(r"=>|[-+*/%=<>!&|^~?]+", "o"),
]

STATES = {
    "root": ROOT,
    "template": [
        rule(r"\\[\s\S]", "s"),
        rule(r"\$\{", "o", push="interpolation"),
        rule("`", "s", pop=True),
        rule(r"[^`\\$]+", "s"),
        rule(r"\$", "s"),
    ],
    "interpolation": [
        rule(r"\}", "o", pop=True),
        rule(r"\{", "text", push="braces"),
        *ROOT,
    ],
    "braces": [rule(r"\}", "text", pop=True), rule(r"\{", "text", push="braces"), *ROOT],
}

lex = lexer(STATES)
