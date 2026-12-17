"""The page without JavaScript, in print, on the network, at two widths and in two themes."""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest
from playwright.sync_api import BrowserContext, Page, expect

LAUNCHER = Path(__file__).resolve().parents[4] / "bin" / "ah"
PANES = {"Python": 2, "TypeScript": 2, "EN": 2, "RU": 2}
KEYWORD = {"light": "rgb(138, 59, 158)", "dark": "rgb(209, 154, 230)"}


def assert_every_pane_shows_with_its_label(page: Page) -> None:
    panes = page.locator("[data-lw-pane]")
    expect(panes).to_have_count(sum(PANES.values()))
    for n in range(panes.count()):
        expect(panes.nth(n)).to_be_visible()
        expect(panes.nth(n).locator(":scope > .lw-pane-label")).to_be_visible()
    for label, count in PANES.items():
        expect(page.locator(".lw-pane-label", has_text=label)).to_have_count(count)
    for n in range(page.locator(".lw-tabs").count()):
        expect(page.locator(".lw-tabs").nth(n)).to_be_hidden()


def show_each_frame(page: Page) -> None:
    """Scroll each visible device `iframe` into view, so that its lazy load starts."""
    frames = page.locator(".dv-fit iframe").filter(visible=True)
    for n in range(frames.count()):
        frames.nth(n).scroll_into_view_if_needed()


def test_without_javascript_every_pane_shows_with_its_label(
    open_site: Callable[..., Page],
) -> None:
    page = open_site(java_script_enabled=False)

    assert_every_pane_shows_with_its_label(page)
    expect(page.locator(".code-copy")).to_have_count(0)
    for n in range(page.locator(".dv-fit").count()):
        view = page.locator(".dv-fit").nth(n)
        expect(view).to_have_css("overflow", "auto")
        assert view.locator("iframe").evaluate("f => f.offsetWidth") == int(
            view.get_attribute("data-w") or 0
        )


def test_print_shows_every_pane_and_hides_the_controls(
    open_site: Callable[..., Page], tmp_path: Path
) -> None:
    page = open_site()
    expect(page.locator(".code-copy").first).to_be_visible()

    page.emulate_media(media="print")

    assert_every_pane_shows_with_its_label(page)
    for n in range(page.locator(".code-copy").count()):
        expect(page.locator(".code-copy").nth(n)).to_be_hidden()
    assert len(page.screenshot(path=tmp_path / "print.png", full_page=True)) > 0


def test_the_page_requests_only_its_own_files(
    open_site: Callable[..., Page], requests: list[str], site_root: str
) -> None:
    page = open_site()
    show_each_frame(page)
    page.locator('.dv-block [role="tab"]', has_text="RU").click()
    show_each_frame(page)
    page.wait_for_load_state("networkidle")

    outside = [url for url in requests if not url.startswith((site_root, "data:"))]
    assert outside == []
    assert page.url in requests
    for code in ("en", "ru"):
        assert any(url.endswith(f"/assets/blocks/board.{code}.html") for url in requests)


@pytest.mark.parametrize("width", [1280, 390])
@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_the_page_fits_the_width_in_each_theme(
    open_site: Callable[..., Page], tmp_path: Path, width: int, scheme: str
) -> None:
    page = open_site(viewport={"width": width, "height": 900}, color_scheme=scheme)

    assert page.evaluate("document.documentElement.scrollWidth") <= width
    expect(page.locator(".tk-k").first).to_have_css("color", KEYWORD[scheme])
    row = page.locator('[data-lw-pane="en"] > .dv-row .dv-frame')
    for n in range(row.count()):
        box = row.nth(n).bounding_box()
        assert box is not None
        assert box["x"] + box["width"] <= width
    shot = page.screenshot(path=tmp_path / f"{scheme}-{width}.png", full_page=True)
    assert len(shot) > 0


LONG_STATUS = (
    "superseded-by docs/specs/b.md - its rows were built as section 2.13 there"
    " (D15 to D17, R28 to R34), landed on main"
)
WIDE_HEADER = f"""# Wide header

Date: 2026-01-01
Status: {LONG_STATUS}

Lead.

1. **First.** One sentence.

![Board](assets/wide.svg)

## 1. Scope
"""


@pytest.mark.parametrize("width", [1280, 390])
def test_a_long_status_and_a_header_board_fit_the_width(
    make_context: Callable[..., BrowserContext], tmp_path: Path, width: int
) -> None:
    (tmp_path / "docs/specs/assets").mkdir(parents=True)
    (tmp_path / "docs/specs/a.md").write_text(WIDE_HEADER, "utf-8")
    (tmp_path / "docs/specs/assets/wide.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="1900" height="400"/>', "utf-8"
    )
    (tmp_path / ".agents").mkdir()
    (tmp_path / ".agents/harness.toml").write_text('[specs]\ndirs = ["docs/specs"]\n', "utf-8")
    done = subprocess.run(
        [sys.executable, str(LAUNCHER), "spec", "render", "docs/specs/a.md"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    page = make_context(viewport={"width": width, "height": 900}).new_page()
    page.goto((tmp_path / "docs/specs/dist/a.html").as_uri(), wait_until="load")

    assert page.evaluate("document.documentElement.scrollWidth") <= width
    expect(page.locator("article img")).to_have_count(1)
