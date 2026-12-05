"""A project whose spec folders sit in a nested notes repository that the project ignores.

The project keeps `private/` out of git, and `private/` is a git repository of its own. A
worktree of the project reaches the notes through a link at `private`.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

CONFIG = (
    '[harness]\nbaseBranch = "trunk"\n\n'
    '[harness.workspace]\nrepos = ["../*", "private"]\n\n'
    '[specs]\ndirs = ["private/specs", "private/plans"]\n'
)
IDENTITY = {
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@example.com",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@example.com",
}


def git(root: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        env={**os.environ, **IDENTITY},
        check=True,
    )
    return done.stdout.strip()


def write(root: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")


def commit_all(root: Path, files: dict[str, str]) -> None:
    write(root, files)
    if files:
        git(root, "add", "--", *files)
    git(root, "commit", "--quiet", "--allow-empty", "-m", "init")


def make_project(
    tmp_path: Path, notes: dict[str, str], files: dict[str, str] | None = None
) -> Path:
    """The project at `<tmp_path>/project` with `files`, and the notes repository at
    `private/` with `notes`, both committed."""
    root = Path(os.path.realpath(tmp_path)) / "project"
    root.mkdir()
    git(root, "init", "--quiet", "--initial-branch=trunk")
    # `/private` with no slash, so the link of a worktree is ignored too.
    ignore = "/private\n/.claude/worktrees/\n"
    project_files = {".agents/harness.toml": CONFIG, ".gitignore": ignore, **(files or {})}
    commit_all(root, project_files)
    private = root / "private"
    private.mkdir()
    git(private, "init", "--quiet", "--initial-branch=notes")
    commit_all(private, notes)
    return root


def add_worktree(root: Path, name: str) -> Path:
    """A worktree of the project with the link `private` to the notes of the main checkout."""
    tree = root / ".claude" / "worktrees" / name
    git(root, "worktree", "add", "--quiet", "-b", name, str(tree))
    (tree / "private").symlink_to(root / "private", target_is_directory=True)
    return tree
