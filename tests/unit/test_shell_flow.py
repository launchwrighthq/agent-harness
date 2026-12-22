from pathlib import Path

import pytest

from agent_harness.shell_flow import Flow, trace
from agent_harness.shell_place import Place


@pytest.fixture
def root(tmp_path: Path) -> Path:
    (tmp_path / "app").mkdir()
    return tmp_path


def flow(root: Path, text: str) -> Flow:
    return trace(text, Place.start(str(root)))


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("cd app; x", ["app"]),
        ("a && cd app && x", ["app"]),
        ("a && cd app; x", [".", "app"]),
        ("a || cd app; x", [".", "app"]),
        ("cd app || y; x", ["app"]),
        ("cd none; x", [".", "none"]),
        ("cd none && x", ["none"]),
        ("cd none || exit; x", ["none"]),
        ("cd app & x", ["."]),
        ("cd app | x", ["."]),
        ("cd app | y; x", [".", "app"]),
        ("(cd app); x", ["."]),
        ("(cd app; x)", ["app"]),
        ("{ cd app; }; x", ["app"]),
        ("cd app; y {a,b} {}; x", ["app"]),
        ("cd app &> log; x", ["app"]),
        ("if a; then cd app; fi; x", [".", "app"]),
        ("if a; then cd app; else x; fi", [".", "app"]),
        ("for i in 1 2; do cd app; done; x", [".", "app"]),
        ("f() { cd app; }; x", [".", "app"]),
        ("case a in b) cd app ;; esac; x", [".", "app"]),
        ("! cd app && x", ["."]),
        ("y=$(cd app); x", ["."]),
        ("a # cd app; it's\nx", ["."]),
        ("cat <<'EOF'\ncd app\nEOF\nx", ["."]),
        ("while read f; do a; done <<'EOF'\nit's; cd app\nEOF\nx", ["."]),
    ],
)
def test_gives_the_folders_that_a_command_can_run_in(
    text: str, expected: list[str], root: Path
) -> None:
    place = flow(root, text).commands[-1].place

    found = ["." if folder == str(root) else Path(folder).name for folder in place.folders]

    assert sorted(found) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("a | b | x", ["a", "b"]),
        ("a; b | x", ["b"]),
        ("a | wc -l | x", []),
        ("a | grep -c b | x", []),
        ("(a; b) | x", ["a", "b"]),
        ("for i in 1; do a; done | x", ["for", "a"]),
        ("a | while read f; do x; done", ["a"]),
        ("a | b; x", []),
    ],
)
def test_gives_the_commands_that_a_pipe_hands_on(
    text: str, expected: list[str], root: Path
) -> None:
    line = flow(root, text)

    sources = [line.commands[k].step.words[0].text for k in line.commands[-1].sources]

    assert sources == expected


def test_gives_the_commands_whose_output_leaves_the_line(root: Path) -> None:
    line = flow(root, "a | b; c | wc -l")

    assert [line.commands[k].step.words[0].text for k in line.printed] == ["a", "b"]
