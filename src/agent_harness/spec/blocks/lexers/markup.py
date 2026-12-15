"""HTML, XML and SVG: tags, attributes, entities, comments, and the script and style inside."""

from __future__ import annotations

import re

from agent_harness.spec.blocks.highlight import Sub, Token, lexer, rule, tokenize
from agent_harness.spec.blocks.lexers import css, script


def _attributes(text: str) -> list[Token]:
    return tokenize(text, STATES, "tag")


def _inside(tag: str) -> str:
    return r"(<)(" + tag + r")(\b[^>]*)(>)([\s\S]*?)(?=</" + tag + r"\s*>|\Z)"


STATES = {
    "root": [
        rule(r"<!--[\s\S]*?(?:-->|\Z)", "c"),
        rule(r"<!\[CDATA\[[\s\S]*?(?:\]\]>|\Z)", "s"),
        rule(r"<![A-Za-z][^>]*>?", "k"),
        rule(r"<\?[\s\S]*?(?:\?>|\Z)", "k"),
        rule(
            _inside("script"),
            ("o", "k", Sub(_attributes), "o", Sub(script.lex)),
            flags=re.IGNORECASE,
        ),
        rule(
            _inside("style"),
            ("o", "k", Sub(_attributes), "o", Sub(css.lex)),
            flags=re.IGNORECASE,
        ),
        rule(r"(</?)([A-Za-z][\w:.-]*)", ("o", "k"), push="tag"),
        rule(r"&(?:#\d+|#x[\da-fA-F]+|[A-Za-z]\w*);", "n"),
        rule(r"[^<&]+", "text"),
    ],
    "tag": [
        rule(r"\s+", "text"),
        rule(r"/?>", "o", pop=True),
        rule(r"[A-Za-z_:@][\w:.@-]*", "p"),
        rule(r"=", "o"),
        rule(r"\"[^\"]*\"?|'[^']*'?", "s"),
        rule(r"[^\s>\"'=]+", "s"),
    ],
}

lex = lexer(STATES)
