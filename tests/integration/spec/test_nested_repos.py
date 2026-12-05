"""The spec commands read and write a spec folder that sits in a nested notes repository."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from agent_harness.spec import store

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "support"))

import notes_repo

git = notes_repo.git
LAUNCHER = Path(__file__).resolve().parents[3] / "bin" / "ah"


def doc(status: str, body: str = "") -> str:
    return f"# T\n\nDate: 2026-01-01\nStatus: {status}\n\n{body}"


def ah(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if k not in ("AH_ROOT", "AH_HANDED_OVER")}
    return subprocess.run(
        [sys.executable, str(LAUNCHER), "spec", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        env={**env, **notes_repo.IDENTITY},
        check=False,
    )


NOTES = {
    "specs/a.md": doc("draft"),
    "specs/b.md": doc("implemented - `b.py` runs it."),
    "plans/p.md": doc("draft", "Builds `private/specs/a.md`.\n"),
}


def test_lists_the_documents_of_a_nested_repository_from_the_main_checkout(
    tmp_path: Path,
) -> None:
    root = notes_repo.make_project(tmp_path, NOTES)

    done = ah(root, "check")

    assert done.returncode == 1
    assert done.stdout == (
        "private/specs/b.md: status implemented is settled, so it belongs in "
        "private/specs/archive/\n"
        "spec check: 1 findings in 3 documents\n"
    )


def test_lists_the_same_documents_from_a_worktree_through_its_link(tmp_path: Path) -> None:
    root = notes_repo.make_project(tmp_path, NOTES)
    tree = notes_repo.add_worktree(root, "wt")

    done = ah(tree, "census", "--json")

    found = json.loads(done.stdout)
    assert done.returncode == 0, done.stderr
    assert found["folders"] == {
        "private/specs": {"draft": 1, "implemented": 1},
        "private/specs/archive": {},
        "private/plans": {"draft": 1},
        "private/plans/archive": {},
    }
    assert found["absent"] == []


def test_reports_a_pointer_of_a_nested_document_that_does_not_resolve(tmp_path: Path) -> None:
    notes = {**NOTES, "plans/p.md": doc("draft", "Builds `private/specs/gone.md`.\n")}
    root = notes_repo.make_project(tmp_path, notes)

    done = ah(root, "check")

    assert "private/plans/p.md: names private/specs/gone.md, which does not exist\n" in done.stdout


def test_names_each_spec_folder_with_no_folder_on_disk_and_exits_0(tmp_path: Path) -> None:
    root = notes_repo.make_project(tmp_path, {}, {"README.md": "A public clone.\n"})
    shutil.rmtree(root / "private")

    checked = ah(root, "check")
    counted = ah(root, "census")

    assert checked.returncode == 0, checked.stdout
    assert checked.stdout == (
        "no spec folder on disk: private/specs\n"
        "no spec folder on disk: private/plans\n"
        "spec check: 0 documents, no finding\n"
    )
    assert counted.stdout == (
        "no spec folder on disk: private/specs\nno spec folder on disk: private/plans\n"
    )


def test_reports_a_spec_folder_on_disk_that_holds_no_document(tmp_path: Path) -> None:
    root = notes_repo.make_project(tmp_path, {"specs/a.md": doc("draft")})
    (root / "private" / "plans").mkdir()

    done = ah(root, "check")

    assert done.returncode == 1
    assert done.stdout == (
        "private/plans: a spec folder with no document\nspec check: 1 findings in 1 documents\n"
    )


def test_archives_a_nested_spec_with_git_of_its_own_repository(tmp_path: Path) -> None:
    root = notes_repo.make_project(tmp_path, NOTES)
    tree = notes_repo.add_worktree(root, "wt")

    done = ah(tree, "restate", "private/specs/a.md", "abandoned - no owner.", "--archive")

    assert done.returncode == 0, done.stderr
    assert "archived private/specs/archive/a.md\n" in done.stdout
    assert "commit the move there" in done.stdout
    staged = git(root / "private", "show", ":specs/archive/a.md")
    assert staged == doc("abandoned - no owner.").rstrip("\n")
    assert git(tree, "status", "--porcelain") == ""


def test_leaves_the_file_unchanged_when_git_refuses_the_move(tmp_path: Path) -> None:
    root = notes_repo.make_project(tmp_path, NOTES)
    draft = root / "private" / "specs" / "new.md"
    draft.write_text(doc("draft"), encoding="utf-8")

    done = ah(root, "restate", "private/specs/new.md", "abandoned - no owner.", "--archive")

    assert done.returncode == 1
    assert "git mv --dry-run new.md archive/new.md failed" in done.stderr
    assert draft.read_text(encoding="utf-8") == doc("draft")
    assert not (root / "private" / "specs" / "archive").exists()


def test_repoints_a_reference_in_the_project_and_in_the_nested_repository(
    tmp_path: Path,
) -> None:
    root = notes_repo.make_project(
        tmp_path, NOTES, {"README.md": "Design: `private/specs/a.md`.\n"}
    )

    done = ah(root, "repoint", "private/specs/a.md", "private/specs/archive/a.md", "--apply")

    assert done.returncode == 0, done.stderr
    assert done.stdout == "repointed README.md\nrepointed private/plans/p.md\n"
    assert "private/specs/archive/a.md" in (root / "private/plans/p.md").read_text()
    assert "private/specs/archive/a.md" in (root / "README.md").read_text()


@pytest.fixture
def no_state_dir(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AGENT_STATE_DIR", raising=False)


@pytest.mark.usefixtures("no_state_dir")
def test_pins_a_nested_spec_to_the_commit_of_its_own_repository(tmp_path: Path) -> None:
    root = notes_repo.make_project(tmp_path, NOTES)
    spec = root / "private" / "specs" / "a.md"
    head = git(root / "private", "rev-parse", "HEAD")

    pin = store.spec_pin(spec, root)

    assert pin == {
        "spec_repo": str(root / "private"),
        "spec_path": "specs/a.md",
        "spec_commit": head,
    }
    assert store.spec_pin(root / ".gitignore", root) == {}
    assert not store.spec_moved(pin)


@pytest.mark.usefixtures("no_state_dir")
def test_reads_a_newer_commit_of_the_nested_spec_as_a_moved_spec(tmp_path: Path) -> None:
    root = notes_repo.make_project(tmp_path, NOTES)
    pin = store.spec_pin(root / "private" / "specs" / "a.md", root)
    notes_repo.commit_all(root / "private", {"specs/b.md": doc("draft")})
    other = store.spec_moved(pin)
    notes_repo.commit_all(root / "private", {"specs/a.md": doc("in-progress")})

    assert not other
    assert store.spec_moved(pin)
    assert not store.spec_moved({"stem": "a", "head": "x"})


def test_reads_the_outer_project_config_from_inside_the_nested_repository(
    tmp_path: Path,
) -> None:
    root = notes_repo.make_project(tmp_path, NOTES)

    done = ah(root / "private" / "specs", "check")

    assert (done.returncode, done.stdout) == (1, ah(root, "check").stdout)
    assert "spec check: 1 findings in 3 documents" in done.stdout


def test_lists_a_spec_folder_that_is_the_top_of_the_nested_repository(tmp_path: Path) -> None:
    config = notes_repo.CONFIG.replace('["private/specs", "private/plans"]', '["private"]')
    notes = {"a.md": doc("draft"), "b.md": doc("implemented - `b.py` runs it.")}
    root = notes_repo.make_project(tmp_path, notes, {".agents/harness.toml": config})

    done = ah(root, "check")

    assert done.returncode == 1
    assert "private/b.md: status implemented is settled" in done.stdout
    assert "spec check: 1 findings in 2 documents" in done.stdout
