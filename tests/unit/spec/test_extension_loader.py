import sys
import types
from pathlib import Path

import pytest

from agent_harness import HarnessError, config
from agent_harness.spec import blocks
from agent_harness.spec.extension_loader import build_registry
from agent_harness.spec.extensions import Assets, Block, ExtensionError, Info, Mark
from agent_harness.spec.html import esc

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"
SAMPLE = "spec-extensions"
FAKE = "lwtest_fake_builtin"


def fake_builtin(**members: object) -> types.ModuleType:
    module = types.ModuleType(FAKE)
    for name, value in members.items():
        setattr(module, name, value)
    return module


@pytest.fixture
def builtins(monkeypatch: pytest.MonkeyPatch) -> None:
    """The real inline marks and a fake built-in with a `telegram` kind and a `ts` lexer, so
    the tests do not wait on the other built-in modules."""
    module = fake_builtin(
        BLOCKS={"telegram": lambda block: "<div>built-in chat</div>"},
        LEXERS={"ts": lambda source: [("text", source)]},
        CSS=".fake{}",
    )
    monkeypatch.setitem(sys.modules, FAKE, module)
    names = ("agent_harness.spec.blocks.inline_marks", FAKE)
    monkeypatch.setattr(blocks, "BUILTIN_MODULES", names)
    monkeypatch.setattr(sys, "path", list(sys.path))


def block(lines: tuple[str, ...], line: int = 3) -> Block:
    return Block(
        lines=lines,
        line=line,
        info=Info("card"),
        assets=Assets(prefix=""),
        inline=esc,
        warn=lambda message, at: None,
    )


def project(root: Path, files: dict[str, str]) -> str:
    folder = root / "ext"
    folder.mkdir()
    for name, text in files.items():
        (folder / name).write_text(text, encoding="utf-8")
    return "ext"


@pytest.mark.usefixtures("builtins")
def test_reads_the_parts_of_each_built_in_module() -> None:
    registry = build_registry(FIXTURES, "")

    assert sorted(registry.blocks) == ["telegram"]
    assert sorted(registry.inlines) == ["badge", "kbd"]
    assert sorted(registry.lexers) == ["ts"]
    assert registry.inlines["kbd"][1].origin == "agent_harness.spec.blocks.inline_marks"
    assert registry.blocks["telegram"][1].css == ".fake{}"
    assert registry.notes == []


@pytest.mark.usefixtures("builtins")
def test_the_sample_folder_adds_a_block_kind_an_inline_mark_and_a_lexer() -> None:
    registry = build_registry(FIXTURES, SAMPLE)

    render_card, ext = registry.blocks["card"]
    render_tag, _ = registry.inlines["tag"]
    words, _ = registry.lexers["words"]
    assert ext.origin == "spec-extensions/lwfixture_cards.py"
    assert render_card(block(("Orders", "a <b>"))) == (
        '<div class="fx-card"><b>Orders</b><p>a &lt;b&gt;</p></div>'
    )
    assert render_tag(Mark("tag", "new", {}, 2)) == '<span class="fx-tag">new</span>'
    assert words("let x") == [("k", "let"), ("text", " "), ("text", "x")]
    assert registry.notes == []


@pytest.mark.usefixtures("builtins")
def test_imports_a_helper_once_and_never_as_a_module() -> None:
    registry = build_registry(FIXTURES, SAMPLE)
    build_registry(FIXTURES, SAMPLE)

    origins = {ext.origin for _, ext in [*registry.blocks.values(), *registry.inlines.values()]}
    assert "spec-extensions/lwfixture_helpers.py" not in origins
    assert sys.modules["lwfixture_helpers"].LOADS == ["loaded"]


@pytest.mark.usefixtures("builtins")
def test_puts_the_folder_at_the_end_of_the_import_path() -> None:
    build_registry(FIXTURES, SAMPLE)

    assert sys.path[-1] == str(FIXTURES / SAMPLE)


@pytest.mark.usefixtures("builtins")
def test_the_page_holds_the_css_of_a_used_module_once() -> None:
    registry = build_registry(FIXTURES, SAMPLE)
    _, ext = registry.blocks["card"]

    registry.use(ext)
    registry.use(registry.inlines["tag"][1])

    assert registry.css().count(".fx-card{") == 1
    assert registry.script() == "console.log('fx');"


@pytest.mark.usefixtures("builtins")
def test_a_project_name_replaces_the_built_in_with_a_note(tmp_path: Path) -> None:
    folder = project(
        tmp_path,
        {
            "chat.py": (
                "BLOCKS = {'telegram': lambda block: '<div>own chat</div>'}\n"
                "INLINES = {'kbd': lambda mark: '<kbd>own</kbd>'}\n"
                "LEXERS = {'ts': lambda source: [('text', source)]}\n"
            )
        },
    )

    registry = build_registry(tmp_path, folder)

    assert registry.blocks["telegram"][1].origin == "ext/chat.py"
    assert registry.inlines["kbd"][1].origin == "ext/chat.py"
    assert registry.lexers["ts"][1].origin == "ext/chat.py"
    assert registry.notes == [
        "note: ext/chat.py replaces the built-in block kind 'telegram'",
        "note: ext/chat.py replaces the built-in inline mark 'kbd'",
        "note: ext/chat.py replaces the built-in lexer 'ts'",
    ]


