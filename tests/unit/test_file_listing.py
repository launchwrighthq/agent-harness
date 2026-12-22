import os
import re
import shlex
from pathlib import Path

import pytest

from agent_harness import file_listing, find_expression
from agent_harness.file_listing import Disk

SUSPECTS = re.compile(r"\.env.*|.+\.pem")


def disk(limit: int = file_listing.LIMIT) -> Disk:
    return Disk(
        lambda path: SUSPECTS.fullmatch(os.path.basename(path)) is not None, SUSPECTS, limit
    )


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    for name in ("a.md", "src/b.ts", "src/deep/box.pem", "cache/old.pem", ".hidden/.env"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("x\n", encoding="utf-8")
    (tmp_path / "links").mkdir()
    (tmp_path / "links" / "notes").symlink_to(tmp_path / "src/deep/box.pem")
    (tmp_path / "folder.pem").mkdir()
    return tmp_path


def find(tree: Path, line: str) -> str | None:
    found = disk().find(find_expression.parse(shlex.split(line)), str(tree))
    return None if found is None else os.path.relpath(found, tree)


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("src -type f", "src/deep/box.pem"),
        ("src/deep/box.pem", "src/deep/box.pem"),
        ("src -maxdepth 1 -type f", None),
        ("src -name '*.ts'", None),
        ("src ! -name '*.pem'", None),
        ("src -not -not -name '*.pem'", "src/deep/box.pem"),
        ("src -path '*/deep/*'", "src/deep/box.pem"),
        ("src -path '*/deep' -prune -o -type f -print", None),
        ("src -path '*/deep' -prune -o -type f", None),
        ("src -mtime -1 -path '*/deep' -prune -o -type f -print", "src/deep/box.pem"),
        ("src ( -name '*.ts' -o -name 'b*' ) -print", "src/deep/box.pem"),
        ("src ( -name '*.ts' -o -name 'b*' ) -name '*.ts' -print", None),
        ("src -name 'b*' -exec cat {} +", "src/deep/box.pem"),
        ("src -type d", None),
        ("src -mtime -1", "src/deep/box.pem"),
        ("src -iname 'BOX.*'", "src/deep/box.pem"),
        ("links -type f", None),
        ("links -type l", "links/notes"),
        ("-L links -type f", "links/notes"),
        ("src -mindepth 3 -type f", None),
        ("cache src/deep -name 'b*' , -name 'x*'", None),
    ],
)
def test_finds_the_credential_file_that_find_selects(
    line: str, expected: str | None, tree: Path
) -> None:
    assert find(tree, line) == expected


@pytest.mark.parametrize(
    ("pattern", "dots", "expected"),
    [
        ("src/deep/*", False, "src/deep/box.pem"),
        ("src/*/b*", False, "src/deep/box.pem"),
        ("src/**", False, "src/deep/box.pem"),
        ("**/b*", False, "src/deep/box.pem"),
        ("*", True, None),
        ("links/*", False, "links/notes"),
        (".hidden/*", False, None),
        (".hidden/*", True, ".hidden/.env"),
        (".h*/.*", False, ".hidden/.env"),
        ("missing/*", False, None),
    ],
)
def test_finds_the_credential_file_that_a_glob_matches(
    pattern: str, dots: bool, expected: str | None, tree: Path
) -> None:
    found = disk().glob(str(tree / pattern), dots)

    assert (None if found is None else os.path.relpath(found, tree)) == expected


def test_passes_a_link_into_a_folder_that_it_cannot_open(tree: Path) -> None:
    (tree / "closed" / "inner").mkdir(parents=True)
    (tree / "links" / "inner").symlink_to(tree / "closed" / "inner")
    (tree / "closed").chmod(0)
    try:
        assert disk().glob(f"{tree}/links/i*/*.pem", dots=False) is None
        assert find(tree, "-L links -name 'x*'") is None
    finally:
        (tree / "closed").chmod(0o755)


def test_reads_no_more_entries_than_its_limit(tmp_path: Path) -> None:
    for k in range(12):
        (tmp_path / f"{k}.md").touch()
    whole, short = disk(limit=12), disk(limit=11)

    assert whole.listed(str(tmp_path), dots=True, deep=True) is None
    assert short.listed(str(tmp_path), dots=True, deep=True) is None

    assert (whole.read, whole.full) == (12, False)
    assert (short.read, short.full) == (11, True)


def test_looks_in_the_nearest_folders_first(tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    for k in range(20):
        (tmp_path / "a" / f"{k}.md").touch()
    (tmp_path / "z.pem").touch()
    short = disk(limit=5)

    assert short.listed(str(tmp_path), dots=True, deep=True) == str(tmp_path / "z.pem")


def test_lists_each_folder_once(tmp_path: Path) -> None:
    (tmp_path / "a.md").touch()
    seen = disk()

    seen.glob(f"{tmp_path}/**/*", True)
    seen.glob(f"{tmp_path}/*", True)

    assert [name for name in seen.folders if name.startswith(str(tmp_path))] == [str(tmp_path)]


def test_passes_a_link_that_the_user_cannot_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "cwd").symlink_to(tmp_path)

    def refuse(path: str, *, dir_fd: int | None = None) -> str:
        raise PermissionError(13, "Permission denied", path)

    monkeypatch.setattr(os, "readlink", refuse)

    assert disk().listed(str(tmp_path), dots=True, deep=False) is None
