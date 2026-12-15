import json
from pathlib import Path
from typing import Any

import pytest

from agent_harness.spec.carry import Carry, TouchedRow
from agent_harness.spec.goal import GATES, evaluate, hold_message, waiting_set

HEAD = "a" * 40
Audits = dict[str, dict[str, Any] | None]


@pytest.fixture
def auditor(tmp_path: Path) -> str:
    meta = tmp_path / "agent-x.meta.json"
    meta.write_text(json.dumps({"description": "spec-audit a"}), encoding="utf-8")
    return str(meta)


def make_goal(**overrides: Any) -> dict[str, Any]:
    return {"stems": ["a"], "base": "trunk", "level": "merged", **overrides}


def make_audit(auditor: str, *rows: dict[str, str], head: str = HEAD) -> dict[str, Any]:
    return {"stem": "a", "base": "trunk", "head": head, "auditor": auditor, "rows": list(rows)}


def done(rid: str) -> dict[str, str]:
    return {"id": rid, "requirement": "r", "state": "done"}


def missing(rid: str) -> dict[str, str]:
    return {"id": rid, "requirement": "r", "state": "missing"}


def test_holds_a_goal_whose_spec_has_no_saved_audit() -> None:
    verdict = evaluate(make_goal(), {"a": None}, HEAD, True, "", 0)

    assert verdict.kind == "no-audit"
    assert verdict.holds
    assert "Run /lw-spec-audit a" in verdict.reason


def test_holds_an_audit_of_an_older_base_commit(auditor: str) -> None:
    audits: Audits = {"a": make_audit(auditor, done("R1"), head="b" * 40)}

    verdict = evaluate(make_goal(), audits, HEAD, True, "", 0)

    assert verdict.kind == "stale-audit"
    assert verdict.notes["a"] == f"the audit read trunk at {'b' * 9}, trunk is {'a' * 9}"


def test_holds_an_audit_of_a_spec_with_a_newer_commit_in_its_own_repository(
    auditor: str,
) -> None:
    audits: Audits = {"a": make_audit(auditor, done("R1"))}

    verdict = evaluate(make_goal(), audits, HEAD, True, "", 0, moved=frozenset({"a"}))

    assert verdict.kind == "stale-audit"
    assert verdict.notes["a"] == (
        f"the audit read trunk at {'a' * 9}, and the spec has a newer commit in its own repository"
    )
    assert verdict.reason.startswith("trunk or a spec moved since the audit.")


def test_judges_a_stale_audit_with_open_rows_by_its_rows(auditor: str) -> None:
    audits: Audits = {"a": make_audit(auditor, done("R1"), missing("R2"), head="b" * 40)}

    verdict = evaluate(make_goal(), audits, HEAD, True, "", 0)

    assert verdict.kind == "open"
    assert verdict.notes["a"] == "open R2; the audit read an older base commit"


def test_asks_the_blocked_question_of_a_stale_audit_before_a_fresh_audit(auditor: str) -> None:
    blocked = {"id": "R3", "requirement": "r", "state": "blocked", "question": "which?"}
    audits: Audits = {"a": make_audit(auditor, done("R1"), blocked, head="b" * 40)}

    verdict = evaluate(make_goal(), audits, HEAD, True, "", 0)

    assert verdict.kind == "blocked-unasked"
    assert verdict.notes["a"] == "blocked R3; the audit read an older base commit"


def test_holds_open_rows_and_names_them(auditor: str) -> None:
    open_row = {"id": "R2", "requirement": "r", "state": "partly"}

    verdict = evaluate(
        make_goal(), {"a": make_audit(auditor, done("R1"), open_row)}, HEAD, True, "", 0
    )

    assert verdict.kind == "open"
    assert verdict.open_ids == {"a": ["R2"]}
    assert hold_message(verdict).startswith("goal-spec: not done (open)\na: open R2")


def test_meets_the_goal_when_every_row_is_done(auditor: str) -> None:
    verdict = evaluate(make_goal(), {"a": make_audit(auditor, done("R1"))}, HEAD, True, "", 0)

    assert verdict.kind == "met"
    assert not verdict.holds


def test_owes_a_push_at_the_pushed_level(auditor: str) -> None:
    audits: Audits = {"a": make_audit(auditor, done("R1"))}

    verdict = evaluate(make_goal(level="pushed"), audits, HEAD, False, "", 0)

    assert verdict.kind == "push-owed"
    assert "origin/trunk does not hold trunk" in verdict.reason


