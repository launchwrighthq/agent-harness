"""A tab or locale click selects that name in each block of the page. A chat button does nothing."""

from __future__ import annotations

from collections.abc import Callable

from playwright.sync_api import Locator, Page, expect

FRAMES = ("phone", "tablet", "desktop", "miniapp")


def pane(box: Locator, name: str) -> Locator:
    return box.locator(f':scope > [data-lw-pane="{name}"]')


def test_a_tab_click_selects_that_label_in_every_code_group(
    open_site: Callable[..., Page],
) -> None:
    page = open_site()
    groups = page.locator(".code-group")
    expect(groups).to_have_count(2)

    groups.first.get_by_role("tab", name="Python").click()

    for n in range(2):
        group = groups.nth(n)
        expect(group.get_by_role("tab", name="Python")).to_have_attribute("aria-selected", "true")
        expect(group.get_by_role("tab", name="TypeScript")).to_have_attribute(
            "aria-selected", "false"
        )
        expect(pane(group, "Python")).to_be_visible()
        expect(pane(group, "TypeScript")).to_be_hidden()


def test_a_locale_click_switches_the_device_and_the_chat_blocks(
    open_site: Callable[..., Page],
) -> None:
    page = open_site()
    device = page.locator('.dv-block[data-lw-group="locale"]')
    chat = page.locator('figure.lw-tg[data-lw-group="locale"]')
    expect(pane(chat, "en")).to_be_visible()
    expect(pane(chat, "ru")).to_be_hidden()

    device.get_by_role("tab", name="RU").click()

    for box in (device, chat):
        expect(box.get_by_role("tab", name="RU")).to_have_attribute("aria-selected", "true")
        expect(pane(box, "ru")).to_be_visible()
        expect(pane(box, "en")).to_be_hidden()
    expect(pane(chat, "ru")).to_contain_text("Этот чат теперь получает")
    frames = pane(device, "ru").locator("iframe")
    expect(frames).to_have_count(len(FRAMES))
    for n, name in enumerate(FRAMES):
        frames.nth(n).scroll_into_view_if_needed()
        expect(frames.nth(n)).to_have_attribute("title", f"{name}: " + _file(name, "ru"))
        expect(frames.nth(n).content_frame.locator("header")).to_have_text("Доска статуса")


def _file(frame: str, code: str) -> str:
    fragment = "#probes" if frame == "desktop" else ""
    return f"assets/blocks/board.{code}.html{fragment}"


# The rail of the page marks the section in view, so the watch covers the chat blocks only.
WATCH = """() => {
  window.lwMutations = [];
  var watch = new MutationObserver(rows => rows.forEach(r => window.lwMutations.push(r.type)));
  document.querySelectorAll('.lw-tg').forEach(chat => watch.observe(chat,
    {subtree: true, childList: true, attributes: true, characterData: true}));
}"""


def test_a_chat_button_click_changes_nothing(open_site: Callable[..., Page]) -> None:
    page = open_site()
    url = page.url
    keys = page.locator(".lw-tg-key").filter(visible=True)
    expect(keys).to_have_count(4)
    expect(page.locator(".lw-tg")).to_have_count(2)
    page.evaluate(WATCH)

    for n in range(4):
        keys.nth(n).click()

    page.evaluate("() => new Promise(done => requestAnimationFrame(() => setTimeout(done, 50)))")
    assert page.evaluate("window.lwMutations") == []
    assert page.url == url
    assert len(page.context.pages) == 1
