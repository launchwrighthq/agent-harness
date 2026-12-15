"""The `locales:` field of a layout block: `locales: en, ru` lists the languages of the layout.

The first code is the default. A block shows one pane per locale through `agent_harness.spec.
blocks.tabs` in the group `locale`, so a switch selects that locale in every block of the page.
A project block kind imports this module for the same field.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from agent_harness.spec.blocks import tabs
from agent_harness.spec.extensions import ExtensionError

CODE_RE = re.compile(r"^[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})?\Z")
GROUP = "locale"


def parse_locales(value: str, line: int) -> tuple[str, ...]:
    """The codes of a `locales:` value, in order. An empty, malformed or repeated code refuses."""
    codes = tuple(part.strip() for part in value.split(","))
    for code in codes:
        if not CODE_RE.search(code):
            raise ExtensionError(f"'{code}' is no locale code such as en or pt-BR", line)
    if len(set(codes)) != len(codes):
        raise ExtensionError(f"locales: lists a code twice in '{value}'", line)
    return codes


def switch(codes: Sequence[str]) -> str:
    """The locale switch for a block header, upper-case labels."""
    return tabs.tabs_html(codes, [code.upper() for code in codes])


def panes(by_locale: Sequence[tuple[str, str]], tag: str = "div") -> str:
    """One pane per `(code, html)` pair, labelled with the upper-case code."""
    return "".join(tabs.pane(code, html, code.upper(), tag) for code, html in by_locale)


def container_attrs() -> str:
    """The attributes that put a block in the page-wide locale group."""
    return f'{tabs.GROUP_ATTR}="{GROUP}"'
