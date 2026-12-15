import shutil
from pathlib import Path
from typing import Any

import pytest

from agent_harness import selftest
from agent_harness.spec import compat_v084, markdown
from agent_harness.spec.blocks import tabs
from agent_harness.spec.extension_loader import checked_lexer
from agent_harness.spec.extensions import (
    Block,
    Extension,
    ExtensionError,
    Lexer,
    Mark,
    Registry,
)
from agent_harness.spec.layout import Layout
from agent_harness.spec.markdown import Dialect, SpecError
from agent_harness.spec.render import TEMPLATE, builtin_dialect, render_with_template

PACKAGE = Path(__file__).resolve().parents[3]
GOLDEN = PACKAGE / "tests" / "fixtures" / "spec-render"
LAYOUT = Layout(dirs=("docs/specs",), archive="archive", out="dist")
SLOTS = (
    "{{BODY}}",
    "{{NAV}}",
    "{{TITLE}}",
    "{{DATE}}",
    '<li class="chip">{{STATUS}}</li>',
    '<li class="chip">{{SUBJECT}}</li>',
    '<li class="chip">{{RANGE}}</li>',
    "{{STANDFIRST}}",
    "{{KIND}}",
    "{{KIND_CLASS}}",
    "{{SOURCE}}",
    "{{WORDMARK}}",
    "{{FOOTER}}",
    "{{EXTENSION_CSS}}",
    "{{EXTENSION_SCRIPT}}",
)
SHELL = "\x02".join(SLOTS)
# The heading sits on line 6, so the first body block below it starts on line 8.
HEAD = "# T\n\nDate: 2026-01-01\nStatus: draft\n\n## S\n\n"


def fields(md: str, dialect: Dialect | None = None, **kw: Any) -> list[str]:
    html, _ = render_with_template(
        HEAD + md, "docs/specs/a.md", SHELL, LAYOUT, dialect=dialect or Dialect(Registry()), **kw
    )
    return html.split("\x02")


def body(md: str, dialect: Dialect | None = None, **kw: Any) -> str:
    return fields(md, dialect, **kw)[0].split("\n", 1)[1]


def old_body(md: str) -> str:
    page = compat_v084.render_page(HEAD + md, "docs/specs/a.md", SHELL, LAYOUT)
    return page.split("\x02")[0].split("\n", 1)[1]


def registry_with(**parts: Any) -> tuple[Registry, Extension]:
    ext = Extension("tests.fake", css=".fake{}", script="fake();", **parts)
    registry = Registry()
    for field in ("blocks", "inlines", "lexers"):
        for name, part in parts.get(field, {}).items():
            getattr(registry, field)[name] = (part, ext)
    return registry, ext


@pytest.mark.parametrize(
    "md",
    [
        "Intro.\n\n    four spaces after a blank line\n",
        "Text above\n---\n",
        "<div>a line that starts with a tag</div>\n",
        "A &amp; entity and a <b>tag</b>.\n",
        "| a | b |\n|---|---|\n| 1 | 2 | 3 |\n",
    ],
)
def test_reads_an_old_construct_as_v084_did(md: str) -> None:
    assert body(md) == old_body(md)


def test_renders_a_table_in_a_list_item_as_a_table() -> None:
    got = body("- item:\n\n  | Key | Value |\n  |---|---|\n  | a | b | c |\n\n  After.\n")

    assert got == (
        '<ul><li>item:<div class="scroller"><table><thead><tr><th>Key</th><th>Value</th></tr>'
        "</thead><tbody><tr><td>a</td><td>b</td><td>c</td></tr></tbody></table></div>"
        "<p>After.</p></li></ul>"
    )


def test_renders_a_table_in_a_quote_without_the_quote_marks() -> None:
    got = body("> | a | b |\n> |---|---|\n> | 1 | 2 |\n")

    assert got == (
        '<blockquote><div class="scroller"><table><thead><tr><th>a</th><th>b</th></tr></thead>'
        "<tbody><tr><td>1</td><td>2</td></tr></tbody></table></div></blockquote>"
    )


