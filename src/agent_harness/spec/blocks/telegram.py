"""The `telegram` block: a chat transcript between the acting user and one bot.

`telegram_parse` reads the body. This module writes the HTML: a header with the bot name and the
locale switch, then one chat wall per locale. Buttons are spans, and nothing reacts to a click.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from typing import TypeVar

from agent_harness.spec.blocks import locales
from agent_harness.spec.blocks.telegram_parse import Chat, Entry, KeyRow, parse
from agent_harness.spec.extensions import Block, BlockRender, ExtensionError, InlineRender, Lexer
from agent_harness.spec.html import esc

COMMAND_RE = re.compile(r"^/[A-Za-z0-9_]+(?:@[A-Za-z0-9_]+)?(?=\s|\Z)")
T = TypeVar("T")
Inline = Callable[[str], str]


def _check_info(block: Block) -> None:
    info = block.info
    parts = [f"[{info.label}]"] if info.label is not None else []
    parts += [f'title="{info.title}"'] if info.title is not None else []
    parts += list(info.extra)
    if parts:
        raise ExtensionError(
            f"the telegram block takes nothing after its name; remove '{' '.join(parts)}'",
            block.line,
        )


def _value(values: Mapping[str, T], code: str, default: str) -> T:
    return values[code] if code in values else values[default]


def _head(chat: Chat, switch: str) -> str:
    name = chat.group or chat.bot
    sub = f"group with {chat.bot}" if chat.group else "bot"
    return (
        f'<div class="lw-tg-head"><div class="lw-tg-ava" aria-hidden="true">'
        f"{esc(name[:1].upper())}</div><div><div class=\"lw-tg-name\">{esc(name)}</div>"
        f'<div class="lw-tg-sub">{esc(sub)}</div></div>{switch}</div>'
    )


def _command(text: str, inline: Inline) -> str:
    """A leading `/command` in the link colour, the rest through the inline marks."""
    match = COMMAND_RE.search(text)
    if not match:
        return inline(text)
    rest = text[match.end() :].strip()
    command = f'<span class="lw-tg-cmd">{esc(match.group(0))}</span>'
    return f"{command} {inline(rest)}" if rest else command


def _text(chat: Chat, entry: Entry, code: str, inline: Inline) -> str:
    parts = []
    for n, line in enumerate(entry.texts):
        text = _value(line.values, code, chat.default)
        parts.append(_command(text, inline) if n == 0 and entry.kind == "user" else inline(text))
    return "<br>".join(parts)


def _time(chat: Chat, edited: bool) -> str:
    label = " ".join(part for part in ("edited" if edited else "", chat.time or "") if part)
    return f'<span class="lw-tg-time">{esc(label)}</span>' if label else ""


def _pressed(chat: Chat) -> set[tuple[int, int]]:
    """The buttons that a press line names, by row identity and column."""
    return {(id(e.pressed[0]), e.pressed[1]) for e in chat.entries if e.pressed is not None}


def _keys(chat: Chat, rows: list[KeyRow], code: str) -> str:
    if not rows:
        return ""
    pressed = _pressed(chat)
    out = []
    for row in rows:
        spans = []
        for col, button in enumerate(_value(row.values, code, chat.default)):
            kind = "lw-tg-key" if button.url is None else "lw-tg-key lw-tg-url"
            attrs = "" if button.url is None else f' title="{esc(button.url, True)}"'
            if (id(row), col) in pressed:
                kind += " lw-tg-pressed"
            spans.append(f'<span class="{kind}"{attrs}>{esc(button.label)}</span>')
        out.append(f'<div class="lw-tg-row">{"".join(spans)}</div>')
    return f'<div class="lw-tg-keys">{"".join(out)}</div>'


def _entry(chat: Chat, entry: Entry, code: str, inline: Inline) -> str:
    if entry.pressed is not None:
        return ""
    text = _text(chat, entry, code, inline)
    if entry.kind == "notice":
        return f'<div class="lw-tg-toast">{text}</div>'
    if entry.kind == "user":
        return f'<div class="lw-tg-msg lw-tg-out">{text}{_time(chat, False)}</div>'
    sender = f'<div class="lw-tg-from">{esc(chat.bot)}</div>' if chat.group else ""
    bubble = f'<div class="lw-tg-msg lw-tg-in">{sender}{text}{_time(chat, entry.kind == "edit")}'
    return f"{bubble}</div>{_keys(chat, entry.rows, code)}"


def _wall(chat: Chat, code: str, inline: Inline) -> str:
    body = "".join(_entry(chat, entry, code, inline) for entry in chat.entries)
    return f'<div class="lw-tg-wall">{body}</div>'


def render(block: Block) -> str:
    """The chat of one block. With `locales:`, one pane per locale and a switch in the header."""
    _check_info(block)
    chat = parse(block)
    if chat.localized:
        walls = [(code, _wall(chat, code, block.inline)) for code in chat.codes]
        body = locales.panes(walls)
        attrs = f" {locales.container_attrs()}"
        switch = locales.switch(chat.codes)
    else:
        body, attrs, switch = _wall(chat, chat.default, block.inline), "", ""
    html = f'<figure class="lw-tg"{attrs}>{_head(chat, switch)}{body}</figure>'
    if chat.frame == "phone":
        html = (
            '<div class="lw-tg-frame"><div class="lw-device-phone"><div class="lw-device-screen">'
            f"{html}</div></div></div>"
        )
    return html


_DARK = (
    "--tg-wall:#0e1621;--tg-in:#182533;--tg-out:#2b5278;--tg-ink:#f5f5f5;--tg-sub:#6d7f8f;"
    "--tg-link:#6ab3f3;--tg-key:rgba(255,255,255,.12);--tg-key-on:rgba(255,255,255,.3);"
    "--tg-toast:rgba(0,0,0,.82)"
)

CSS = (
    ":root{--tg-wall:#cdddea;--tg-in:#ffffff;--tg-out:#e1fec6;--tg-ink:#0f0f0f;--tg-sub:#8a9299;"
    "--tg-link:#3390ec;--tg-key:rgba(28,48,66,.36);--tg-key-on:rgba(28,48,66,.62);"
    "--tg-toast:rgba(0,0,0,.72)}\n"
    f'@media (prefers-color-scheme:dark){{:root:not([data-theme="light"]){{{_DARK}}}}}\n'
    f':root[data-theme="dark"]{{{_DARK}}}\n'
    + """
