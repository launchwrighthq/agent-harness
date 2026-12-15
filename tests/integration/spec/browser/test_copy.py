"""The copy button writes the source of a code block, or the commands of a console block."""

from __future__ import annotations

from collections.abc import Callable

from playwright.sync_api import Page, expect

CLIPBOARD = {"permissions": ["clipboard-read", "clipboard-write"]}
TS_SOURCE = """\
// A comment, a keyword, a string and a number.
export async function load(id: string): Promise<Row> {
  const rows = await db.query(`select * from t where id = ${id}`, [42]);
  return rows[0] as Row;
}"""


def clipboard(page: Page) -> str:
    text = page.evaluate("navigator.clipboard.readText()")
    assert isinstance(text, str)
    return text


def test_copies_the_source_of_a_code_block(open_site: Callable[..., Page]) -> None:
    page = open_site(**CLIPBOARD)
    button = page.locator('.code[data-lang="ts"]:not(.code-group)').first.locator(".code-copy")

    button.click()

    expect(button).to_have_text("Copied")
    assert clipboard(page) == TS_SOURCE


def test_copies_only_the_commands_of_a_console_block(open_site: Callable[..., Page]) -> None:
    page = open_site(**CLIPBOARD)
    button = page.locator('.code[data-lang="console"] .code-copy')

    button.click()

    expect(button).to_have_text("Copied 3 commands")
    assert clipboard(page) == "python3 ah spec render a.md --strict\nls -la \\\n  /tmp\nwhoami"


def test_copies_the_visible_tab_of_a_code_group(open_site: Callable[..., Page]) -> None:
    page = open_site(**CLIPBOARD)
    group = page.locator(".code-group").nth(1)

    group.get_by_role("tab", name="Python").click()
    group.locator(".code-copy").click()

    expect(group.locator(".code-copy")).to_have_text("Copied")
    assert clipboard(page) == "client.close()"
