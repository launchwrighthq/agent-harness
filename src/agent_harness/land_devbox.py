"""`ah land-devbox`: what the devbox record of a gate says, for `lw-land`.

`devbox result --json` prints the newest record of the branch. It is the record of this gate only
when it names the commit that the gate ran on and is no older than the start of the gate. A gate
that is not devbox has no such record, and neither has a client without the `flaky` command an
answer here: both exit 3, and the land command then keeps its own rerun and flaky log.
"""

from __future__ import annotations

import json
import re
import shlex
import shutil
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from agent_harness import HarnessError
from agent_harness.config import find_root
from agent_harness.land_results import NO_RECORD, checks

STEPS_FILE = Path(".devbox") / "steps"
PACKAGE_BINS = (Path("node_modules/.bin/devbox"), Path(".venv/bin/devbox"))

# The exit code for a gate without a devbox record, or with a client that has no `flaky` command.
NOT_DEVBOX_EXIT = 3

USAGE = """usage: ah land-devbox runner-steps <since> <gate command> <log>
       ah land-devbox flaky <since> <gate command>

runner-steps  exits 0 when every failed step of the gate log is a runner step with retry=1, else 1
flaky         prints `<step> <file>` for each flaky file of the run of the gate

<since> is the start of the gate in epoch seconds. Both exit 3 when the newest devbox record is not
the record of this gate, or when the devbox client has no `flaky` command."""


def _run(command: Sequence[str], root: Path) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(command, cwd=root, capture_output=True, text=True, check=False)
    except OSError as error:
        raise HarnessError(f"cannot run {command[0]}: {error}") from error


def client(gate_command: str, root: Path) -> str | None:
    """The devbox that the gate command names, else the one of the project, else of `PATH`."""
    try:
        words = shlex.split(gate_command)
    except ValueError:
        words = []
    named = [Path(word) for word in words if Path(word).name == "devbox" and "/" in word]
    for path in (*named, *PACKAGE_BINS):
        if (root / path).is_file():
            return str(root / path)
    return shutil.which("devbox")


def gate_run(devbox: str, root: Path, since: int) -> str | None:
    """The run id of the gate that started at `since` on the commit of `root`."""
    result = _run([devbox, "result", "--json"], root)
    if result.returncode != 0:
        return None
    try:
        record: Any = json.loads(result.stdout)
    except json.JSONDecodeError:
        return None
    if not isinstance(record, dict):
        return None
    run, at = record.get("run"), record.get("at")
    if not isinstance(run, str) or not isinstance(at, int) or at < since:
        return None
    head = _run(["git", "rev-parse", "HEAD"], root)
    return run if head.returncode == 0 and record.get("commit") == head.stdout.strip() else None


def flaky(devbox: str, root: Path, run: str) -> list[str] | None:
    """One `<step> <file>` per flaky file of a run, or None for a client without the command."""
    result = _run([devbox, "flaky", "--run", run, "--json"], root)
    if result.returncode == 0:
        try:
            files: Any = json.loads(result.stdout)["files"]
            return [f"{file['step']} {file['path']}" for file in files]
        except (json.JSONDecodeError, KeyError, TypeError) as error:
            raise HarnessError(f"devbox flaky --run {run} printed no file list: {error}") from error
    if "unknown command" in result.stderr:
        return None
    raise HarnessError(
        f"devbox flaky --run {run} failed (exit {result.returncode}): {result.stderr.strip()}"
    )


def retried_steps(steps_file: str, names: Sequence[str]) -> set[str]:
    """The steps of `names` that a line of `.devbox/steps` gives a `runner=` and `retry=1`.

    A line with `each=` names one step per folder, with `{name}` in the place of the folder name.
    A line that spells the whole name wins over such a pattern.
    """
    exact: dict[str, bool] = {}
    patterns: list[tuple[re.Pattern[str], bool]] = []
    for line in steps_file.splitlines():
        words = re.split(r"\s--\s", line, maxsplit=1)[0].split()
        if not words or words[0].startswith("#"):
            continue
        retried = "retry=1" in words[1:] and any(word.startswith("runner=") for word in words[1:])
        if "{name}" in words[0]:
            pattern = "[^/]+".join(re.escape(part) for part in words[0].split("{name}"))
            patterns.append((re.compile(pattern), retried))
        else:
            exact[words[0]] = retried

    def is_retried(name: str) -> bool:
        if name in exact:
            return exact[name]
        found = [retried for pattern, retried in patterns if pattern.fullmatch(name)]
        return bool(found) and all(found)

    return {name for name in names if is_retried(name)}


def only_retried_steps(log: str, steps_file: str) -> bool:
    """Whether the gate log names failed steps, and each one is a runner step with `retry=1`."""
    record = checks(log)
    if record is NO_RECORD:
        return False
    failed = [step for step, check in record.items() if check.get("code") != 0]
    return bool(failed) and retried_steps(steps_file, failed) == set(failed)


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError as error:
        raise HarnessError(f"cannot read {path}: {error}") from error


def main(argv: list[str]) -> int:
    if argv in (["-h"], ["--help"]):
        print(USAGE)
        return 0
    if (
        not argv
        or len(argv) != {"runner-steps": 4, "flaky": 3}.get(argv[0])
        or not re.fullmatch(r"[0-9]+", argv[1])
    ):
        print(USAGE, file=sys.stderr)
        return 2
    mode, since, gate_command = argv[0], int(argv[1]), argv[2]
    root = find_root()
    devbox = client(gate_command, root)
    if devbox is None or not (root / STEPS_FILE).is_file():
        return NOT_DEVBOX_EXIT
    run = gate_run(devbox, root, since)
    files = None if run is None else flaky(devbox, root, run)
    if files is None:
        return NOT_DEVBOX_EXIT
    if mode == "flaky":
        for file in files:
            print(file)
        return 0
    return 0 if only_retried_steps(_read(Path(argv[3])), _read(root / STEPS_FILE)) else 1
