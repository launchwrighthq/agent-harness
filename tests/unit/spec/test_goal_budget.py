import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from agent_harness.spec.goal import (
    HOLD_CAP,
    SET_BUDGET,
    Transcript,
    Verdict,
    decide,
    migrate,
    wake,
)

NOW = datetime(2026, 6, 10, 12, 0, tzinfo=UTC)
STARTED = NOW - timedelta(hours=1)


def worked() -> bool:
    return True


def idle() -> bool:
    return False


def make_goal(**overrides: Any) -> dict[str, Any]:
    goal = {
        "stems": ["a"],
        "base": "trunk",
        "level": "merged",
        "status": "active",
        "started_at": STARTED.isoformat(timespec="seconds"),
        **overrides,
    }
    return migrate(goal)


def open_rows(*ids: str) -> Verdict:
    return Verdict("open", {"a": list(ids)}, {}, {"a": f"open {', '.join(ids)}"}, "Build them.")


def touched_rows(*ids: str) -> Verdict:
    note = f"trunk moved 1 commit since {', '.join(ids)} were read"
    return Verdict("rows-touched", {}, {}, {"a": note}, "Run them.", touched={"a": list(ids)})


def asked(*ids: str) -> Verdict:
    return Verdict("blocked-asked", {}, {"a": list(ids)}, {"a": "blocked"}, "Asked.")


def stop_until_released(goal: dict[str, Any], verdicts: list[Verdict]) -> list[int]:
    """Stop with the verdicts in turn, each after a tool call, until one lets the turn end."""
    codes: list[int] = []
    while not codes or codes[-1] == 2:
        assert len(codes) < 3 * HOLD_CAP, "the goal never let the turn end"
        codes.append(decide(goal, verdicts[len(codes) % len(verdicts)], worked, NOW)[0])
    return codes


def test_a_stop_with_no_tool_call_gives_the_report_hold_and_the_next_stop_parks() -> None:
    goal = make_goal()

    code, message = decide(goal, open_rows("R1"), idle, NOW)
    parked = decide(goal, open_rows("R1"), idle, NOW)

    assert code == 2
    assert message is not None
    assert message.startswith("goal-spec: the holds for this waiting set are spent (open)\n")
    assert "what blocks it: a:R1. The goal parks at the next stop" in message
    assert parked == (0, None)
    assert goal["status"] == "parked"
    assert goal["parked_reason"] == "no-progress"
    assert goal["parked_set"] == ["a:R1"]


def test_holds_a_waiting_set_for_its_budget_then_reports_then_parks() -> None:
    codes = stop_until_released(make_goal(), [open_rows("R1")])

    assert codes == [2] * (SET_BUDGET + 1) + [0]


def test_a_smaller_waiting_set_refills_the_budget_and_holds() -> None:
    goal = make_goal()
    stop_until_released(goal, [open_rows("R1", "R2")])

    code, message = decide(goal, open_rows("R1"), worked, NOW)

    assert code == 2
    assert message is not None
    assert message.startswith("goal-spec: not done (open)\na: open R1")
    assert goal["best"] == ["a:R1"]
    assert goal["progress_at"] == NOW.isoformat(timespec="seconds")
    assert list(goal["spent"].values()) == [1]


def test_a_partial_pass_that_closes_a_touched_row_refills_the_budget() -> None:
    goal = make_goal()
    stop_until_released(goal, [touched_rows("R1", "R2")])

    code, _ = decide(goal, touched_rows("R2"), worked, NOW)

    assert code == 2
    assert goal["best"] == ["a:R2"]
    assert goal["progress_at"] == NOW.isoformat(timespec="seconds")
    assert list(goal["spent"].values()) == [1]


def test_touched_rows_beside_an_old_open_set_become_the_baseline_that_a_pass_shrinks() -> None:
    goal = make_goal()
    decide(goal, open_rows("R1"), worked, NOW)
    later = NOW + timedelta(minutes=30)

    first, _ = decide(goal, touched_rows("R3", "R7"), worked, NOW + timedelta(minutes=5))
    best, clock = list(goal["best"]), goal["progress_at"]
    second, _ = decide(goal, touched_rows("R7"), worked, later)

    assert (first, best, clock) == (2, ["a:R3", "a:R7"], STARTED.isoformat(timespec="seconds"))
    assert second == 2
    assert goal["best"] == ["a:R7"]
    assert goal["progress_at"] == later.isoformat(timespec="seconds")


def test_the_first_audit_after_a_missing_one_is_progress() -> None:
    goal = make_goal()
    no_audit = Verdict("no-audit", {}, {}, {"a": "no audit"}, "Run the audit.")
    decide(goal, no_audit, worked, NOW)

    decide(goal, open_rows("R1", "R2"), worked, NOW)

    assert goal["best"] == ["a:R1", "a:R2"]
    assert goal["progress_at"] == NOW.isoformat(timespec="seconds")


def test_flipping_between_two_waiting_sets_stops_at_two_budgets_and_their_reports() -> None:
    goal = make_goal()

    codes = stop_until_released(goal, [open_rows("R1", "R2"), open_rows("R1", "R3")])

    assert codes.count(2) == 2 * SET_BUDGET + 2
    assert goal["holds"] == 2 * SET_BUDGET + 2
    assert goal["parked_reason"] == "no-progress"


def test_a_parked_goal_wakes_only_when_an_audit_shows_fewer_rows() -> None:
    goal = make_goal()
    stop_until_released(goal, [open_rows("R1", "R2")])

    same = wake(goal, open_rows("R1", "R2"), NOW)
    fewer = wake(goal, open_rows("R1"), NOW)
    code, _ = decide(goal, open_rows("R1"), worked, NOW)

    assert not same
    assert fewer
    assert code == 2
    assert goal["status"] == "active"
    assert goal["parked_reason"] is None