.lw-tg{width:390px;max-width:100%;margin:0 0 1.6rem;border:1px solid var(--rule);
  border-radius:12px;overflow:hidden;box-shadow:var(--shadow);font-family:var(--sans)}
.lw-tg-head{display:flex;align-items:center;gap:.7rem;padding:.6rem .9rem;
  background:var(--surface);border-bottom:1px solid var(--rule-soft)}
.lw-tg-ava{flex:none;width:36px;height:36px;border-radius:50%;background:#5aa6e6;color:#fff;
  display:grid;place-items:center;font-weight:600}
.lw-tg-name{font-weight:600;font-size:.95rem;line-height:1.2;color:var(--ink)}
.lw-tg-sub{font-size:.78rem;line-height:1.3;color:var(--ink-faint)}
.lw-tg-head .lw-tabs{margin-left:auto}
.lw-tg .lw-pane-label{margin:0;padding:.3rem .9rem;background:var(--sunk);
  border-bottom:1px solid var(--rule-soft)}
.lw-tg-wall{background:var(--tg-wall);padding:1rem .8rem;display:flex;flex-direction:column;
  gap:.5rem}
.lw-tg-msg{max-width:82%;padding:.45rem .7rem .3rem;border-radius:12px;color:var(--tg-ink);
  font-size:.92rem;line-height:1.4;box-shadow:0 1px 1px rgba(0,0,0,.12);overflow-wrap:anywhere}
.lw-tg-in{align-self:flex-start;background:var(--tg-in);border-bottom-left-radius:4px}
.lw-tg-out{align-self:flex-end;background:var(--tg-out);border-bottom-right-radius:4px}
.lw-tg-time{float:right;margin:.35rem 0 0 .6rem;font-size:.7rem;color:var(--tg-sub)}
.lw-tg-from{font-size:.8rem;font-weight:600;color:var(--tg-link)}
.lw-tg-cmd,.lw-tg-msg a{color:var(--tg-link)}
.lw-tg-msg code{background:rgba(0,0,0,.06);border:0}
.lw-tg-keys{align-self:flex-start;width:82%;display:grid;gap:.25rem;margin-top:-.25rem}
.lw-tg-row{display:grid;grid-auto-flow:column;grid-auto-columns:1fr;gap:.25rem}
.lw-tg-key{background:var(--tg-key);color:#fff;text-align:center;font-size:.84rem;
  font-weight:500;line-height:1.3;padding:.45rem .3rem;border-radius:8px;cursor:default;
  overflow-wrap:anywhere}
.lw-tg-url::after{content:" \\2197";font-size:.75em}
.lw-tg-pressed{background:var(--tg-key-on);box-shadow:inset 0 0 0 2px rgba(255,255,255,.7)}
.lw-tg-toast{align-self:center;max-width:82%;background:var(--tg-toast);color:#fff;
  font-size:.84rem;line-height:1.4;text-align:center;padding:.5rem .9rem;border-radius:10px;
  box-shadow:0 4px 12px rgba(0,0,0,.2)}
.lw-tg-frame{margin:0 0 1.6rem}
.lw-tg-frame .lw-device-phone{width:410px;max-width:100%;padding:10px;border-radius:44px;
  background:#111;box-shadow:var(--shadow)}
.lw-tg-frame .lw-device-screen{position:relative;display:flex;flex-direction:column;
  min-height:640px;padding-top:34px;border-radius:34px;overflow:hidden;
  background:var(--surface)}
.lw-tg-frame .lw-device-screen::before{content:"";position:absolute;top:9px;left:50%;
  transform:translateX(-50%);width:90px;height:22px;border-radius:12px;background:#111}
.lw-tg-frame .lw-tg{flex:1;display:flex;flex-direction:column;width:100%;margin:0;border:0;
  border-radius:0;box-shadow:none}
.lw-tg-frame .lw-tg-wall{flex:1}
.lw-tg-frame .lw-pane{flex:1;display:flex;flex-direction:column}
"""
)

SCRIPT = ""
BLOCKS: dict[str, BlockRender] = {"telegram": render}
INLINES: dict[str, InlineRender] = {}
LEXERS: dict[str, Lexer] = {}
