import html
import re

from agent_harness.spec.blocks import code
from agent_harness.spec.blocks.info import parse_info
from agent_harness.spec.extensions import Assets, Block, Info


def block(source: str, info: str = "ts", line: int = 3) -> Block:
    return Block(
        lines=tuple(source.split("\n")),
        line=line,
        info=parse_info(info, line, lambda message, at: None),
        assets=Assets(prefix=""),
        inline=lambda text: text,
        warn=lambda message, at: None,
    )


def render(source: str, info: str = "ts") -> str:
    made = block(source, info)
    return code.render_code(made, code.LEXERS.get(made.info.word))


def code_texts(page: str) -> list[str]:
    inner = re.findall(r"<code[^>]*>(.*?)</code>", page, re.DOTALL)
    return [html.unescape(re.sub(r"<[^>]+>", "", part)) for part in inner]


def test_a_block_keeps_the_outer_element_and_adds_a_header_row() -> None:
    page = render("const a = 1;")

    assert page.startswith('<div class="code" data-lang="ts"><div class="code-head">')
    assert '<span class="lang">ts</span>' in page
    assert '<pre><code class="language-ts">' in page
    assert '<span class="tk-k">const</span>' in page
    assert '<span class="tk-n">1</span>' in page


def test_the_text_of_the_code_equals_the_source_for_each_lexer() -> None:
    source = 'a <b> & "c" \'d\' `e` # f // g /* h */ $i\n  <!-- j --> 1.5 [k]\n+l\n-m'
    for word in code.LEXERS:
        assert code_texts(render(source, word)) == [source], word


def test_a_title_replaces_the_word_in_the_header() -> None:
    page = render("x", 'ts title="a.ts"')

    assert '<span class="title">a.ts</span>' in page
    assert '<span class="lang">' not in page


def test_a_label_shows_when_no_title_is_given() -> None:
    assert '<span class="title">TypeScript</span>' in render("x", "ts [TypeScript]")


def test_an_unknown_part_stays_in_the_header_label() -> None:
    page = render("x", "ts foo=1")

    assert '<span class="lang">ts</span><span class="extra">foo=1</span>' in page


def test_an_unknown_word_renders_plain_escaped_text() -> None:
    page = render("reverse_proxy <a> & b", "caddyfile")

    assert page == (
        '<div class="code" data-lang="caddyfile"><div class="code-head">'
        '<span class="lang">caddyfile</span></div><pre><code class="language-caddyfile">'
        "reverse_proxy &lt;a&gt; &amp; b</code></pre></div>"
    )


def test_mermaid_and_text_have_no_lexer() -> None:
    assert "mermaid" not in code.LEXERS
    assert "text" not in code.LEXERS
    assert "tk-" not in render("graph TD; A-->B", "mermaid")


def test_the_header_text_and_the_word_are_escaped() -> None:
    page = render("x", 'a"b title="<i>"')

    assert 'data-lang="a&quot;b"' in page
    assert '<span class="title">&lt;i&gt;</span>' in page


def test_a_token_kind_that_is_no_class_name_gets_no_span() -> None:
    def odd(source: str) -> list[tuple[str, str]]:
        return [('x" onclick="', source)]

    assert code.colour("<a>", odd) == "&lt;a&gt;"


def test_a_group_is_one_code_element_with_tabs_and_a_pane_per_block() -> None:
    blocks = [block("const a = 1", "ts [TypeScript]"), block("a = 1", "python [Python]")]
    page = code.render_group(blocks, [code.LEXERS["ts"], code.LEXERS["python"]])

    assert page.startswith(
        '<div class="code code-group" data-lang="ts" data-lw-group="label" data-blocks="2">'
    )
    assert page.count('class="lw-tab"') == 2
    assert 'data-lw-tab="TypeScript" aria-selected="true"' in page
    assert 'data-lw-tab="Python" aria-selected="false"' in page
    assert '<div class="lw-pane" data-lw-pane="Python">' in page
    assert '<code class="language-python">' in page
    assert code_texts(page) == ["const a = 1", "a = 1"]


def test_a_group_shows_the_title_of_a_tab_above_its_code() -> None:
    blocks = [
        block("const a = 1", 'ts [TypeScript] title="src/a.mts"'),
        block("a = 1", "python [Python]"),
    ]
    page = code.render_group(blocks, [code.LEXERS["ts"], code.LEXERS["python"]])

    assert '<div class="code-title">src/a.mts</div><pre><code class="language-ts">' in page
    assert page.count('class="code-title"') == 1
    assert code_texts(page) == ["const a = 1", "a = 1"]


def test_a_group_pane_with_no_lexer_renders_plain() -> None:
    blocks = [block("a", "ts [A]"), block("<b>", "caddyfile [B]")]
    page = code.render_group(blocks, [code.LEXERS["ts"], None])

    assert '<code class="language-caddyfile">&lt;b&gt;</code>' in page


def test_the_module_is_an_extension_with_lexers_only() -> None:
    assert code.BLOCKS == {}
    assert code.INLINES == {}


def test_the_css_defines_token_colours_light_and_dark() -> None:
    assert code.CSS.count("--tk-keyword:") == 3
    assert "@media (prefers-color-scheme:dark)" in code.CSS
    assert ':root[data-theme="dark"]' in code.CSS
    for kind in ("k", "s", "n", "c", "f", "t", "p", "r", "o", "v", "prompt", "out"):
        assert f".tk-{kind}{{" in code.CSS


def test_the_prompt_is_not_selectable_and_print_hides_the_copy_button() -> None:
    assert re.search(r"\.tk-prompt\{[^}]*user-select:none", code.CSS)
    assert re.search(r"@media print\{\.code-copy\{display:none\}", code.CSS)


def test_the_script_adds_the_copy_button_and_its_labels() -> None:
    script = code.SCRIPT

    assert "document.querySelectorAll('.code > .code-head')" in script
    assert "language-console" in script
    for label in ("'Copy'", "'Copied'", "' command'", "' commands'", "'Copy failed'"):
        assert label in script
    assert "1400" in script


def test_info_from_a_block_kind_is_used_as_given() -> None:
    made = Block(
        lines=("x",),
        line=1,
        info=Info(word="sql", title="q.sql"),
        assets=Assets(prefix=""),
        inline=lambda text: text,
        warn=lambda message, at: None,
    )

    assert '<span class="title">q.sql</span>' in code.render_code(made, code.LEXERS["sql"])
