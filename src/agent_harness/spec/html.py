"""HTML escaping for the spec page, shared by the renderer and the block modules."""

from __future__ import annotations


def esc(text: str, quote: bool = False) -> str:
    """Escape `&`, `<` and `>`, and with `quote` also both quote marks, for an attribute."""
    out = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return out.replace('"', "&quot;").replace("'", "&#x27;") if quote else out
