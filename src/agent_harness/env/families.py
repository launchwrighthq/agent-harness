"""Numbered key families: a master line `CLOUDFLARE_API_TOKEN_<n>=` names every member
`CLOUDFLARE_API_TOKEN_1`, `CLOUDFLARE_API_TOKEN_2` and so on, numbered from 1.

docs/env.md ("Key families") states the rules.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

PLACEHOLDER = "<n>"
FAMILY_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*<n>[A-Za-z0-9_]*$")
NUMBER = "([1-9][0-9]*)"


def is_family(name: str) -> bool:
    return FAMILY_NAME.match(name) is not None


def number_in(family: str, key: str) -> int | None:
    """The number of `key` as a member of `family`, or None when it is no member."""
    prefix, suffix = family.split(PLACEHOLDER, 1)
    match = re.fullmatch(re.escape(prefix) + NUMBER + re.escape(suffix), key)
    return int(match.group(1)) if match else None


def member_of(key: str, names: Iterable[str]) -> tuple[str, int] | None:
    """The first family of `names` that holds `key`, and the member number."""
    for name in names:
        if is_family(name) and (number := number_in(name, key)) is not None:
            return name, number
    return None
