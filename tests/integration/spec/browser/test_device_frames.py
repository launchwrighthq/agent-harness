"""Each device `iframe` is sandboxed, takes no input and lays its page out at the frame viewport."""

from __future__ import annotations

from collections.abc import Callable

from playwright.sync_api import Page, expect

VIEWPORTS = {
    "phone": (390, 844),
    "tablet": (820, 1180),
    "desktop": (1440, 900),
    "miniapp": (390, 788),
}
SIZE = "f => [parseFloat(f.style.width), parseFloat(f.style.height)]"


def test_each_device_iframe_is_sandboxed_and_takes_no_input(
    open_site: Callable[..., Page],
) -> None:
    page = open_site()
    frames = page.locator(".dv-frame iframe")
    expect(frames).to_have_count(2 * len(VIEWPORTS))

    for n in range(frames.count()):
        frame = frames.nth(n)
        name = frame.evaluate("f => f.closest('.dv-frame').className.split('dv-frame-')[1]")
        width, height = VIEWPORTS[name]
        expect(frame).to_have_attribute("sandbox", "allow-scripts")
        expect(frame).to_have_attribute("tabindex", "-1")
        expect(frame).to_have_attribute("loading", "lazy")
        expect(frame).to_have_css("pointer-events", "none")
        assert frame.evaluate(SIZE) == [width, height]


def test_the_frame_page_has_the_viewport_width_and_the_fragment(
    open_site: Callable[..., Page],
) -> None:
    page = open_site()
    frames = page.locator('[data-lw-pane="en"] .dv-frame iframe')

    for n, (name, (width, _)) in enumerate(VIEWPORTS.items()):
        frames.nth(n).scroll_into_view_if_needed()
        assert frames.nth(n).evaluate("f => f.offsetWidth") == width
        inner = frames.nth(n).content_frame
        expect(inner.locator("header")).to_have_text("Status board")
        assert inner.locator("html").evaluate("() => innerWidth") == width
        hash_ = "#probes" if name == "desktop" else ""
        assert inner.locator("html").evaluate("() => location.hash") == hash_


def test_a_click_on_a_frame_reaches_the_page_and_not_the_frame(
    open_site: Callable[..., Page],
) -> None:
    page = open_site()
    frame = page.locator('[data-lw-pane="en"] .dv-frame-phone iframe')
    frame.scroll_into_view_if_needed()
    box = frame.bounding_box()
    assert box is not None

    hit = page.evaluate(
        "([x, y]) => document.elementFromPoint(x, y).tagName",
        [box["x"] + box["width"] / 2, box["y"] + box["height"] / 2],
    )

    assert hit != "IFRAME"


def test_a_click_on_a_frame_zooms_it_and_a_second_click_shows_the_real_size(
    open_site: Callable[..., Page],
) -> None:
    page = open_site(viewport={"width": 1280, "height": 800})
    page.locator('[data-lw-pane="en"] .dv-frame-desktop .dv-browser').click()
    box = page.locator(".dv-zoom")
    expect(box).to_have_class("gallery dv-zoom is-open")
    frame = box.locator(".stage iframe")
    expect(frame).to_have_css("pointer-events", "none")
    fitted = frame.evaluate("f => f.getBoundingClientRect().width")
    assert 600 < fitted < 1280

    box.locator(".stage > .dv-browser").click()
    assert frame.evaluate("f => f.getBoundingClientRect().width") == 1440

    page.keyboard.press("Escape")
    expect(box).not_to_have_class("gallery dv-zoom is-open")
    expect(box.locator(".stage > *")).to_have_count(0)
