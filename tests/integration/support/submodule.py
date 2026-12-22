"""A submodule for a test checkout."""

import subprocess
from pathlib import Path

IDENTITY = ("-c", "user.name=t", "-c", "user.email=t@example.com")


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(cwd), *IDENTITY, *args], capture_output=True, check=True)


def add(checkout: Path, tmp_path: Path) -> Path:
    """Commit the submodule `mod`, with one file `f.txt`, in `checkout`. Returns its folder."""
    source = tmp_path / "mod-source"
    source.mkdir()
    _git(source, "init", "--quiet", "--initial-branch=main")
    (source / "f.txt").write_text("one\n", encoding="utf-8")
    _git(source, "add", "f.txt")
    _git(source, "commit", "--quiet", "-m", "add f.txt")
    local = ("-c", "protocol.file.allow=always")
    _git(checkout, *local, "submodule", "--quiet", "add", str(source), "mod")
    _git(checkout, "commit", "--quiet", "-m", "add mod")
    return checkout / "mod"
