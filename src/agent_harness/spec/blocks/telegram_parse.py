"""The parser of a `telegram` block body: the header fields, then one entry per chat line.

`agent_harness.spec.blocks.telegram` turns the `Chat` into HTML. Each refusal raises
`ExtensionError` with its source line. docs/spec.md lists the line forms.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field

from agent_harness.spec.blocks import locales
from agent_harness.spec.extensions import Block, ExtensionError

HEADER_RE = re.compile(r"^([A-Za-z][\w-]*):\s*(.*)\Z")
MESSAGE_RE = re.compile(r"^([<>~!]) (.*)\Z")
PRESS = "> press:"
TIME_RE = re.compile(r"^\d{1,2}:\d{2}\Z")
BUTTON = r"\[([^\[\]]+)\](?:\(([^()\s]*)\))?"
BUTTON_RE = re.compile(BUTTON)
ROW_RE = re.compile(rf"^{BUTTON}(?:\s+{BUTTON})*\Z")
LOCALE_LINE_RE = re.compile(r"^@([a-z]{2,3}(?:-[A-Za-z0-9]{2,8})?)(?:\s+(.*))?\Z")
URL_BUTTON_RE = re.compile(r"^https?://[^/]", re.IGNORECASE)
# The characters a browser drops from a URL before it reads the scheme.
URL_NOISE_RE = re.compile(r"[\x00-\x20\x7f]")

MARKS = {">": "user", "<": "bot", "~": "edit", "!": "notice"}
NOUNS = {"user": "user message", "bot": "bot message", "edit": "edit", "notice": "notice"}


@dataclass(frozen=True)
class Button:
    label: str
    url: str | None


@dataclass
class TextLine:
    """One line of a message, by locale. The default locale holds the source text."""

    line: int
    values: dict[str, str]


@dataclass
class KeyRow:
    """One inline keyboard row, by locale. Each locale has the same button count."""

    line: int
    values: dict[str, tuple[Button, ...]]


@dataclass
class Entry:
    """One chat line: kind `user`, `bot`, `edit`, `notice` or `press`."""

    kind: str
    line: int
    texts: list[TextLine] = field(default_factory=list)
    rows: list[KeyRow] = field(default_factory=list)
    last: TextLine | KeyRow | None = None
    pressed: tuple[KeyRow, int] | None = None


@dataclass
class Chat:
    """The header fields and the entries. `codes` is `("",)` when the block has no locales."""

    bot: str = "Bot"
    group: str | None = None
    time: str | None = None
    codes: tuple[str, ...] = ("",)
    frame: str | None = None
    entries: list[Entry] = field(default_factory=list)

    @property
    def default(self) -> str:
        return self.codes[0]

    @property
    def localized(self) -> bool:
        return self.codes != ("",)


def _set_bot(chat: Chat, value: str, line: int) -> None:
    if not value:
        raise ExtensionError("bot: needs a name such as Status Bot", line)
    chat.bot = value


def _set_chat(chat: Chat, value: str, line: int) -> None:
    title = value[len("group ") :].strip() if value.startswith("group ") else ""
    if value != "private" and not title:
        raise ExtensionError(f"chat: is 'private' or 'group <title>', not '{value}'", line)
    chat.group = title or None


def _set_time(chat: Chat, value: str, line: int) -> None:
    if not TIME_RE.search(value):
        raise ExtensionError(f"time: is one time such as 12:04, not '{value}'", line)
    chat.time = value


def _set_locales(chat: Chat, value: str, line: int) -> None:
    chat.codes = locales.parse_locales(value, line)


def _set_frame(chat: Chat, value: str, line: int) -> None:
    if value != "phone":
        raise ExtensionError(f"frame: is 'phone', not '{value}'", line)
    chat.frame = value


FIELDS: dict[str, Callable[[Chat, str, int], None]] = {
    "bot": _set_bot,
    "chat": _set_chat,
    "time": _set_time,
    "locales": _set_locales,
    "frame": _set_frame,
}


def _other(raw: str) -> str:
    return f"a chat line starts with '> ', '< ', '~ ', '! ' or an indent, not '{raw.strip()}'"


def _check_url(url: str, line: int) -> None:
    if not URL_BUTTON_RE.search(URL_NOISE_RE.sub("", url)):
        raise ExtensionError(f"a URL button must name an http: or https: URL, not '{url}'", line)


def parse_row(text: str, line: int) -> tuple[Button, ...] | None:
    """The buttons of `[A] [B](https://...)`, or None when the text is no keyboard row."""
    if not ROW_RE.search(text):
        return None
    buttons = []
    for match in BUTTON_RE.finditer(text):
        url = match.group(2)
        if url is not None:
            _check_url(url, line)
        buttons.append(Button(match.group(1).strip(), url))
    return tuple(buttons)


class _Parser:
    def __init__(self, block: Block) -> None:
        self.block = block
        self.chat = Chat()
        self.seen: set[str] = set()

    def run(self) -> Chat:
        in_header = True
        for n, raw in enumerate(self.block.lines):
            line = self.block.line + 1 + n
            if not raw.strip():
                continue
            if in_header and raw[0] not in " \t<>~!":
                self.header(raw, line)
                continue
            in_header = False
            self.body(raw, line)
        self.check_locales()
        return self.chat

    def header(self, raw: str, line: int) -> None:
        match = HEADER_RE.search(raw)
        if not match:
            raise ExtensionError(_other(raw), line)
        key, value = match.group(1), match.group(2).strip()
        if key not in FIELDS:
            raise ExtensionError(
                f"the telegram header has no field '{key}'; use bot, chat, time, locales or frame",
                line,
            )
        if key in self.seen:
            raise ExtensionError(f"the header field '{key}' is set twice", line)
        self.seen.add(key)
        FIELDS[key](self.chat, value, line)

    def body(self, raw: str, line: int) -> None:
        if raw[0] in " \t":
            self.indented(raw.strip(), line)
            return
        if raw.startswith(PRESS):
            self.press(raw[len(PRESS) :].strip(), line)
            return
        match = MESSAGE_RE.search(raw)
        if not match:
            raise ExtensionError(_other(raw), line)
        mark, text = match.group(1), match.group(2).strip()
        kind = MARKS[mark]
        if not text:
            raise ExtensionError(f"the {NOUNS[kind]} has no text after '{mark} '", line)
        if kind == "edit" and all(entry.kind != "bot" for entry in self.chat.entries):
            raise ExtensionError("the edit '~' has no bot message above it", line)
        entry = Entry(kind, line)
        self.chat.entries.append(entry)
        self.add_text(entry, text, line)

    def press(self, label: str, line: int) -> None:
        if not label:
            raise ExtensionError("'> press:' needs the label of a button", line)
        for entry in reversed(self.chat.entries):
            for row in reversed(entry.rows):
                for col, button in enumerate(row.values[self.chat.default]):
                    if button.label == label:
                        self.chat.entries.append(Entry("press", line, pressed=(row, col)))
                        return
        raise ExtensionError(f"no keyboard above holds the button '{label}'", line)

    def indented(self, text: str, line: int) -> None:
        entry = self.chat.entries[-1] if self.chat.entries else None
        code = LOCALE_LINE_RE.search(text)
        if code:
            self.locale_line(entry, code.group(1), (code.group(2) or "").strip(), line)
            return
        buttons = parse_row(text, line)
        if entry is None:
            what = "the keyboard row" if buttons is not None else "an indented line"
            raise ExtensionError(f"{what} has no message line above it", line)
        if buttons is None:
            self.add_text(entry, text, line)
            return
        if entry.kind not in ("bot", "edit"):
            raise ExtensionError(
                f"a keyboard row belongs to a bot message ('< ' or '~ '), "
                f"not to a {NOUNS.get(entry.kind, 'press line')}",
                line,
            )
        row = KeyRow(line, {self.chat.default: buttons})
        entry.rows.append(row)
        entry.last = row

    def add_text(self, entry: Entry, text: str, line: int) -> None:
        if entry.kind == "press":
            raise ExtensionError("a press line takes no indented line under it", line)
        text_line = TextLine(line, {self.chat.default: text})
        entry.texts.append(text_line)
        entry.last = text_line

    def locale_line(self, entry: Entry | None, code: str, text: str, line: int) -> None:
        chat = self.chat
        if entry is None:
            raise ExtensionError(f"the '@{code}' line has no message line above it", line)
        if not chat.localized:
            raise ExtensionError(f"'@{code}' needs a locales: field in the header", line)
        if code == chat.default:
            raise ExtensionError(
                f"'@{code}' repeats the default locale; the line above is the '{code}' text", line
            )
        if code not in chat.codes:
            raise ExtensionError(
                f"the locale '{code}' is not in locales: {', '.join(chat.codes)}", line
            )
        target = entry.last
        if target is None:
            raise ExtensionError(
                f"a press line takes no '@{code}' line; its label comes from the keyboard", line
            )
        if code in target.values:
            raise ExtensionError(f"the line above has two '@{code}' lines", line)
        if not text:
            raise ExtensionError(f"'@{code}' needs text", line)
        if isinstance(target, KeyRow):
            target.values[code] = self.locale_row(target, code, text, line)
        else:
            target.values[code] = text

    def locale_row(self, target: KeyRow, code: str, text: str, line: int) -> tuple[Button, ...]:
        buttons = parse_row(text, line)
        if buttons is None:
            raise ExtensionError(
                f"the '@{code}' line under a keyboard row needs buttons such as [Label]", line
            )
        source = target.values[self.chat.default]
        if len(buttons) != len(source):
            raise ExtensionError(
                f"the '{code}' row has {len(buttons)} buttons and the row above has "
                f"{len(source)}",
                line,
            )
        if any((a.url is None) != (b.url is None) for a, b in zip(buttons, source, strict=True)):
            raise ExtensionError(
                f"the '{code}' row must keep the URL buttons of the row above in place", line
            )
        return buttons

    def check_locales(self) -> None:
        """Each bot, edit and notice line and each keyboard row has every locale. A user line
        has all of them or none."""
        chat = self.chat
        for entry in chat.entries:
            units: list[TextLine | KeyRow] = [*entry.texts, *entry.rows]
            for unit in sorted(units, key=lambda u: u.line):
                if entry.kind == "user" and set(unit.values) == {chat.default}:
                    continue
                for code in chat.codes[1:]:
                    if code not in unit.values:
                        raise ExtensionError(_missing(entry, unit, code), unit.line)


def _missing(entry: Entry, unit: TextLine | KeyRow, code: str) -> str:
    row = isinstance(unit, KeyRow)
    noun = "keyboard row" if row else NOUNS[entry.kind]
    hint = "[<label>] ..." if row else "<text>"
    return f"the {noun} has no '{code}' text; add '  @{code} {hint}' under it"


def parse(block: Block) -> Chat:
    """The chat of one block body."""
    return _Parser(block).run()
