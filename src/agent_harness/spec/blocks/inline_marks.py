"""The built-in inline marks: `:kbd[Ctrl+C]` is a key cap, `:badge[beta]{tone="warn"}` a chip."""

from __future__ import annotations

from agent_harness.spec.extensions import ExtensionError, InlineRender, Mark

TONES = ("info", "ok", "warn", "danger")


def _refuse_attrs(mark: Mark, allowed: tuple[str, ...]) -> None:
    for key in mark.attrs:
        if key not in allowed:
            known = f"only {', '.join(allowed)}" if allowed else "no attribute"
            raise ExtensionError(
                f"the inline mark '{mark.name}' takes {known}, not '{key}'", mark.line
            )


def render_kbd(mark: Mark) -> str:
    _refuse_attrs(mark, ())
    return f'<kbd class="lw-kbd">{mark.content}</kbd>'


def render_badge(mark: Mark) -> str:
    _refuse_attrs(mark, ("tone",))
    tone = mark.attrs.get("tone", "info")
    if tone not in TONES:
        raise ExtensionError(f"the badge tone '{tone}' is none of {', '.join(TONES)}", mark.line)
    return f'<span class="lw-badge lw-badge-{tone}">{mark.content}</span>'


INLINES: dict[str, InlineRender] = {"kbd": render_kbd, "badge": render_badge}

_LIGHT = """
  --lw-badge-info:#1F5F99;--lw-badge-info-soft:#E4EDF7;
  --lw-badge-ok:#2C6E2A;--lw-badge-ok-soft:#E5F1E3;
  --lw-badge-warn:#9A5B08;--lw-badge-warn-soft:#F7EEDF;
  --lw-badge-danger:#8C2B2B;--lw-badge-danger-soft:#F8E9E7;"""

_DARK = """
  --lw-badge-info:#7FB4E8;--lw-badge-info-soft:#17263A;
  --lw-badge-ok:#9CCB86;--lw-badge-ok-soft:#1B2A17;
  --lw-badge-warn:#DCA648;--lw-badge-warn-soft:#2E2617;
  --lw-badge-danger:#E08A8A;--lw-badge-danger-soft:#311E1E;"""

_TONE_RULES = "\n".join(
    f".lw-badge-{tone}{{color:var(--lw-badge-{tone});background:var(--lw-badge-{tone}-soft);"
    f"border-color:color-mix(in srgb,var(--lw-badge-{tone}) 30%,transparent)}}"
    for tone in TONES
)

_MARKS = """
.lw-kbd{display:inline-block;font-family:var(--mono);font-size:.78em;line-height:1.3;
  color:var(--ink);background:var(--surface);border:1px solid var(--rule);
  border-bottom-width:2px;border-radius:4px;padding:.05em .4em;vertical-align:.08em;
  white-space:nowrap}
.lw-badge{display:inline-block;font-family:var(--mono);font-size:.7em;font-weight:600;
  letter-spacing:.04em;line-height:1.4;border:1px solid transparent;border-radius:999px;
  padding:.05em .55em;vertical-align:.12em;white-space:nowrap}
@media print{.lw-kbd,.lw-badge{-webkit-print-color-adjust:exact;print-color-adjust:exact}}
"""

CSS = (
    ":root{" + _LIGHT + "}\n"
    '@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){' + _DARK + "}}\n"
    ':root[data-theme="dark"]{' + _DARK + "}\n" + _MARKS + _TONE_RULES + "\n"
)
