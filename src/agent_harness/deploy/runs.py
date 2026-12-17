"""The run records of `[deploy] runsCommand`, such as `lw deploy runs`, beside the CI runs.

The command gets `--json` and prints a JSON array of run records, live and finished. A record
with `ci.runId` belongs to that GitHub run: the record gives the steps and the verdict, and the
GitHub run gives the rest. A record with no CI run prints as a workstation run with its host.
A command that fails gives one problem line, and the rest of the report still prints.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from agent_harness import HarnessError
from agent_harness.deploy.github import Run, moment
from agent_harness.deploy.records import Entry
from agent_harness.deploy.serving import Execute

# Seconds that the runs command may take. The git store lists and fetches refs on origin.
RUNS_TIMEOUT = 60

VERDICTS = frozenset({"running", "ok", "failed", "lost"})

# Step states of a finished step that changed nothing.
UNCHANGED = frozenset({"unchanged", "skipped"})

EXAMPLE = '["npx", "--no-install", "lw", "deploy", "runs"]'


@dataclass(frozen=True)
class RunStep:
    """One step of a run record. `seconds` is None for a step that has not ended.

    `progress` is the text of the latest milestone of the step. A record of an older framework
    has no `title` and no `progress`.
    """

    name: str
    state: str
    seconds: int | None
    summary: str = ""
    error: str = ""
    title: str = ""
    progress: str = ""

    def label(self) -> str:
        """The step name, then its title in parentheses when the title says more."""
        return f"{self.name} ({self.title})" if self.title not in ("", self.name) else self.name

    def milestone(self) -> str:
        """`: <milestone>`, or nothing for a step that reported none."""
        return f": {self.progress}" if self.progress else ""


@dataclass(frozen=True)
class LiveRun:
    """One run record. `verdict` is `running`, `ok`, `failed` or `lost`."""

    run: str
    environment: str
    commit: str
    host: str
    apply: bool
    verdict: str
    started: datetime | None
    heartbeat: datetime | None
    finished: datetime | None
    steps: tuple[RunStep, ...]
    ci_run: str = ""
    url: str = ""

    def current_step(self) -> RunStep | None:
        """The step that runs, else the next queued one, else the last one."""
        for state in ("running", "queued"):
            found = next((s for s in self.steps if s.state == state), None)
            if found is not None:
                return found
        return self.steps[-1] if self.steps else None

    def phrase(self) -> str:
        """The verdict in the words of a CI run, with the latest milestone of its step."""
        step = self.current_step()
        if self.verdict == "running":
            where = f"{step.label()}{step.milestone()}" if step else "the start"
            return f"running at {where}"
        if self.verdict == "lost":
            beat = self.heartbeat or self.started
            when = beat.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S UTC") if beat else "none"
            where = f"{step.name}{step.milestone()}" if step else "the start"
            return f"lost at {where}, last heartbeat {when}"
        if self.verdict == "failed":
            return self._failed()
        if not self.apply:
            return "planned"
        if self.steps and all(s.state in UNCHANGED for s in self.steps):
            return "nothing to deploy"
        return "deployed"

    def _failed(self) -> str:
        """`failed at <step> after "<milestone>": <error>`. A record of an older framework, with
        no title and no milestone on any step, keeps `failed at <step>` and gives its error as
        a note only."""
        step = next((s for s in self.steps if s.state == "failed"), None)
        if step is None:
            return "failed, no step says where"
        if not any(s.title or s.progress for s in self.steps):
            return f"failed at {step.name}"
        after = f' after "{step.progress}"' if step.progress else ""
        error = _first(step.error)
        return f"failed at {step.name}{after}" + (f": {error}" if error else "")

    def notes(self) -> list[dict[str, str]]:
        """The summary and the error of each step that gives one, in step order."""
        out: list[dict[str, str]] = []
        for step in self.steps:
            for text in (step.summary, step.error):
                if text:
                    out.append({"job": step.name, "text": text})
        return out


def runs_command(section: Mapping[str, Any]) -> list[str]:
    """The argument list of `deploy.runsCommand`. Empty means no runs command."""
    value = section.get("runsCommand")
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        raise HarnessError(f"deploy.runsCommand must be a list of strings, for example {EXAMPLE}")
    return list(value)


def read_live(command: Sequence[str], root: Path, run: Execute) -> tuple[list[LiveRun], list[str]]:
    """The records that `command --json` prints in `root`, and a problem line when it fails."""
    if not command:
        return [], []
    argv = [*command, "--json"]
    shown = f"the runs command `{' '.join(argv)}`"
    try:
        done = run(argv, root, RUNS_TIMEOUT)
    except HarnessError as error:
        return [], [f"{shown} did not run: {error}"]
    if done.code != 0:
        return [], [f"{shown} exited {done.code}: {_first(done.err) or _first(done.out)}"]
    try:
        return parse_live(json.loads(done.out)), []
    except json.JSONDecodeError as error:
        return [], [f"{shown} did not print JSON: {error}"]
    except HarnessError as error:
        return [], [f"{shown} printed a bad record: {error}"]


def _first(text: str) -> str:
    return next((line.strip() for line in text.splitlines() if line.strip()), "")


def parse_live(payload: object) -> list[LiveRun]:
    """The records of a JSON array. A record without a run id or not an object is an error."""
    if not isinstance(payload, list):
        raise HarnessError("the output is not a JSON array")
    out: list[LiveRun] = []
    for index, row in enumerate(payload):
        if not isinstance(row, Mapping) or not isinstance(row.get("run"), str):
            raise HarnessError(f"record {index} is not an object with a run id")
        out.append(_live(row))
    return out


def _live(row: Mapping[str, Any]) -> LiveRun:
    found_ci = row.get("ci")
    ci: Mapping[str, Any] = found_ci if isinstance(found_ci, Mapping) else {}
    verdict = row.get("verdict")
    if verdict not in VERDICTS:
        verdict = row.get("result") if row.get("result") in VERDICTS else "running"
    found_steps = row.get("steps")
    steps: list[Any] = found_steps if isinstance(found_steps, list) else []
    return LiveRun(
        run=str(row["run"]),
        environment=str(row.get("environment") or ""),
        commit=str(row.get("commit") or ""),
        host=str(row.get("host") or ""),
        apply=row.get("apply") is not False,
        verdict=str(verdict),
        started=moment(row.get("startedAt")),
        heartbeat=moment(row.get("heartbeatAt")),
        finished=moment(row.get("finishedAt")),
        steps=tuple(_step(s) for s in steps if isinstance(s, Mapping)),
        ci_run=str(ci.get("runId") or ""),
        url=str(ci.get("url") or ""),
    )


def _step(row: Mapping[str, Any]) -> RunStep:
    state = str(row.get("state") or "")
    ms = row.get("ms")
    seconds = None
    if state not in ("queued", "running") and isinstance(ms, int | float):
        seconds = round(ms / 1000)
    found_progress = row.get("progress")
    progress = found_progress.get("text") if isinstance(found_progress, Mapping) else None
    return RunStep(
        name=str(row.get("name") or ""),
        state=state,
        seconds=seconds,
        summary=str(row.get("summary") or ""),
        error=str(row.get("error") or ""),
        title=str(row.get("title") or ""),
        progress=progress if isinstance(progress, str) else "",
    )


def live_entry(live: LiveRun) -> Entry:
    """A record with no GitHub run in the shape of a run, so it prints as a run does."""
    conclusion = {"ok": "success", "failed": "failure", "lost": "lost"}.get(live.verdict, "")
    title = f"CI deploy, run {live.ci_run}" if live.ci_run else f"workstation deploy on {live.host}"
    run = Run(
        id=live.run,
        title=title,
        branch="",
        sha=live.commit,
        status="completed" if conclusion else "in_progress",
        conclusion=conclusion,
        created=live.started,
        started=live.started,
        updated=live.finished or live.heartbeat or live.started,
        attempt=1,
        workflow="",
    )
    return Entry(run, (), live=live)
