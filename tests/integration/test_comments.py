"""`ah comments` and `comment_findings` over the files of a git checkout."""

import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

from agent_harness import HarnessError, comments, config

Ah = Callable[..., subprocess.CompletedProcess[str]]

IDENTITY = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
BUDGET = comments.budget_of(config.Config(Path("."), {}, None))


TF_CAPS = """\
[harness.comments.overrides."**/*.tf"]
maxBlock = 1
longBlock = 1
minLines = 0
maxLineLength = 100
"""


def ts_file(block: int, code: int, name: str = "v") -> str:
    """A TS file with one comment block of `block` lines and `code` code lines."""
    lines = ["/**", *(f" * {name} line {i}" for i in range(block - 2)), " */"]
    lines += [f"export const {name}{i} = {i};" for i in range(code)]
    return "\n".join([*lines, ""])


def git(root: Path, *args: str) -> None:
    subprocess.run([*IDENTITY, "-C", str(root), *args], check=True)


def write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def commit(root: Path, message: str) -> None:
    subprocess.run(["git", "-C", str(root), "add", "."], check=True)
    subprocess.run(
        [*IDENTITY, "-C", str(root), "commit", "-q", "--allow-empty", "-m", message],
        check=True,
    )


@pytest.fixture
def main_repo(repo: Path) -> Path:
    subprocess.run(["git", "-C", str(repo), "symbolic-ref", "HEAD", "refs/heads/main"], check=True)
    return repo


def test_holds_a_new_file_to_the_tight_cap_and_an_old_file_to_the_long_one(
    main_repo: Path,
) -> None:
    write(main_repo, "src/old.mts", ts_file(20, 10))
    commit(main_repo, "base")
    write(main_repo, "src/new.mts", ts_file(13, 10))
    write(main_repo, "src/tests/skipped.mts", ts_file(40, 10))

    found = comments.comment_findings(main_repo, BUDGET, "main")

    assert found == [f"src/new.mts has a 13-line comment block, cap {BUDGET['maxBlock']}"]


def test_limits_the_comment_share_of_a_new_file_with_enough_code_lines(main_repo: Path) -> None:
    commit(main_repo, "base")
    # Six blocks of 10 lines and one of 3, apart; 6 separator lines and 60 code lines.
    blocks = "".join(f"{ts_file(10, 0)}const gap = 0;\n" for _ in range(6))
    write(main_repo, "src/chatty.mts", f"{blocks}{ts_file(3, 60)}")
    lines = 6 * 10 + 3
    share = comments.percent(lines / (lines + 6 + 60))

    found = comments.comment_findings(main_repo, BUDGET, "main", ["src"])

    assert found == [f"src/chatty.mts is {share}% comments, cap {comments.percent(0.35)}%"]


def test_keeps_the_caps_of_the_old_path_for_a_staged_rename_and_not_for_a_new_file(
    main_repo: Path,
) -> None:
    write(main_repo, "src/old.mts", ts_file(20, 10))
    commit(main_repo, "base")
    git(main_repo, "mv", "src/old.mts", "src/moved.mts")
    write(main_repo, "src/fresh.mts", ts_file(20, 10, name="fresh"))

    found = comments.comment_findings(main_repo, BUDGET, "main")

    assert found == [f"src/fresh.mts has a 20-line comment block, cap {BUDGET['maxBlock']}"]


def test_keeps_the_caps_of_the_old_path_for_a_rename_committed_on_a_branch(
    main_repo: Path, ah: Ah
) -> None:
    write(main_repo, "src/old.mts", ts_file(20, 10))
    commit(main_repo, "base")
    git(main_repo, "switch", "-q", "-c", "feature")
    (main_repo / "lib").mkdir()
    git(main_repo, "mv", "src/old.mts", "lib/moved.mts")
    commit(main_repo, "move")

    done = ah("comments")

    assert (done.returncode, done.stdout) == (
        0,
        "ah comments: every file is within the comment budget\n",
    )


def test_finds_an_edited_rename_on_a_branch_over_the_rename_limit_of_git(main_repo: Path) -> None:
    for name in ("a", "b", "c", "d"):
        write(main_repo, f"src/{name}.mts", ts_file(20, 10, name=name))
    commit(main_repo, "base")
    git(main_repo, "switch", "-q", "-c", "feature")
    git(main_repo, "config", "diff.renameLimit", "1")
    for name in ("a", "b", "c", "d"):
        git(main_repo, "mv", f"src/{name}.mts", f"src/moved-{name}.mts")
        write(main_repo, f"src/moved-{name}.mts", ts_file(20, 10, name=name) + "export {};\n")
    commit(main_repo, "move and edit")

    assert comments.comment_findings(main_repo, BUDGET, "main") == []