def test_renders_the_lists_code_and_block_kinds_of_a_quote(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_code(monkeypatch)
    registry, _ = registry_with(blocks={"chat": lambda block: "<chat>"})

    got = body(
        "> Lead.\n>\n> - one\n> - two\n>\n> ```ts\n> a\n> ```\n>\n> ```chat\n> x\n> ```\n",
        Dialect(registry),
    )

    assert got == (
        "<blockquote><p>Lead.</p><ul><li>one</li><li>two</li></ul><code-block ts><chat>"
        "</blockquote>"
    )


def test_keeps_a_heading_in_a_quote_or_a_list_out_of_the_contents_list() -> None:
    md = "> ## Quoted\n\n- ## Listed\n\n## Real\n"
    html, sections = render_with_template(
        HEAD + md, "docs/specs/a.md", SHELL, LAYOUT, dialect=Dialect(Registry())
    )
    nav = html.split("\x02")[1]

    assert sections == 2
    assert ">S</a>" in nav
    assert ">Real</a>" in nav
    assert "Quoted" not in nav
    assert "Listed" not in nav
    assert '<blockquote><h2 id="quoted"' in html


def test_holds_shorter_backtick_fences_in_a_longer_backtick_fence() -> None:
    got = body("````markdown\n# In\n\n```\ndiagram\n```bash\nrun\n```\n````\n\nAfter.\n")

    assert got.count('<div class="code"') == 1
    assert "```\ndiagram\n```bash\nrun\n```</code>" in got
    assert got.endswith("\n<p>After.</p>")


def test_keeps_backtick_fences_inside_a_tilde_fence() -> None:
    got = body("~~~~markdown\n```ts\nconst a = 1;\n```\n~~~~\n")

    assert got.count('<div class="code"') == 1
    assert '<code class="language-markdown">```ts\nconst a = 1;\n```</code>' in got


def test_renders_a_dash_line_after_a_blank_line_as_a_rule() -> None:
    assert body("A\n\n---\n\nB\n") == "<p>A</p>\n<hr>\n<p>B</p>"


def test_lets_an_ordered_item_of_any_number_end_a_paragraph() -> None:
    got = body("Step list:\n7. Run it.\n")

    assert got == '<p>Step list:</p>\n<ol start="7"><li>Run it.</li></ol>'


def test_writes_the_golden_body_of_the_constructs_fixture_except_its_code_blocks() -> None:
    source = (GOLDEN / "constructs.md").read_text(encoding="utf-8")
    golden = (GOLDEN / "constructs.html").read_text(encoding="utf-8")
    page, _ = render_with_template(
        source, "docs/specs/constructs.md", TEMPLATE.read_text(encoding="utf-8"), LAYOUT
    )

    def main(html: str) -> list[str]:
        lines = html[html.index("<main>") : html.index("</main>")].split("\n")
        return [line for line in lines if not line.startswith('<div class="code"')]

    def standfirst(html: str) -> str:
        return html[html.index('<p class="standfirst">') :].split("\n", 1)[0]

    assert main(page) == main(golden)
    assert standfirst(page) == standfirst(golden)


def test_names_the_line_of_a_refused_link_on_the_second_line_of_a_paragraph() -> None:
    with pytest.raises(SpecError, match=r"^docs/specs/a\.md:9: a link must be a relative path"):
        body("First line\nthen [x](javascript:y).\n")


def test_keeps_the_refusal_of_a_link_form_that_commonmark_reads_as_text() -> None:
    with pytest.raises(SpecError, match=r"^docs/specs/a\.md:8: a link must be a relative path"):
        body("See [x](java\tscript:y).\n")


def test_refuses_an_image_outside_assets_with_the_message_of_v084() -> None:
    with pytest.raises(SpecError, match=r"^docs/specs/a\.md:8: an image must be referenced as"):
        body("![x](pictures/a.png)\n")


def test_renders_a_missing_image_as_a_box_and_names_its_line_in_placeholder_mode() -> None:
    warnings: list[str] = []

    got = body("Text\n![x](assets/a.png)\n", asset_check=lambda url: f"no {url}", warnings=warnings)

    assert got == '<p>Text <span class="missing-asset">image missing: assets/a.png</span></p>'
    assert warnings == ["docs/specs/a.md:9: no assets/a.png"]


def test_renders_an_unknown_inline_mark_as_text_and_warns_with_its_line() -> None:
    dialect = Dialect(Registry())

    got = body("First line\nthen :nope[x **y**] here.\n", dialect)

    assert got == "<p>First line then :nope[x <strong>y</strong>] here.</p>"
    assert dialect.warnings == ["docs/specs/a.md:9: no inline mark 'nope'; it renders as text"]


def test_keeps_every_character_of_an_unknown_mark_and_renders_a_link_inside_it() -> None:
    dialect = Dialect(Registry())

    assert body('See :nope[x]{a="b"} here.\n', dialect) == '<p>See :nope[x]{a="b"} here.</p>'
    assert body("See :nope[[y](https://a.b)]{c=d} here.\n", dialect) == (
        '<p>See :nope[<a href="https://a.b">y</a>]{c=d} here.</p>'
    )
    assert dialect.warnings == ["docs/specs/a.md:8: no inline mark 'nope'; it renders as text"] * 2


def test_refuses_an_unknown_inline_mark_with_strict() -> None:
    with pytest.raises(SpecError, match=r"^docs/specs/a\.md:8: no inline mark 'nope'; it renders"):
        body(":nope[x]\n", Dialect(Registry(), strict=True))


def test_passes_a_known_mark_its_rendered_content_attributes_and_line() -> None:
    seen: list[Mark] = []

    def key(mark: Mark) -> str:
        seen.append(mark)
        return f"<kbd>{mark.content}</kbd>"

    registry, ext = registry_with(inlines={"key": key})
    dialect = Dialect(registry)

    parts = fields('Press :key[**Ctrl**]{tone="warn"} and (:key[C]).\n', dialect)

    assert parts[0].endswith("<p>Press <kbd><strong>Ctrl</strong></kbd> and (<kbd>C</kbd>).</p>")
    assert [(m.name, m.content, dict(m.attrs), m.line) for m in seen] == [
        ("key", "<strong>Ctrl</strong>", {"tone": "warn"}, 8),
        ("key", "C", {}, 8),
    ]
    assert registry.used == [ext]
    assert parts[13] == ".fake{}"
    assert parts[14] == "fake();"


@pytest.mark.parametrize("md", ["`:key[x]`\n", "a:key[x]\n"])
def test_reads_no_mark_inside_a_code_span_or_after_a_word(md: str) -> None:
    registry, _ = registry_with(inlines={"key": lambda mark: "MARK"})
    dialect = Dialect(registry)

    assert "MARK" not in body(md, dialect)
    assert dialect.warnings == []


def test_refuses_a_known_mark_with_malformed_attributes_with_its_line() -> None:
    registry, _ = registry_with(inlines={"key": lambda mark: "MARK"})

    with pytest.raises(SpecError) as refused:
        body("Text\nthen :key[x]{tone=warn}\n", Dialect(registry))

    assert str(refused.value) == (
        "docs/specs/a.md:9: the inline mark 'key' has malformed attributes '{tone=warn}'; "
        'write each one as key="value"'
    )


def test_renders_an_unknown_mark_with_malformed_attributes_as_text_and_warns() -> None:
    dialect = Dialect(Registry())

    assert body(":nope[x]{tone=warn}\n", dialect) == "<p>:nope[x]{tone=warn}</p>"
    assert dialect.warnings == ["docs/specs/a.md:8: no inline mark 'nope'; it renders as text"]


def test_refuses_a_project_mark_that_fails_with_its_origin_and_line() -> None:
    def key(mark: Mark) -> str:
        raise KeyError("tone")

    registry, _ = registry_with(inlines={"key": key})

    with pytest.raises(SpecError) as refused:
        body("Text\nthen :key[x]\n", Dialect(registry))

    assert str(refused.value) == (
        "docs/specs/a.md:9: the inline mark 'key' of tests.fake failed: KeyError: 'tone'"
    )


def test_strips_an_inline_mark_to_its_content_for_a_nav_label() -> None:
    assert markdown.plain(':kbd[Ctrl+C] and (:badge[**b**]{tone="warn"})') == "Ctrl+C and (b)"


def test_refuses_a_mark_that_raises_with_the_line_of_the_error() -> None:
    def key(mark: Mark) -> str:
        raise ExtensionError("the badge tone 'x' is none of info", mark.line)

    registry, _ = registry_with(inlines={"key": key})

    with pytest.raises(SpecError, match=r"^docs/specs/a\.md:8: the badge tone 'x' is none of"):
        body(":key[x]\n", Dialect(registry))


def test_gives_a_block_kind_its_body_lines_fence_line_and_info() -> None:
    seen: list[Block] = []

    def chat(block: Block) -> str:
        seen.append(block)
        return f"<chat>{block.inline('**hi**')}</chat>"

    registry, ext = registry_with(blocks={"chat": chat})

    got = body("Intro.\n\n```chat\n> /start\n< Hello\n```\n", Dialect(registry))

    assert got == "<p>Intro.</p>\n<chat><strong>hi</strong></chat>"
    assert [(b.lines, b.line, b.info.word) for b in seen] == [(("> /start", "< Hello"), 10, "chat")]
    assert registry.used == [ext]


@pytest.mark.parametrize(
    ("line", "expected"),
    [(12, r"^docs/specs/a\.md:12: bad line$"), (0, r"^docs/specs/a\.md:8: bad line$")],
)
def test_turns_a_block_refusal_into_a_spec_error(line: int, expected: str) -> None:
    def chat(block: Block) -> str:
        raise ExtensionError("bad line", line)

    registry, _ = registry_with(blocks={"chat": chat})

    with pytest.raises(SpecError, match=expected):
        body("```chat\nx\n```\n", Dialect(registry))


def test_refuses_a_project_block_that_fails_with_its_origin_and_fence_line() -> None:
    def chat(block: Block) -> str:
        return block.lines[5]

    registry, _ = registry_with(blocks={"chat": chat})

    with pytest.raises(SpecError) as refused:
        body("Intro.\n\n```chat\nx\n```\n", Dialect(registry))

    assert str(refused.value) == (
        "docs/specs/a.md:10: the block kind 'chat' of tests.fake failed: "
        "IndexError: tuple index out of range"
    )


def test_gives_a_block_kind_its_extra_info_parts_without_a_warning() -> None:
    seen: list[Block] = []

    def chat(block: Block) -> str:
        seen.append(block)
        return "<chat>"

    registry, _ = registry_with(blocks={"chat": chat})
    dialect = Dialect(registry, strict=True)

    body("```chat foo=1 {2}\nx\n```\n", dialect)

    assert seen[0].info.extra == ("foo=1", "{2}")
    assert dialect.warnings == []


@pytest.mark.parametrize("kind", ["telegram", "device"])
def test_refuses_an_info_string_part_after_a_built_in_block_kind_with_the_fence_line(
    kind: str,
) -> None:
    with pytest.raises(SpecError, match=rf"^docs/specs/a\.md:10: the {kind} block takes "):
        body(f"Intro.\n\n```{kind} foo\nx\n```\n", builtin_dialect())


def test_refuses_a_lexer_that_changes_the_text_with_the_fence_line() -> None:
    lexer = checked_lexer(lambda source: [("text", source + "!")], "tests.fake")
    registry, _ = registry_with(lexers={"zz": lexer})

    with pytest.raises(SpecError) as refused:
        body("Intro.\n\n```zz\nx\n```\n", Dialect(registry))

    assert str(refused.value) == "docs/specs/a.md:10: the lexer of tests.fake changed the code text"


def test_refuses_a_project_lexer_that_fails_with_its_origin_and_fence_line() -> None:
    def lexer(source: str) -> list[tuple[str, str]]:
        raise RuntimeError("no grammar")

    registry, _ = registry_with(lexers={"zz": lexer})

    with pytest.raises(SpecError) as refused:
        body("Intro.\n\n```zz\nx\n```\n", Dialect(registry))

    assert str(refused.value) == (
        "docs/specs/a.md:10: the lexer 'zz' of tests.fake failed: RuntimeError: no grammar"
    )


def test_adds_the_tab_switch_only_for_markup_that_carries_the_group_attribute() -> None:
    parts = fields('```text\n<div data-lw-group="label">\n```\n\nSee `data-lw-group="x"`.\n')

    assert tabs.CSS not in parts[13]
    assert tabs.SCRIPT not in parts[14]
    assert 'data-lw-group="label"' in parts[0]


def fake_code(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, Any]]:
    calls: list[tuple[str, Any]] = []

    def render_code(block: Block, lexer: Lexer | None) -> str:
        calls.append(("code", (block.info.word, block.lines, lexer)))
        return f"<code-block {block.info.word}>"

    def render_group(blocks: list[Block], lexers: list[Lexer | None]) -> str:
        calls.append(("group", ([b.info.label for b in blocks], lexers)))
        return f'<div data-lw-group="label">{len(blocks)}</div>'

    monkeypatch.setattr(markdown, "render_code", render_code)
    monkeypatch.setattr(markdown, "render_group", render_group)
    return calls