@pytest.mark.usefixtures("builtins")
def test_two_project_modules_with_one_name_refuse_with_both_files(tmp_path: Path) -> None:
    folder = project(
        tmp_path,
        {
            "a_marks.py": "INLINES = {'chip': lambda mark: ''}\n",
            "b_marks.py": "INLINES = {'chip': lambda mark: ''}\n",
        },
    )

    with pytest.raises(ExtensionError) as caught:
        build_registry(tmp_path, folder)

    assert caught.value.message == (
        "ext/a_marks.py and ext/b_marks.py both define the inline mark 'chip'"
    )
    assert caught.value.line == 0


@pytest.mark.usefixtures("builtins")
def test_two_built_in_modules_with_one_name_refuse(monkeypatch: pytest.MonkeyPatch) -> None:
    other = fake_builtin(INLINES={"kbd": lambda mark: ""})
    monkeypatch.setitem(sys.modules, "lwtest_other_builtin", other)
    names = ("agent_harness.spec.blocks.inline_marks", "lwtest_other_builtin")
    monkeypatch.setattr(blocks, "BUILTIN_MODULES", names)

    with pytest.raises(ExtensionError, match="both define the inline mark 'kbd'"):
        build_registry(FIXTURES, "")


@pytest.mark.usefixtures("builtins")
def test_a_module_that_fails_to_import_refuses_with_the_file_and_the_error(
    tmp_path: Path,
) -> None:
    folder = project(tmp_path, {"broken.py": "import lw_no_such_module\nBLOCKS = {}\n"})

    with pytest.raises(ExtensionError) as caught:
        build_registry(tmp_path, folder)

    assert caught.value.message == (
        "ext/broken.py fails to import: ModuleNotFoundError: No module named 'lw_no_such_module'"
    )
    assert caught.value.line == 0


@pytest.mark.usefixtures("builtins")
def test_a_module_with_a_syntax_error_refuses_with_the_file(tmp_path: Path) -> None:
    folder = project(tmp_path, {"bad.py": "BLOCKS = {\n"})

    with pytest.raises(ExtensionError, match=r"^ext/bad\.py fails to import: SyntaxError"):
        build_registry(tmp_path, folder)


@pytest.mark.usefixtures("builtins")
def test_a_member_that_is_no_table_of_functions_refuses(tmp_path: Path) -> None:
    folder = project(tmp_path, {"odd.py": "LEXERS = {'x': 'not a function'}\n"})

    with pytest.raises(ExtensionError) as caught:
        build_registry(tmp_path, folder)

    assert caught.value.message == "ext/odd.py: LEXERS must be a dict of names to functions"


@pytest.mark.usefixtures("builtins")
def test_a_lexer_that_changes_the_code_text_refuses(tmp_path: Path) -> None:
    folder = project(
        tmp_path, {"upper.py": "LEXERS = {'up': lambda source: [('k', source.upper())]}\n"}
    )
    lexer, _ = build_registry(tmp_path, folder).lexers["up"]

    assert lexer("ABC") == [("k", "ABC")]
    with pytest.raises(ExtensionError) as caught:
        lexer("abc")

    assert caught.value.message == "the lexer of ext/upper.py changed the code text"
    assert caught.value.line == 0


def test_a_built_in_lexer_gets_the_text_check_too(monkeypatch: pytest.MonkeyPatch) -> None:
    module = fake_builtin(LEXERS={"drop": lambda source: [("text", source[1:])]})
    monkeypatch.setitem(sys.modules, FAKE, module)
    monkeypatch.setattr(blocks, "BUILTIN_MODULES", (FAKE,))
    lexer, _ = build_registry(FIXTURES, "").lexers["drop"]

    with pytest.raises(ExtensionError, match=f"the lexer of {FAKE} changed the code text"):
        lexer("abc")


def write_config(root: Path, text: str) -> None:
    (root / ".agents").mkdir()
    (root / ".agents" / "harness.toml").write_text(text, encoding="utf-8")


def test_the_extensions_key_defaults_to_no_folder(tmp_path: Path) -> None:
    assert config.get("specs.extensions", tmp_path) == ""


def test_the_extensions_key_gives_a_folder_of_the_checkout(tmp_path: Path) -> None:
    write_config(tmp_path, '[specs]\nextensions = "docs/specs/extensions"\n')
    (tmp_path / "docs" / "specs" / "extensions").mkdir(parents=True)

    assert config.get("specs.extensions", tmp_path) == "docs/specs/extensions"


@pytest.mark.parametrize("value", ["../ext", "/abs/ext"])
def test_the_extensions_key_refuses_a_path_outside_the_checkout(tmp_path: Path, value: str) -> None:
    write_config(tmp_path, f'[specs]\nextensions = "{value}"\n')

    with pytest.raises(HarnessError) as caught:
        config.get("specs.extensions", tmp_path)

    assert str(caught.value) == (
        "config key specs.extensions must be a folder path relative to the repository root, "
        f"with no `..` part, got '{value}'. Fix {tmp_path / '.agents' / 'harness.toml'}."
    )


def test_the_extensions_key_refuses_a_path_that_is_no_folder(tmp_path: Path) -> None:
    write_config(tmp_path, '[specs]\nextensions = "docs/ext"\n')

    with pytest.raises(HarnessError) as caught:
        config.get("specs.extensions", tmp_path)

    assert str(caught.value) == (
        f"config key specs.extensions names docs/ext, which is no folder of {tmp_path}. "
        f"Make the folder or fix {tmp_path / '.agents' / 'harness.toml'}."
    )