def test_ends_the_turn_once_the_reply_names_each_blocked_row(auditor: str) -> None:
    blocked = {"id": "R3", "requirement": "r", "state": "blocked", "question": "which?"}
    audits: Audits = {"a": make_audit(auditor, blocked)}

    assert evaluate(make_goal(), audits, HEAD, True, "about R12", 0).kind == "blocked-unasked"
    assert evaluate(make_goal(), audits, HEAD, True, "R3: which one?", 0).kind == "blocked-asked"


def test_an_open_row_above_the_goal_level_waits_on_the_operator(auditor: str) -> None:
    audits: Audits = {"a": make_audit(auditor, done("R1"), missing("R2"))}
    levels = {"a": {"R1": "merged", "R2": "`deployed`"}}

    unasked = evaluate(make_goal(), audits, HEAD, True, "all built", 0, levels=levels)
    asked = evaluate(make_goal(), audits, HEAD, True, "R2 needs a deploy: go?", 0, levels=levels)

    assert unasked.kind == "blocked-unasked"
    assert unasked.blocked_ids == {"a": ["R2"]}
    assert unasked.notes["a"] == "R2 waits on the operator (level deployed)"
    assert waiting_set(unasked) == ["a:R2"]
    assert asked.kind == "blocked-asked"


def test_ranks_a_row_with_an_unknown_level_as_merged(auditor: str) -> None:
    audits: Audits = {"a": make_audit(auditor, missing("R1"))}

    verdict = evaluate(make_goal(), audits, HEAD, True, "", 0, levels={"a": {"R1": "later"}})

    assert verdict.kind == "open"
    assert verdict.open_ids == {"a": ["R1"]}


def test_lets_the_turn_end_while_agents_still_run() -> None:
    verdict = evaluate(make_goal(), {"a": None}, HEAD, True, "", 2)

    assert verdict.kind == "agents-running"
    assert not verdict.holds


READ = "b" * 40


def touched(rid: str, why: str, path: str) -> Carry:
    return Carry(counts={READ: 2}, rows=(TouchedRow(rid, "r", READ, (why,), (path,)),))


def test_carries_an_audit_across_a_move_that_touched_no_row(auditor: str) -> None:
    audits: Audits = {"a": make_audit(auditor, done("R1"), head=READ)}

    carries = {"a": Carry(None, {READ: 3})}

    verdict = evaluate(make_goal(), audits, HEAD, True, "", 0, carries=carries)

    assert verdict.kind == "met"
    assert not verdict.holds


def test_holds_the_touched_rows_and_names_each_with_its_files(auditor: str) -> None:
    audits: Audits = {"a": make_audit(auditor, done("R1"), done("R2"), head=READ)}
    carries = {"a": touched("R2", "src/x.py lines 4-6 changed", "src/x.py")}

    verdict = evaluate(make_goal(), audits, HEAD, True, "", 0, carries=carries)

    assert verdict.kind == "rows-touched"
    assert verdict.kind not in GATES
    assert waiting_set(verdict) == ["a:R2"]
    assert hold_message(verdict) == (
        "goal-spec: not done (rows-touched)\n"
        "a: trunk moved 2 commits since R2 was read\n"
        "  R2 (r): src/x.py lines 4-6 changed\n"
        "Run /lw-spec-audit a --rows R2."
    )


def test_holds_a_stale_audit_when_the_carry_check_gives_up_on_the_move(auditor: str) -> None:
    audits: Audits = {"a": make_audit(auditor, done("R1"), head=READ)}

    verdict = evaluate(make_goal(), audits, HEAD, True, "", 0, carries={"a": Carry("base")})

    assert verdict.kind == "stale-audit"
    assert verdict.notes["a"] == f"the audit read trunk at {'b' * 9}, trunk is {'a' * 9}"


def test_holds_a_stale_audit_when_the_move_changed_the_spec_file(auditor: str) -> None:
    audits: Audits = {"a": make_audit(auditor, done("R1"), head=READ)}

    verdict = evaluate(make_goal(), audits, HEAD, True, "", 0, carries={"a": Carry("spec")})

    assert verdict.kind == "stale-audit"
    assert verdict.reason.startswith("trunk or a spec moved since the audit.")


def test_names_the_touched_rows_beside_the_open_rows(auditor: str) -> None:
    audits: Audits = {"a": make_audit(auditor, done("R1"), missing("R2"), head=READ)}
    carries = {"a": touched("R1", "src/x.py changed", "src/x.py")}

    verdict = evaluate(make_goal(), audits, HEAD, True, "", 0, carries=carries)

    assert verdict.kind == "open"
    assert verdict.notes["a"] == "open R2; R1 touched by 1 file"
