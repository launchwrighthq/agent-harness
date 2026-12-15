"""A helper of the sample project extension. It defines no part, so the loader skips it."""

from __future__ import annotations

from agent_harness.spec.html import esc

LOADS: list[str] = []
LOADS.append("loaded")


def card(title: str, body: str) -> str:
    return f'<div class="fx-card"><b>{esc(title)}</b>{body}</div>'
