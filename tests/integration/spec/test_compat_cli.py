import subprocess
import sys
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[3]
LAUNCHER = PACKAGE / "bin" / "ah"
FIXTURES = PACKAGE / "tests" / "fixtures" / "spec-render"
HEAD = "# A\n\nDate: 2026-01-01\nStatus: draft\n\n## 1. One\n\n"


def run_ah(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(LAUNCHER), *args], cwd=cwd, capture_output=True, text=True, check=False
    )


def write(root: Path, path: str, text: str) -> None:
    (root / path).parent.mkdir(parents=True, exist_ok=True)
    (root / path).write_text(text, encoding="utf-8")


def fixture_project(root: Path) -> None:
    config = '[specs]\ndirs = ["docs/specs", "docs/superpowers/plans"]\n'
    write(root, ".agents/harness.toml", config)
    write(root, "docs/specs/constructs.md", (FIXTURES / "constructs.md").read_text())
    write(
        root,
        "docs/superpowers/plans/archive/2026-01-02-archived-plan.md",
        (FIXTURES / "2026-01-02-archived-plan.md").read_text(),
    )
    for asset in ("drawing.png", "session.webm", "icon.svg"):
        write(root, f"docs/specs/assets/{asset}", "")
    write(root, "docs/superpowers/plans/assets/one.png", "")


def test_finds_no_lost_word_and_no_refusal_in_the_render_fixtures(tmp_path: Path) -> None:
    fixture_project(tmp_path)

    done = run_ah(tmp_path, "spec", "compat", "--all")

    assert (done.returncode, done.stderr) == (0, "")
    *notes, last = done.stdout.splitlines()
    assert all(line.startswith("note: ") for line in notes)
    assert last.startswith("compat: 0 findings and ")


def test_reports_a_refusal_of_both_engines_and_exits_1(tmp_path: Path) -> None:
    write(tmp_path, "docs/specs/a.md", HEAD + "![x](assets/gone.png)\n")
    write(tmp_path, "docs/specs/b.md", HEAD + "Fine.\n")

    done = run_ah(tmp_path, "spec", "compat", "docs/specs/a.md", "docs/specs/b.md")

    missing = (
        "docs/specs/a.md:8: the image assets/gone.png has no file at docs/specs/assets/gone.png"
    )
    assert done.returncode == 1
    assert done.stdout.splitlines() == [
        f"docs/specs/a.md: v0.8.4 refuses it: {missing}",
        f"docs/specs/a.md: the engine refuses it: {missing}",
        "compat: 2 findings and 0 notes in 1 of 2 specs",
    ]


def test_lists_the_compat_command_in_the_spec_usage(tmp_path: Path) -> None:
    done = run_ah(tmp_path, "spec", "--help")

    assert "  compat   compare each spec under the v0.8.4 parser and the current engine" in (
        done.stdout
    )


def test_renders_a_spec_without_loading_the_frozen_parser(tmp_path: Path) -> None:
    write(tmp_path, "docs/specs/a.md", HEAD + "Text with `code` and ```fence```.\n")
    probe = (
        "import sys\n"
        f"sys.path.insert(0, {str(PACKAGE / 'src')!r})\n"
        "from agent_harness.spec import main\n"
        "code = main(['render', 'docs/specs/a.md'])\n"
        "print(code, 'agent_harness.spec.compat_v084' in sys.modules)\n"
    )

    done = subprocess.run(
        [sys.executable, "-I", "-c", probe],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )

    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines()[-1] == "0 False"


def test_loads_no_module_of_the_current_engine_with_the_frozen_parser(tmp_path: Path) -> None:
    probe = (
        "import sys\n"
        f"sys.path.insert(0, {str(PACKAGE / 'src')!r})\n"
        "import agent_harness.spec.compat_v084\n"
        "print(sorted(m for m in sys.modules if m.startswith('agent_harness.spec.')))\n"
    )

    done = subprocess.run(
        [sys.executable, "-I", "-c", probe],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )

    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines()[-1] == (
        "['agent_harness.spec.compat_v084', 'agent_harness.spec.layout']"
    )
