import re

import pytest

from agent_harness.spec.blocks import telegram
from agent_harness.spec.extensions import Assets, Block, ExtensionError, Info
from agent_harness.spec.html import esc

FENCE_LINE = 10

EXAMPLE = """bot: Status Bot
time: 12:04
locales: en, ru

> /alerts level critical
< This chat now gets **critical** events only. Quiet hours stay off.
  @ru Этот чат теперь получает только события **critical**. Тихие часы выключены.
  [Level: warning] [Level: info]
  @ru [Уровень: warning] [Уровень: info]
  [Open the board](https://status.example.com/board)
  @ru [Открыть доску](https://status.example.com/board)
> press: Level: info
! Level set to info.
  @ru Уровень: info.
~ This chat now gets **info** events and above.
  @ru Этот чат теперь получает события **info** и выше."""


def fake_inline(text: str) -> str:
    """Marks each call so a test sees that message text went through the inline renderer."""
    return f"<i-m>{esc(text)}</i-m>"


def block_of(body: str, info: Info | None = None) -> Block:
    return Block(
        lines=tuple(body.split("\n")),
        line=FENCE_LINE,
        info=info or Info("telegram"),
        assets=Assets(prefix=""),
        inline=fake_inline,
        warn=lambda message, line: None,
    )


def render(body: str, info: Info | None = None) -> str:
    return telegram.render(block_of(body, info))


def panes(html: str) -> dict[str, str]:
    found = re.findall(r'data-lw-pane="([^"]+)">(.*?)(?=<div class="lw-pane"|</figure>)', html)
    return dict(found)


def test_module_members() -> None:
    assert set(telegram.BLOCKS) == {"telegram"}
    assert telegram.INLINES == {}
    assert telegram.LEXERS == {}
    assert telegram.SCRIPT == ""


def test_the_example_renders_every_line_kind_in_each_locale() -> None:
    html = render(EXAMPLE)
    assert 'data-lw-group="locale"' in html
    assert 'data-lw-tab="en"' in html
    assert 'data-lw-tab="ru"' in html
    by_locale = panes(html)
    assert list(by_locale) == ["en", "ru"]
    en, ru = by_locale["en"], by_locale["ru"]
    assert '<div class="lw-tg-msg lw-tg-out"><span class="lw-tg-cmd">/alerts</span>' in en
    assert "<i-m>level critical</i-m>" in en
    assert "<i-m>This chat now gets **critical** events only." in en
    assert '<span class="lw-tg-key">Level: warning</span>' in en
    assert 'class="lw-tg-key lw-tg-url" title="https://status.example.com/board">Open' in en
    assert '<span class="lw-tg-key lw-tg-pressed">Level: info</span>' in en
    assert "lw-tg-press\"" not in en
    assert '<div class="lw-tg-toast"><i-m>Level set to info.</i-m></div>' in en
    assert '<span class="lw-tg-time">edited 12:04</span>' in en
    assert "Тихие часы выключены." in ru
    assert '<span class="lw-tg-key">Уровень: warning</span>' in ru
    assert '<span class="lw-tg-key lw-tg-pressed">Уровень: info</span>' in ru
    assert "<i-m>level critical</i-m>" in ru
    assert "Открыть доску" in ru


def test_nothing_in_the_chat_reacts_to_a_click() -> None:
    html = render(EXAMPLE)
    chat = re.sub(r'<div class="lw-tabs".*?</div>', "", html)
    assert "<button" not in chat
    assert "<a " not in chat
    assert "href=" not in html
    assert "onclick" not in html


def test_a_chat_without_locales_has_no_switch_and_no_panes() -> None:
    html = render("> hello\n< hi there\n  second line")
    assert "data-lw-group" not in html
    assert "lw-tabs" not in html
    assert "lw-pane" not in html
    assert '<div class="lw-tg-name">Bot</div><div class="lw-tg-sub">bot</div>' in html
    assert "<i-m>hi there</i-m><br><i-m>second line</i-m>" in html
    assert "lw-tg-time" not in html


def test_a_group_chat_shows_the_title_and_the_sender() -> None:
    html = render("bot: Status Bot\nchat: group Ops room\n\n> /mutes\n< No active mutes.")
    assert '<div class="lw-tg-name">Ops room</div>' in html
    assert "group with Status Bot" in html
    assert '<div class="lw-tg-from">Status Bot</div>' in html


def test_the_phone_frame_wraps_the_chat() -> None:
    html = render("frame: phone\n\n< hi")
    assert html.startswith(
        '<div class="lw-tg-frame"><div class="lw-device-phone"><div class="lw-device-screen">'
        '<figure class="lw-tg">'
    )


def test_a_user_line_may_carry_locale_lines() -> None:
    html = render("locales: en, ru\n\n> hello\n  @ru привет\n< hi\n  @ru привет")
    assert "<i-m>привет</i-m>" in panes(html)["ru"]
    assert "<i-m>hello</i-m>" not in panes(html)["ru"]


def test_the_css_holds_the_chat_palette_light_and_dark() -> None:
    css = telegram.CSS
    assert css.count("--tg-wall:") == 3
    assert "@media (prefers-color-scheme:dark)" in css
    assert ':root[data-theme="dark"]' in css
    assert "width:390px;max-width:100%" in css


def test_the_info_string_takes_nothing_after_the_name() -> None:
    with pytest.raises(ExtensionError) as caught:
        render("< hi", Info("telegram", label="Chat"))
    assert caught.value.line == FENCE_LINE
    assert caught.value.message == (
        "the telegram block takes nothing after its name; remove '[Chat]'"
    )


LOCALE_HEAD = "locales: en, ru\n\n"

