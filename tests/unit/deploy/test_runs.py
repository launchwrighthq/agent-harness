import json
from pathlib import Path
from typing import Any

import pytest

from agent_harness import HarnessError
from agent_harness.deploy.runs import live_entry, parse_live, read_live, runs_command
from agent_harness.deploy.serving import Done


def record(**fields: Any) -> dict[str, Any]:
    return {
        "run": "r-20261112-1700-a1b2",
        "environment": "production",
        "commit": "f6" * 20,
        "host": "laptop-7",
        "result": "running",
        "apply": True,
        "startedAt": "2026-11-12T17:00:00Z",
        "heartbeatAt": "2026-11-12T17:05:10Z",
        "steps": [
            {"name": "image", "kind": "build", "state": "changed", "ms": 61000},
            {"name": "schema", "kind": "migrate", "state": "queued", "ms": 0},
            {"name": "nodes", "kind": "kamal", "state": "queued", "ms": 0},
        ],
        "releases": {},
        **fields,
    }


def phrase(**fields: Any) -> str:
    (live,) = parse_live([record(**fields)])
    return live.phrase()


def test_names_the_next_queued_step_of_a_run_between_two_steps() -> None:
    assert phrase(verdict="running") == "running at schema"


def test_names_the_running_step_of_a_running_record() -> None:
    steps = record()["steps"]
    steps[1]["state"] = "running"

    assert phrase(verdict="running", steps=steps) == "running at schema"


def test_names_the_step_and_the_heartbeat_of_a_lost_run() -> None:
    assert phrase(verdict="lost") == "lost at schema, last heartbeat 2026-11-12 17:05:10 UTC"


def test_names_the_failed_step_and_keeps_its_error_as_a_note() -> None:
    steps = record()["steps"]
    steps[1] = {**steps[1], "state": "failed", "ms": 4200, "error": "deploy.step: lock held"}
    (live,) = parse_live([record(result="failed", verdict="failed", steps=steps)])

    assert live.phrase() == "failed at schema"
    assert live.notes() == [{"job": "schema", "text": "deploy.step: lock held"}]
    assert [s.seconds for s in live.steps] == [61, 4, None]


def step_with(index: int, **fields: Any) -> list[dict[str, Any]]:
    steps: list[dict[str, Any]] = record()["steps"]
    steps[index] = {**steps[index], **fields}
    return steps


SEEDING = {"title": "Seeding tags", "progress": {"text": "Seeded 40 of 120", "at": "2026-11-12"}}


def test_names_the_title_and_the_milestone_of_the_running_step() -> None:
    steps = step_with(1, state="running", **SEEDING)

    assert phrase(verdict="running", steps=steps) == (
        "running at schema (Seeding tags): Seeded 40 of 120"
    )


@pytest.mark.parametrize(
    ("fields", "said"),
    [
        ({"title": "schema"}, "running at schema"),
        ({"title": "Database migration"}, "running at schema (Database migration)"),
        ({"progress": {"text": "applying 0013_slugs"}}, "running at schema: applying 0013_slugs"),
    ],
)
def test_leaves_out_a_title_equal_to_the_step_name_and_a_missing_milestone(
    fields: dict[str, Any], said: str
) -> None:
    steps = step_with(1, state="running", **fields)

    assert phrase(verdict="running", steps=steps) == said


def test_names_the_milestone_of_a_lost_run_before_its_heartbeat() -> None:
    steps = step_with(1, state="running", **SEEDING)

    assert phrase(verdict="lost", steps=steps) == (
        "lost at schema: Seeded 40 of 120, last heartbeat 2026-11-12 17:05:10 UTC"
    )


