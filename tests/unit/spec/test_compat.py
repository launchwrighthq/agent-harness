import ast
from pathlib import Path
from typing import Any

import pytest

from agent_harness.spec import compat, compat_v084, render
from agent_harness.spec.markdown import SpecError

SRC = Path(__file__).resolve().parents[3] / "src" / "agent_harness"
HEAD = "# T\n\nDate: 2026-01-01\nStatus: draft\n\n## 1. One\n\n"
PAGE = "<html><body><nav><ul><li>x</li></ul></nav><main>{}</main></body></html>"
TABLE = "<div class='scroller'><table><tr><td>cell</td></tr></table></div>"


def test_reports_a_lost_word_and_each_construct_count_that_differs() -> None:
    old = PAGE.format(f"<p>keep lost</p>{TABLE}<div class='code x'><pre>a</pre></div>")
    new = PAGE.format("<p>keep</p><div class='code'><pre>a</pre></div><p>cell</p>")

    assert compat.page_findings(old, new) == [
        "words only v0.8.4 shows: lost",
        "table: v0.8.4 writes 1, the engine writes 0",
    ]


def test_reads_a_coloured_token_inside_a_word_as_one_word() -> None:
    old = PAGE.format("<pre><code>app.get(x)</code></pre>")
    new = PAGE.format('<pre><code><span class="tk-v">app</span>.<span>get</span>(x)</code></pre>')

    assert compat.page_findings(old, new) == []


def test_counts_no_construct_inside_the_nav() -> None:
    _, counts = compat.read_page(PAGE.format("<ul><li>a</li><li>b</li></ul><img src='x'>"))

    assert counts == {"h2": 0, "h3": 0, "h4": 0, "table": 0, "div.code": 0, "li": 2, "img": 1}


def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, sources: dict[str, str]) -> None:
    (tmp_path / ".agents").mkdir()
    (tmp_path / ".agents" / "harness.toml").write_text('[specs]\ndirs = ["docs/specs"]\n')
    for name, text in sources.items():
        (tmp_path / "docs" / "specs").mkdir(parents=True, exist_ok=True)
        (tmp_path / "docs" / "specs" / name).write_text(text, encoding="utf-8")
    monkeypatch.setenv("AH_ROOT", str(tmp_path))
    monkeypatch.chdir(tmp_path)


def test_gives_three_findings_for_a_lost_word_a_lost_table_and_a_new_refusal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    project(tmp_path, monkeypatch, {"a.md": HEAD + "Same text.\n", "b.md": HEAD + "Refused.\n"})
    old_page = compat_v084.render_page
    new_page = render.render_with_template

    def v084(markdown: str, source: str, *args: Any) -> str:
        page = old_page(markdown, source, *args)
        return page.replace("<p>Same text.</p>", f"<p>Same gone text.</p>{TABLE}")

    def engine(markdown: str, source: str, *args: Any) -> tuple[str, int]:
        if source.endswith("b.md"):
            raise SpecError(f"{source}:8: a new refusal")
        return new_page(markdown, source, *args)

    monkeypatch.setattr(compat_v084, "render_page", v084)
    monkeypatch.setattr(compat.render, "render_with_template", engine)

    code = compat.main(["docs/specs/a.md", "docs/specs/b.md"])

    assert code == 1
    assert capsys.readouterr().out.splitlines() == [
        "docs/specs/a.md: words only v0.8.4 shows: cell, gone",
        "docs/specs/a.md: table: v0.8.4 writes 1, the engine writes 0",
        "docs/specs/b.md: the engine refuses it: docs/specs/b.md:8: a new refusal",
        "compat: 3 findings in 2 of 2 specs",
    ]


def test_reports_no_finding_for_the_old_constructs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    text = (
        "Intro.\n\n    four spaces\n\nText\n---\n\n<div>tag</div>\n\n> - quoted\n> - list\n\n"
        "Steps:\n7. Run it.\n\n| a | b |\n|---|---|\n| `x|y` | 2 |\n"
    )
    project(tmp_path, monkeypatch, {"a.md": HEAD + text})

    assert compat.main(["--all"]) == 0
    assert capsys.readouterr().out == "compat: 0 findings in 0 of 1 specs\n"


def test_refuses_a_call_with_no_source(capsys: pytest.CaptureFixture[str]) -> None:
    assert compat.main([]) == 2
    assert capsys.readouterr().err == f"{compat.USAGE}\n"


def test_lets_only_the_compat_command_import_the_frozen_parser() -> None:
    importers = []
    for path in sorted(SRC.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names: list[str] = []
            if isinstance(node, ast.ImportFrom):
                names = [f"{node.module}.{alias.name}" for alias in node.names]
                names.append(node.module or "")
            elif isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            if any(name.endswith("compat_v084") for name in names):
                importers.append(path.relative_to(SRC).as_posix())

    assert importers == ["spec/compat.py"]