REFUSALS = [
    ("color: blue\n< hi", 1, "the telegram header has no field 'color'"),
    ("bot: A\nbot: B\n< hi", 2, "the header field 'bot' is set twice"),
    ("bot:\n< hi", 1, "bot: needs a name"),
    ("chat: channel\n< hi", 1, "chat: is 'private' or 'group <title>', not 'channel'"),
    ("chat: group\n< hi", 1, "chat: is 'private' or 'group <title>'"),
    ("time: noon\n< hi", 1, "time: is one time such as 12:04, not 'noon'"),
    ("frame: tablet\n< hi", 1, "frame: is 'phone', not 'tablet'"),
    ("locales: en, en\n< hi", 1, "locales: lists a code twice"),
    ("hello there\n< hi", 1, "a chat line starts with"),
    ("< hi\nplain line", 2, "a chat line starts with '> ', '< ', '~ ', '! ' or an indent"),
    ("<hi", 1, "a chat line starts with"),
    ("< ", 1, "the bot message has no text after '< '"),
    ("  [A] [B]\n< hi", 1, "the keyboard row has no message line above it"),
    ("  more text", 1, "an indented line has no message line above it"),
    ("> hi\n  [A]", 2, "a keyboard row belongs to a bot message ('< ' or '~ '), not to a user"),
    ("< hi\n! done\n  [A]", 3, "a keyboard row belongs to a bot message"),
    ("< hi\n  [A]\n> press: A\n  [B]", 4, "a keyboard row belongs to a bot message"),
    ("< hi\n  [A]\n> press: B", 3, "no keyboard above holds the button 'B'"),
    ("< hi\n> press:", 2, "'> press:' needs the label of a button"),
    ("< hi\n  [A]\n> press: A\n  more", 4, "a press line takes no indented line under it"),
    ("~ new text", 1, "the edit '~' has no bot message above it"),
    ("> hi\n~ new text", 2, "the edit '~' has no bot message above it"),
    ("< hi\n  [A](javascript:void)", 2, "a URL button must name an http: or https: URL"),
    ("< hi\n  [A](mailto:a@example.com)", 2, "a URL button must name an http: or https: URL"),
    ("< hi\n  [A](//evil.example)", 2, "a URL button must name an http: or https: URL"),
    ("< hi\n  [A]()", 2, "a URL button must name an http: or https: URL, not ''"),
    ("< hi\n  @ru привет", 2, "'@ru' needs a locales: field in the header"),
    (LOCALE_HEAD + "< hi", 3, "the bot message has no 'ru' text; add '  @ru <text>' under it"),
    (LOCALE_HEAD + "< hi\n  @ru привет\n  more", 5, "the bot message has no 'ru' text"),
    (LOCALE_HEAD + "< hi\n  @ru привет\n  [A]", 5, "the keyboard row has no 'ru' text"),
    (LOCALE_HEAD + "< hi\n  @ru привет\n~ new", 5, "the edit has no 'ru' text"),
    (LOCALE_HEAD + "! done", 3, "the notice has no 'ru' text"),
    ("locales: en, ru, de\n> hi\n  @ru привет", 2, "the user message has no 'de' text"),
    (LOCALE_HEAD + "< hi\n  @de hallo", 4, "the locale 'de' is not in locales: en, ru"),
    (LOCALE_HEAD + "< hi\n  @en hi", 4, "'@en' repeats the default locale"),
    (LOCALE_HEAD + "< hi\n  @ru раз\n  @ru два", 5, "the line above has two '@ru' lines"),
    (LOCALE_HEAD + "< hi\n  @ru", 4, "'@ru' needs text"),
    (LOCALE_HEAD + "  @ru привет", 3, "the '@ru' line has no message line above it"),
    (LOCALE_HEAD + "< hi\n  @ru два\n  [A] [B]\n  @ru [Да]", 6, "the 'ru' row has 1 buttons"),
    (LOCALE_HEAD + "< hi\n  @ru два\n  [A]\n  @ru просто", 6, "needs buttons such as [Label]"),
    (
        LOCALE_HEAD + "< hi\n  @ru два\n  [A](https://a.example)\n  @ru [Да]",
        6,
        "the 'ru' row must keep the URL buttons of the row above in place",
    ),
    (
        LOCALE_HEAD + "< hi\n  @ru два\n  [A]\n  @ru [Да]\n> press: A\n  @ru Да",
        8,
        "a press line takes no '@ru' line",
    ),
]


@pytest.mark.parametrize(("body", "body_line", "message"), REFUSALS)
def test_each_malformed_line_refuses_with_its_line(
    body: str, body_line: int, message: str
) -> None:
    with pytest.raises(ExtensionError) as caught:
        render(body)
    assert message in caught.value.message
    assert caught.value.line == FENCE_LINE + body_line


def test_the_missing_locale_message_matches_the_documented_form() -> None:
    with pytest.raises(ExtensionError) as caught:
        render(LOCALE_HEAD + "< hi")
    assert caught.value.message == "the bot message has no 'ru' text; add '  @ru <text>' under it"


def test_a_press_finds_the_newest_keyboard_with_that_label() -> None:
    body = LOCALE_HEAD + "\n".join(
        [
            "< one",
            "  @ru один",
            "  [Go]",
            "  @ru [Старый]",
            "< two",
            "  @ru два",
            "  [Go]",
            "  @ru [Новый]",
            "> press: Go",
        ]
    )
    ru = panes(render(body))["ru"]
    assert '<span class="lw-tg-key lw-tg-pressed">Новый</span>' in ru
    assert '<span class="lw-tg-key">Старый</span>' in ru