def test_a_parked_goal_is_met_when_its_audit_shows_zero_open_rows() -> None:
    goal = make_goal(status="parked", best=["a:R1"])

    woke = wake(goal, Verdict("met", {}, {}, {"a": "zero open rows"}, "Done."), NOW)

    assert not woke
    assert goal["status"] == "met"


def test_a_blocked_question_that_reached_the_operator_parks_the_goal() -> None:
    goal = make_goal()

    code, message = decide(goal, asked("R3"), worked, NOW)

    assert (code, message) == (0, None)
    assert goal["status"] == "parked"
    assert goal["parked_reason"] == "waits-on-operator"
    assert goal["parked_set"] == ["a:R3"]


def test_the_hold_after_the_cap_lets_the_turn_end_and_parks() -> None:
    goal = make_goal(holds=HOLD_CAP - 1)

    last = decide(goal, open_rows("R1"), worked, NOW)
    over = decide(goal, open_rows("R1"), worked, NOW)

    assert last[0] == 2
    assert over == (0, None)
    assert goal["holds"] == HOLD_CAP
    assert goal["parked_reason"] == "hold-cap"


def test_a_goal_with_no_progress_for_48_hours_parks_as_idle() -> None:
    fresh = make_goal(best=["a:R1"], progress_at=(NOW - timedelta(hours=47)).isoformat())
    old = make_goal(best=["a:R1"], progress_at=(NOW - timedelta(hours=49)).isoformat())

    held = decide(fresh, open_rows("R1"), worked, NOW)
    released = decide(old, open_rows("R1"), worked, NOW)

    assert held[0] == 2
    assert released == (0, None)
    assert old["parked_reason"] == "idle"


def test_an_old_goal_file_with_the_stuck_status_loads_as_parked() -> None:
    old = {
        "stems": ["a"],
        "status": "stuck",
        "stalls": 3,
        "fingerprint": "f" * 64,
        "started_at": "2026-01-01T00:00:00+00:00",
    }

    goal = migrate(old)

    assert goal["status"] == "parked"
    assert goal["parked_reason"] == "no-progress"
    assert goal["progress_at"] == "2026-01-01T00:00:00+00:00"
    assert (goal["best"], goal["spent"], goal["reported"], goal["holds"]) == (None, {}, [], 0)
    assert "stalls" not in goal
    assert "fingerprint" not in goal
    assert not wake(goal, open_rows("R1"), NOW)


def transcript(tmp_path: Path, session: str, *records: dict[str, Any]) -> Transcript:
    path = tmp_path / "projects" / "slug" / f"{session}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(record) + "\n" for record in records), encoding="utf-8")
    return Transcript(session, tmp_path / "projects", path)


def test_reads_a_tool_call_after_the_last_hold_as_work(tmp_path: Path) -> None:
    hold = {
        "type": "user",
        "isMeta": True,
        "message": {"content": "Stop hook feedback:\n[hook]: goal-spec: not done (open)"},
    }
    tool = {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash"}]}}
    words = {"type": "assistant", "message": {"content": [{"type": "text", "text": "Done."}]}}

    assert transcript(tmp_path, "never-held", words).worked_since_hold()
    assert not transcript(tmp_path, "held-then-talked", tool, hold, words).worked_since_hold()
    assert transcript(tmp_path, "held-then-worked", hold, tool, words).worked_since_hold()


def findings(*ids: str) -> Verdict:
    return Verdict("review-rejected", {}, {}, {"a": "Codex open"}, "Fix them.", {"a": list(ids)})


def gate(kind: str) -> Verdict:
    return Verdict(kind, {}, {}, {"a": "the audit read an older commit"}, "Run the audit again.")


def test_a_gate_verdict_after_a_peer_commit_neither_wakes_nor_counts_as_progress() -> None:
    goal = make_goal(codex=True)
    stop_until_released(goal, [findings("F1", "F2")])

    woke = [wake(goal, gate(kind), NOW) for kind in ("stale-audit", "review-owed")]
    goal["status"] = "active"
    decide(goal, gate("stale-audit"), worked, NOW)

    assert woke == [False, False]
    assert goal["best"] == ["a:codex:F1", "a:codex:F2"]
    assert goal["progress_at"] == STARTED.isoformat(timespec="seconds")


def test_a_gate_verdict_spends_a_budget_apart_from_the_rows() -> None:
    goal = make_goal()
    decide(goal, open_rows("R1"), worked, NOW)

    codes = stop_until_released(goal, [gate("stale-audit")])

    assert codes == [2] * (SET_BUDGET + 1) + [0]
    assert len(goal["spent"]) == 2


def test_progress_refills_the_budget_of_every_set() -> None:
    goal = make_goal(codex=True)
    for _ in range(SET_BUDGET - 1):
        decide(goal, gate("review-owed"), worked, NOW)
    decide(goal, findings("F1", "F2"), worked, NOW)

    decide(goal, findings("F1"), worked, NOW)

    assert goal["spent"] == {next(iter(goal["spent"])): 1}
    assert stop_until_released(goal, [gate("review-owed")]).count(2) == SET_BUDGET + 1


def test_a_parked_goal_wakes_when_its_rows_fall_back_below_the_parked_set() -> None:
    goal = make_goal()
    decide(goal, open_rows("R1"), worked, NOW)
    stop_until_released(goal, [open_rows("R1", "R2")])
    assert goal["parked_set"] == ["a:R1", "a:R2"]

    woke = wake(goal, open_rows("R1"), NOW)

    assert woke is True
    assert goal["status"] == "active"
    assert goal["best"] == ["a:R1"]
    assert goal["spent"] == {}
