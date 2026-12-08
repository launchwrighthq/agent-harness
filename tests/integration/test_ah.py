import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

LAUNCHER = Path(__file__).resolve().parents[2] / "bin" / "ah"

# A stand-in project engine: it prints which engine ran, its arguments and the guard.
PROJECT_ENGINE = """#!/usr/bin/env python3
import json, os, sys
print(json.dumps({"engine": "project", "argv": sys.argv[1:],
                  "guard": os.environ.get("AH_HANDED_OVER")}))
"""


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    subprocess.run(["git", "init", "--quiet", str(root)], check=True)
    return root


def install_project_engine(repo: Path) -> None:
    engine = repo / ".claude" / "agent-harness" / "bin" / "ah"
    engine.parent.mkdir(parents=True)
    engine.write_text(PROJECT_ENGINE, encoding="utf-8")


def run_ah(cwd: Path, *args: str, guard: bool = False) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if k != "AH_HANDED_OVER"}
    if guard:
        env["AH_HANDED_OVER"] = "1"
    return subprocess.run(
        [sys.executable, str(LAUNCHER), *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_hands_over_to_the_project_engine_of_the_repository(repo: Path) -> None:
    install_project_engine(repo)

    done = run_ah(repo, "config", "get", "specs.out")

    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == {
        "engine": "project",
        "argv": ["config", "get", "specs.out"],
        "guard": "1",
    }


def test_runs_its_own_engine_for_install_inside_a_project_install(repo: Path) -> None:
    install_project_engine(repo)

    done = run_ah(repo, "install", "--help")

    assert done.returncode == 0, done.stderr
    assert done.stdout.startswith("usage: ah install")


def test_runs_its_own_engine_in_a_repository_without_a_project_install(repo: Path) -> None:
    done = run_ah(repo, "config", "get", "specs.out")

    assert done.returncode == 0, done.stderr
    assert done.stdout == "dist\n"


def test_prints_a_key_of_the_comment_budget_that_its_module_registers(repo: Path) -> None:
    done = run_ah(repo, "config", "get", "harness.comments.overrides")

    assert (done.returncode, done.stdout) == (0, "{}\n"), done.stderr


def test_runs_its_own_engine_when_the_guard_is_set(repo: Path) -> None:
    install_project_engine(repo)

    done = run_ah(repo, "config", "get", "specs.out", guard=True)

    assert done.returncode == 0, done.stderr
    assert done.stdout == "dist\n"


def test_reads_the_config_of_the_repository_it_runs_in(repo: Path) -> None:
    (repo / ".agents").mkdir()
    (repo / ".agents" / "harness.toml").write_text('[harness]\nbaseBranch = "release"\n')
    (repo / "sub").mkdir()

    done = run_ah(repo / "sub", "config", "get", "harness.baseBranch")

    assert done.returncode == 0, done.stderr
    assert done.stdout == "release\n"


RULE_MANIFEST = """\
[[rule]]
id = "operator-report"
summary = "Report"
file = "rules/operator-report.md"

[[rule]]
id = "scoped"
summary = "Scoped by the manifest"
file = "rules/scoped.md"
paths = ["docs/**"]

[[rule]]
id = "front"
summary = "Scoped by its front matter"
file = "rules/front.md"

[[rule]]
id = "plain"
summary = "Plain"
file = "rules/plain.md"
"""

RULES = {
    "harness.toml": RULE_MANIFEST,
    "rules/operator-report.md": "# Report\n",
    "rules/scoped.md": "# Scoped\n",
    "rules/front.md": '---\npaths:\n  - "x/**"\n---\n# Front\n',
    "rules/plain.md": "# Plain\n",
}

GIT_ENV = {
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@example.com",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@example.com",
}


def tag_rules(repo: Path, tag: str) -> None:
    """Write the rule package into `repo`, commit it and tag the commit `tag`."""
    for rel, text in RULES.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text)
    for args in (["add", "."], ["commit", "-q", "-m", "rules"], ["tag", tag]):
        subprocess.run(["git", "-C", str(repo), *args], env={**os.environ, **GIT_ENV}, check=True)


def grow(path: Path, size: int) -> None:
    path.write_text(path.read_text() + "x" * (size - 1) + "\n")


def test_prints_the_byte_change_of_each_always_loaded_rule_against_a_ref(repo: Path) -> None:
    tag_rules(repo, "v1")
    grow(repo / "rules/operator-report.md", 536)
    grow(repo / "rules/scoped.md", 100)
    grow(repo / "rules/front.md", 100)

    done = run_ah(repo, "rules", "--diff", "v1")

    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines() == [
        "operator-report.md +536 bytes",
        "always-loaded rules: +536 bytes against v1",
    ]


def test_prints_a_smaller_rule_with_a_minus_sign_and_no_change_as_zero(repo: Path) -> None:
    tag_rules(repo, "v1")
    unchanged = run_ah(repo, "rules", "--diff", "v1")
    (repo / "rules/plain.md").write_text("# P\n")

    done = run_ah(repo, "rules", "--diff", "v1")

    assert unchanged.stdout.splitlines() == ["always-loaded rules: +0 bytes against v1"]
    assert done.stdout.splitlines() == [
        "plain.md -4 bytes",
        "always-loaded rules: -4 bytes against v1",
    ]


def test_exits_two_and_names_a_ref_that_git_does_not_know(repo: Path) -> None:
    done = run_ah(repo, "rules", "--diff", "v9.9.9")

    assert done.returncode == 2
    assert done.stderr.startswith("ah rules: git knows no ref v9.9.9 in ")