def test_measures_terraform_with_the_caps_of_its_override(main_repo: Path, ah: Ah) -> None:
    write(main_repo, ".agents/harness.toml", TF_CAPS)
    commit(main_repo, "base")
    wide = "# " + "x" * 101
    write(main_repo, "infra/main.tf", f'# one\n# two\nlocals {{}}\n{wide}\nvariable "a" {{}}\n')
    write(main_repo, "infra/ok.tf", '# one value\nvariable "a" {}\n')

    done = ah("comments")

    assert (done.returncode, done.stdout.splitlines()[:-1]) == (
        1,
        [
            "infra/main.tf has a 2-line comment block, cap 1",
            "infra/main.tf:4 has a 103-character comment line, cap 100",
        ],
    )


CONFIG_CAPS = """\
[harness.comments.overrides."**/.env*.example"]
headBlock = 3
maxBlock = 2
longBlock = 2
minLines = 0
maxLineLength = 100

[harness.comments.overrides."**/*.yml"]
maxBlock = 3
longBlock = 3
minLines = 0
maxLineLength = 100
"""


def test_measures_a_config_file_only_under_the_override_that_names_it(
    main_repo: Path, ah: Ah
) -> None:
    write(main_repo, ".agents/harness.toml", CONFIG_CAPS)
    commit(main_repo, "base")
    head = "# Keys of the app.\n#\n# One block per area.\n# One key per line.\n"
    write(main_repo, ".env.example", f"{head}\n# App\n# The public URL.\n# Unit: none.\nAPP_URL=\n")
    wide = "# " + "x" * 101
    write(main_repo, ".github/workflows/build.yml", f"# Builds the app.\nname: build\n{wide}\n")
    write(main_repo, "deploy/Dockerfile", "# note\n" * 30 + "FROM scratch\n")

    done = ah("comments")

    assert (done.returncode, done.stdout.splitlines()[:-1]) == (
        1,
        [
            ".env.example has a 4-line opening comment block, cap 3",
            ".env.example has a 3-line comment block, cap 2",
            ".github/workflows/build.yml:3 has a 103-character comment line, cap 100",
        ],
    )


def test_refuses_a_path_outside_the_checkout(main_repo: Path) -> None:
    with pytest.raises(HarnessError, match="is outside the checkout"):
        comments.comment_findings(main_repo, BUDGET, "main", ["/"])


def test_prints_each_finding_and_exits_1_and_exits_0_within_the_budget(
    main_repo: Path, ah: Ah
) -> None:
    commit(main_repo, "base")
    write(main_repo, "a.mts", ts_file(26, 1))

    red = ah("comments")
    write(main_repo, "a.mts", ts_file(5, 20))
    green = ah("comments")

    assert (red.returncode, red.stdout.splitlines()[0]) == (
        1,
        f"a.mts has a 26-line comment block, cap {BUDGET['maxBlock']}",
    )
    assert (green.returncode, green.stdout) == (
        0,
        "ah comments: every file is within the comment budget\n",
    )


def test_reads_the_caps_from_the_config(main_repo: Path, ah: Ah) -> None:
    write(main_repo, ".agents/harness.toml", "[harness]\ncomments.maxBlock = 30\n")
    commit(main_repo, "base")
    write(main_repo, "a.mts", ts_file(26, 1))

    assert ah("comments").returncode == 0


TOML_CAPS = """\
[harness.comments.overrides."**/*.toml"]
maxBlock = 1
minLines = 0
"""


def test_refuses_two_comment_lines_in_a_row_under_a_toml_override_of_one_line(
    main_repo: Path, ah: Ah
) -> None:
    write(main_repo, ".agents/harness.toml", TOML_CAPS)
    commit(main_repo, "base")
    write(main_repo, "stacked.toml", "# The name.\n# It is public.\nname = 1\n")
    write(main_repo, "spaced.toml", "# The name.\nname = 1\n# The port.\nport = 2\n")
    write(main_repo, ".gitignore", "# a\n# b\ndist/\n")

    done = ah("comments")

    assert (done.returncode, done.stdout.splitlines()[:-1]) == (
        1,
        ["stacked.toml has a 2-line comment block, cap 1"],
    )
