"""SQL: keywords in any case, types, strings, quoted names, parameters, numbers and comments."""

from __future__ import annotations

from agent_harness.spec.blocks.highlight import BLOCK_COMMENT, WS, Words, lexer, rule, words

KEYWORDS = words(
    "k",
    "add all alter and any as asc begin between by cascade case check commit conflict "
    "constraint create cross default delete desc distinct do drop else end exists false "
    "foreign from full function grant group having if in index inner insert intersect into is "
    "join key language left like limit not nothing null offset on or order outer primary "
    "references replace return returning returns revoke right rollback schema select set "
    "table then to transaction trigger true truncate union unique update using values view "
    "when where with",
)
TYPES = words(
    "t",
    "bigint bigserial bit blob boolean bool bytea char date decimal double float int integer "
    "interval json jsonb numeric real serial smallint text time timestamp timestamptz uuid "
    "varchar",
)
TABLE = {**KEYWORDS, **TYPES}

STATES = {
    "root": [
        rule(WS, "text"),
        rule(r"--[^\n]*", "c"),
        rule(BLOCK_COMMENT, "c"),
        rule(r"\$(\w*)\$[\s\S]*?(?:\$\1\$|\Z)", "s"),
        rule(r"[EeBbXx]?'(?:''|[^'])*'?", "s"),
        rule(r"\"(?:\"\"|[^\"])*\"?|`[^`]*`?", "p"),
        rule(r"::", "o"),
        rule(r"\$\d+|[:@][A-Za-z_]\w*|\?", "v"),
        rule(r"(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?(?![\w.])", "n"),
        rule(r"[A-Za-z_][\w$]*(?=\s*\()", Words(TABLE, "f", fold=True)),
        rule(r"[A-Za-z_][\w$]*", Words(TABLE, fold=True)),
        rule(r"[-+*/%=<>!|&^~]+", "o"),
    ],
}

lex = lexer(STATES)
