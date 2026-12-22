import json
from pathlib import Path

import pytest

from agent_harness import land_devbox

STEPS = """# a comment with runner=vitest -- text
lint -- npm run lint
unit   runner=vitest retry=1 dir=app/ -- npx vitest run
echo -- echo runner=vitest
test:{name}  each=mods/*/ runner=pytest retry=1 -- pytest
slow runner=pytest -- pytest slow
check:{name} each=mods/*/ -- tsc
test:docs -- sh docs.sh
"""


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("unit", True),
        ("lint", False),
        ("slow", False),
        ("echo", False),
        ("test:a", True),
        ("check:a", False),
        ("test:docs", False),
        ("gone", False),
    ],
)
def test_takes_a_step_as_retried_by_its_line_in_the_steps_file(name: str, expected: bool) -> None:
    assert land_devbox.retried_steps(STEPS, [name]) == ({name} if expected else set())


def log_of(*steps: str) -> str:
    checks = {s: {"code": 1, "attributable": False, "failedFiles": []} for s in steps}
    return f"verify: failures {json.dumps(checks)}\n"


@pytest.mark.parametrize(
    ("log", "expected"),
    [
        (log_of("unit", "test:a"), True),
        (log_of("unit", "lint"), False),
        (log_of(), False),
        ("devbox: red\n", False),
    ],
)
def test_reads_whether_each_failed_step_of_a_log_is_retried(log: str, expected: bool) -> None:
    assert land_devbox.only_retried_steps(log, STEPS) is expected


def test_takes_the_client_that_the_gate_command_names_before_the_package_one(
    tmp_path: Path,
) -> None:
    for rel in ("tools/devbox", "node_modules/.bin/devbox"):
        (tmp_path / rel).parent.mkdir(parents=True)
        (tmp_path / rel).touch()

    assert land_devbox.client("CI=1 tools/devbox verify", tmp_path) == str(
        tmp_path / "tools/devbox"
    )
    assert land_devbox.client("npm run gate", tmp_path) == str(
        tmp_path / "node_modules/.bin/devbox"
    )


@pytest.mark.parametrize(
    "argv", [[], ["flaky"], ["flaky", "soon", "make"], ["runner-steps", "1", "make"], ["x", "1"]]
)
def test_refuses_other_arguments_with_the_usage(
    capsys: pytest.CaptureFixture[str], argv: list[str]
) -> None:
    assert land_devbox.main(argv) == 2
    assert capsys.readouterr().err.startswith("usage: ah land-devbox runner-steps")
