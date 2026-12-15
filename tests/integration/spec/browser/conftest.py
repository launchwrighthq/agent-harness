"""Fixtures of the browser tests: the rendered blocks page and a Chromium page over `file://`.

Playwright is a test-only dependency. Its import fails when it is missing, so a run without it
stops with an error and never passes by skipping.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from playwright.sync_api import Browser, BrowserContext, Page, sync_playwright

PACKAGE = Path(__file__).resolve().parents[4]
LAUNCHER = PACKAGE / "bin" / "ah"
FIXTURES = PACKAGE / "tests" / "fixtures" / "spec-render"
SOURCE = "docs/specs/blocks.md"
PAGE = "docs/specs/dist/blocks.html"


@dataclass(frozen=True)
class Site:
    """A folder with the rendered blocks page and its assets."""

    root: Path
    page: Path

    @property
    def url(self) -> str:
        return self.page.as_uri()


def render_blocks(root: Path) -> Site:
    """Render `fixtures/spec-render/blocks.md` with its assets into `root` with `ah spec render`."""
    (root / SOURCE).parent.mkdir(parents=True)
    shutil.copyfile(FIXTURES / "blocks.md", root / SOURCE)
    shutil.copytree(FIXTURES / "assets", root / "docs/specs/assets")
    (root / ".agents").mkdir()
    (root / ".agents/harness.toml").write_text('[specs]\ndirs = ["docs/specs"]\n', "utf-8")
    done = subprocess.run(
        [sys.executable, str(LAUNCHER), "spec", "render", SOURCE, "--strict"],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return Site(root, root / PAGE)


@pytest.fixture(scope="session")
def site(tmp_path_factory: pytest.TempPathFactory) -> Site:
    return render_blocks(tmp_path_factory.mktemp("site"))


@pytest.fixture(scope="session")
def site_root(site: Site) -> str:
    """The `file://` URL of the site folder, with a trailing slash."""
    return site.root.as_uri() + "/"


@pytest.fixture(scope="session")
def browser() -> Iterator[Browser]:
    with sync_playwright() as play:
        chromium = play.chromium.launch()
        yield chromium
        chromium.close()


@pytest.fixture
def make_context(browser: Browser) -> Iterator[Callable[..., BrowserContext]]:
    """A factory of browser contexts, closed after the test. Keyword arguments go to Playwright."""
    made: list[BrowserContext] = []

    def make(**options: object) -> BrowserContext:
        context = browser.new_context(**options)  # type: ignore[arg-type]
        made.append(context)
        return context

    yield make
    for context in made:
        context.close()


@pytest.fixture
def requests() -> list[str]:
    """Each URL that the pages of `open_site` request, in order."""
    return []


@pytest.fixture
def open_site(
    site: Site, make_context: Callable[..., BrowserContext], requests: list[str]
) -> Callable[..., Page]:
    """Open the blocks page in a new context. Keyword arguments go to the context."""

    def open_page(**options: object) -> Page:
        page = make_context(**options).new_page()
        page.on("request", lambda request: requests.append(request.url))
        page.goto(site.url, wait_until="load")
        return page

    return open_page