def test_gives_a_code_block_the_lexer_of_its_word_and_none_for_an_unknown_word(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = fake_code(monkeypatch)

    def lex(source: str) -> list[tuple[str, str]]:
        return [("text", source)]

    registry, ext = registry_with(lexers={"ts": lex})
    dialect = Dialect(registry)

    got = body("```ts\nconst a = 1\n```\n\n```\n\n```\n\n```caddyfile\nx\n```\n", dialect)

    assert got == "<code-block ts>\n<code-block text>\n<code-block caddyfile>"
    assert [(kind, args[:2]) for kind, args in calls] == [
        ("code", ("ts", ("const a = 1",))),
        ("code", ("text", ("",))),
        ("code", ("caddyfile", ("x",))),
    ]
    given = calls[0][1][2]
    assert given is not None
    assert given("a b") == [("text", "a b")]
    assert [args[2] for _, args in calls[1:]] == [None, None]
    assert ext in registry.used
    assert any(used.origin == markdown.CODE_ORIGIN for used in registry.used)


def test_groups_adjacent_label_blocks_and_adds_the_tab_switch_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = fake_code(monkeypatch)
    md = (
        "```ts [TypeScript]\na\n```\n\n```python [Python]\nb\n```\n\nText.\n\n"
        "```ts [TypeScript]\nc\n```\n\n```python [Python]\nd\n```\n\n```bash [Bash]\ne\n```\n"
    )

    parts = fields(md)

    assert [kind for kind, _ in calls] == ["group", "group"]
    assert calls[1][1][0] == ["TypeScript", "Python", "Bash"]
    assert parts[13].count(tabs.CSS) == 1
    assert parts[14].count(tabs.SCRIPT) == 1


def test_renders_a_lone_label_block_as_one_code_block(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = fake_code(monkeypatch)

    body("```ts [TypeScript]\na\n```\n\nText.\n\n```python [Python]\nb\n```\n")

    assert [kind for kind, _ in calls] == ["code", "code"]


def test_warns_once_of_an_info_string_part_and_refuses_it_with_strict(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_code(monkeypatch)
    dialect = Dialect(Registry())

    body("```ts foo=1\na\n```\n", dialect)

    assert dialect.warnings == [
        "docs/specs/a.md:8: the info string part 'foo=1' is no [Label] and no title=\"...\"; "
        "it stays in the label"
    ]
    with pytest.raises(SpecError, match=r"^docs/specs/a\.md:8: the info string part 'foo=1'"):
        body("```ts foo=1\na\n```\n", Dialect(Registry(), strict=True))


def test_fills_the_extension_slots_with_nothing_on_a_page_with_no_part() -> None:
    parts = fields("Plain text.\n")

    assert parts[13:] == ["", ""]


def test_imports_the_parser_from_the_vendored_wheel() -> None:
    import markdown_it  # type: ignore[import-not-found, unused-ignore]

    assert "/vendor/markdown-it-py/" in Path(markdown_it.__file__).as_posix()
    assert ".whl/" in Path(markdown_it.__file__).as_posix()


def test_selftest_passes_each_vendored_wheel_and_fails_a_changed_byte(tmp_path: Path) -> None:
    shutil.copytree(PACKAGE / "vendor", tmp_path / "vendor")
    clean = selftest.run_vendor_check(tmp_path)
    wheel = next((tmp_path / "vendor" / "markdown-it-py").glob("*/*.whl"))
    data = bytearray(wheel.read_bytes())
    data[100] ^= 1
    wheel.write_bytes(bytes(data))

    changed = selftest.run_vendor_check(tmp_path)

    assert len(clean) == 2
    assert all(result.ok for result in clean)
    failed = [result for result in changed if not result.ok]
    assert [result.fixture for result in failed] == [
        f"markdown-it-py/{wheel.parent.name}/{wheel.name}"
    ]
    assert "is not the" in failed[0].detail