def test_names_the_last_milestone_and_the_first_error_line_of_a_failed_step() -> None:
    progress = {"text": "applying 0013_slugs", "at": "2026-11-12T17:05:00Z"}
    error = "lw db migrate failed (exit 1)\nrelation tags exists"
    steps = step_with(
        1, state="failed", ms=4200, title="Database migration", progress=progress, error=error
    )
    (live,) = parse_live([record(verdict="failed", steps=steps)])

    assert live.phrase() == (
        'failed at schema after "applying 0013_slugs": lw db migrate failed (exit 1)'
    )
    assert live.notes() == [{"job": "schema", "text": error}]


def test_gives_the_error_without_the_after_part_for_a_failed_step_with_no_milestone() -> None:
    steps = step_with(1, state="failed", title="Database migration", error="lock held")

    assert phrase(verdict="failed", steps=steps) == "failed at schema: lock held"


@pytest.mark.parametrize("progress", ["Seeded 40", {"text": 40}, {"at": "2026-11-12"}])
def test_reads_a_progress_field_without_a_text_as_no_milestone(progress: object) -> None:
    steps = step_with(1, state="running", progress=progress)

    assert phrase(verdict="running", steps=steps) == "running at schema"


@pytest.mark.parametrize(
    ("states", "said"),
    [(["changed", "unchanged"], "deployed"), (["unchanged", "skipped"], "nothing to deploy")],
)
def test_reads_an_ok_apply_run_by_its_step_states(states: list[str], said: str) -> None:
    steps = [{"name": f"s{i}", "kind": "k", "state": s, "ms": 10} for i, s in enumerate(states)]

    assert phrase(result="ok", verdict="ok", steps=steps) == said


def test_takes_the_result_when_the_record_has_no_verdict() -> None:
    assert phrase(result="failed", steps=[]) == "failed, no step says where"


def test_prints_a_record_with_no_ci_run_as_a_workstation_run_on_its_host() -> None:
    (live,) = parse_live([record(verdict="lost")])

    entry = live_entry(live)

    assert (entry.run.id, entry.run.title) == (
        "r-20261112-1700-a1b2",
        "workstation deploy on laptop-7",
    )
    assert (entry.run.status, entry.run.conclusion) == ("completed", "lost")
    assert entry.run.updated == live.heartbeat


def test_refuses_a_runs_command_that_is_not_an_argument_list() -> None:
    with pytest.raises(HarnessError, match=r"deploy\.runsCommand must be a list of strings"):
        runs_command({"runsCommand": "lw deploy runs"})


def test_runs_the_command_with_json_in_the_project_root(tmp_path: Path) -> None:
    calls: list[tuple[list[str], Path]] = []

    def run(argv: list[str], cwd: Path, seconds: float) -> Done:
        calls.append((argv, cwd))
        return Done(0, json.dumps([record(verdict="running")]), "")

    found, problems = read_live(["lw", "deploy", "runs"], tmp_path, run)

    assert calls == [(["lw", "deploy", "runs", "--json"], tmp_path)]
    assert ([r.run for r in found], problems) == (["r-20261112-1700-a1b2"], [])


def test_gives_one_problem_line_with_the_exit_code_and_the_first_error_line(
    tmp_path: Path,
) -> None:
    def run(argv: list[str], cwd: Path, seconds: float) -> Done:
        return Done(1, "", "\nlw: deploy.run.store: origin is unreachable\nat line 2\n")

    found, problems = read_live(["lw", "deploy", "runs"], tmp_path, run)

    assert found == []
    assert problems == [
        "the runs command `lw deploy runs --json` exited 1: "
        "lw: deploy.run.store: origin is unreachable"
    ]


def test_gives_a_problem_line_for_output_that_is_not_a_record_array(tmp_path: Path) -> None:
    def run(argv: list[str], cwd: Path, seconds: float) -> Done:
        return Done(0, json.dumps({"runs": []}), "")

    _, problems = read_live(["lw", "deploy", "runs"], tmp_path, run)

    assert problems == [
        "the runs command `lw deploy runs --json` printed a bad record: "
        "the output is not a JSON array"
    ]
