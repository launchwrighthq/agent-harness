"""The goal-spec hook reads the base branch and the audit folder from the config."""

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

PACKAGE = Path(__file__).resolve().parents[3]
HOOK = PACKAGE / "hooks" / "goal-spec.py"
LAUNCHER = PACKAGE / "bin" / "ah"
SPEC = "docs/specs/2026-01-01-a.md"
STEM = "2026-01-01-a"
SESSION = "s1"


def git(root: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout.strip()


@pytest.fixture
def root(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "--quiet", "--initial-branch=trunk")
    (repo / ".agents").mkdir()
    (repo / ".agents" / "harness.toml").write_text(
        '[harness]\nbaseBranch = "trunk"\n\n[specs]\nauditDir = "state"\n', encoding="utf-8"
    )
    (repo / "docs" / "specs").mkdir(parents=True)
    (repo / SPEC).write_text(
        "# A\n\nDate: 2026-01-01\nStatus: in-progress\n\n## 5. Done means\n\n"
        "| ID | Requirement | How to check it | Level |\n|---|---|---|---|\n"
        "| R1 | One | Look | built |\n",
        encoding="utf-8",
    )
    git(repo, "add", ".")
    git(repo, "commit", "--quiet", "-m", "spec")
    return repo


def clean_env() -> dict[str, str]:
    drop = ("AGENT_STATE_DIR", "CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID")
    return {k: v for k, v in os.environ.items() if k not in drop}


def run(root: Path, args: list[str], stdin: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, *args],
        cwd=root,
        input=stdin,
        capture_output=True,
        text=True,
        env=clean_env(),
        check=False,
    )


def stop(root: Path, transcript: Path, message: str = "done") -> subprocess.CompletedProcess[str]:
    payload = {
        "session_id": SESSION,
        "cwd": str(root),
        "transcript_path": str(transcript),
        "last_assistant_message": message,
    }
    return run(root, [str(HOOK), "Stop"], json.dumps(payload))


def goal_file(root: Path) -> Path:
    return root / "state" / "goal-spec" / f"{SESSION}.json"


def save_audit(root: Path, transcript: Path, *rows: dict[str, Any]) -> None:
    """An audit of the current trunk commit, backed by a spec-audit agent file."""
    meta = transcript.parent / SESSION / "subagents" / "agent-x.meta.json"
    meta.parent.mkdir(parents=True, exist_ok=True)
    meta.write_text(json.dumps({"description": f"spec-audit {STEM}"}), encoding="utf-8")
    audit = {
        "spec": SPEC,
        "stem": STEM,
        "base": "trunk",
        "head": git(root, "rev-parse", "trunk"),
        "auditor": str(meta),
        "rows": list(rows),
    }
    path = root / "state" / "spec-audit" / f"{STEM}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(audit), encoding="utf-8")


def row(rid: str, state: str) -> dict[str, str]:
    return {"id": rid, "requirement": "r", "state": state, "evidence": "a.py"}


@pytest.fixture
def transcript(tmp_path: Path) -> Path:
    path = tmp_path / "projects" / "slug" / f"{SESSION}.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text("", encoding="utf-8")
    return path


def test_starts_a_goal_on_the_configured_base_branch(root: Path) -> None:
    done = run(root, [str(HOOK), "start", "--session", SESSION, SPEC])

    assert done.returncode == 0, done.stderr
    assert done.stdout == (
        "goal-spec active for 2026-01-01-a at level merged. "
        "The turn ends when the saved audit shows zero open rows.\n"
    )
    goal = json.loads((root / "state" / "goal-spec" / f"{SESSION}.json").read_text())
    assert goal["base"] == "trunk"
    assert goal["base_commit"] == git(root, "rev-parse", "trunk")


def test_holds_the_turn_until_an_audit_shows_zero_open_rows(
    root: Path, transcript: Path, tmp_path: Path
) -> None:
    run(root, [str(HOOK), "start", "--session", SESSION, SPEC])

    held = stop(root, transcript)

    assert held.returncode == 2
    assert held.stderr.startswith("goal-spec: not done (no-audit)\n2026-01-01-a: no audit\n")

    meta = transcript.parent / SESSION / "subagents" / "agent-x.meta.json"
    meta.parent.mkdir(parents=True)
    meta.write_text(json.dumps({"description": "spec-audit 2026-01-01-a"}), encoding="utf-8")
    rows = tmp_path / "rows.json"
    rows.write_text(
        json.dumps([{"id": "R1", "requirement": "One", "state": "done", "evidence": "a.py"}]),
        encoding="utf-8",
    )
    record = [str(LAUNCHER), "spec", "audit", "record", SPEC, "--rows", str(rows)]
    recorded = run(
        root,
        [
            *record,
            "--session",
            SESSION,
            "--auditor",
            str(meta),
            "--projects-root",
            str(tmp_path / "projects"),
        ],
    )
    assert recorded.returncode == 0, recorded.stderr
    assert "Audited trunk" in recorded.stdout

    released = stop(root, transcript)

    assert released.returncode == 0, released.stderr
    goal = json.loads((root / "state" / "goal-spec" / f"{SESSION}.json").read_text())
    assert goal["status"] == "met"
    assert goal["last_verdict"]["kind"] == "met"


def test_lets_the_turn_end_when_the_session_has_no_goal(root: Path, transcript: Path) -> None:
    done = stop(root, transcript)

    assert done.returncode == 0
    assert done.stderr == ""


def test_peer_commits_on_the_base_and_another_worktree_do_not_refill_the_budget(
    root: Path, transcript: Path, tmp_path: Path
) -> None:
    run(root, [str(HOOK), "start", "--session", SESSION, SPEC])
    save_audit(root, transcript, row("R1", "missing"))
    peer = tmp_path / "peer"
    git(root, "worktree", "add", "--quiet", "-b", "peer", str(peer))

    codes: list[int] = []
    for number in range(10):
        codes.append(stop(root, transcript).returncode)
        git(root, "commit", "--quiet", "--allow-empty", "-m", f"base {number}")
        git(peer, "commit", "--quiet", "--allow-empty", "-m", f"peer {number}")

    assert codes == [2] * 9 + [0]
    goal = json.loads(goal_file(root).read_text())
    assert goal["status"] == "parked"
    assert goal["parked_reason"] == "no-progress"
    assert goal["holds"] == 9


def test_a_parked_goal_stays_quiet_at_every_later_stop(root: Path, transcript: Path) -> None:
    run(root, [str(HOOK), "start", "--session", SESSION, SPEC])
    save_audit(root, transcript, row("R1", "missing"))
    hold = {
        "type": "user",
        "isMeta": True,
        "message": {"content": "Stop hook feedback:\n[hook]: goal-spec: not done (open)"},
    }
    transcript.write_text(json.dumps(hold) + "\n", encoding="utf-8")

    reported = stop(root, transcript)
    parked = stop(root, transcript)
    later = [stop(root, transcript) for _ in range(5)]

    assert reported.returncode == 2
    assert "The goal parks at the next stop" in reported.stderr
    assert (parked.returncode, parked.stderr) == (0, "")
    assert [(done.returncode, done.stderr) for done in later] == [(0, "")] * 5
    goal = json.loads(goal_file(root).read_text())
    assert goal["status"] == "parked"
    assert goal["holds"] == 1


def test_a_row_above_the_goal_level_parks_the_goal_once_the_reply_names_it(
    root: Path, transcript: Path
) -> None:
    (root / SPEC).write_text(
        "# A\n\nDate: 2026-01-01\nStatus: in-progress\n\n## 5. Done means\n\n"
        "| ID | Requirement | How to check it | Level |\n|---|---|---|---|\n"
        "| R1 | One | Look | merged |\n| R2 | Two | Deploy it | deployed |\n",
        encoding="utf-8",
    )
    run(root, [str(HOOK), "start", "--session", SESSION, SPEC])
    save_audit(root, transcript, row("R1", "done"), row("R2", "missing"))

    unasked = stop(root, transcript, "Everything is built.")
    asked = stop(root, transcript, "R2 needs a deploy. Shall I deploy?")

    assert unasked.returncode == 2
    assert "R2 waits on the operator (level deployed)" in unasked.stderr
    assert asked.returncode == 0
    goal = json.loads(goal_file(root).read_text())
    assert goal["status"] == "parked"
    assert goal["parked_reason"] == "waits-on-operator"
    assert goal["parked_set"] == [f"{STEM}:R2"]


def test_reads_the_row_levels_by_stem_when_the_saved_spec_path_is_gone(
    root: Path, transcript: Path
) -> None:
    (root / SPEC).write_text(
        "# A\n\nDate: 2026-01-01\nStatus: in-progress\n\n## 5. Done means\n\n"
        "| ID | Requirement | How to check it | Level |\n|---|---|---|---|\n"
        "| R1 | One | Deploy it | deployed |\n",
        encoding="utf-8",
    )
    run(root, [str(HOOK), "start", "--session", SESSION, SPEC])
    goal = json.loads(goal_file(root).read_text())
    goal["specs"] = [str(root / "gone-worktree" / SPEC)]
    goal_file(root).write_text(json.dumps(goal), encoding="utf-8")
    save_audit(root, transcript, row("R1", "missing"))

    held = stop(root, transcript, "Everything is built.")

    assert held.returncode == 2
    assert "R1 waits on the operator (level deployed)" in held.stderr


def test_an_old_goal_file_with_the_stuck_status_reads_as_parked(
    root: Path, transcript: Path, tmp_path: Path
) -> None:
    old = {
        "session": SESSION,
        "specs": [str(root / SPEC)],
        "stems": [STEM],
        "level": "merged",
        "codex": False,
        "base": "trunk",
        "base_commit": git(root, "rev-parse", "trunk"),
        "started_at": "2026-01-01T00:00:00+00:00",
        "status": "stuck",
        "stalls": 0,
        "fingerprint": "f" * 64,
        "last_verdict": None,
        "last_error": None,
    }
    goal_file(root).parent.mkdir(parents=True)
    goal_file(root).write_text(json.dumps(old), encoding="utf-8")

    done = stop(root, transcript)
    shown = run(root, [str(HOOK), "status", "--session", SESSION, "--projects-root", str(tmp_path)])

    assert (done.returncode, done.stderr) == (0, "")
    assert shown.returncode == 0, shown.stderr
    assert f"goal-spec parked for {STEM}" in shown.stdout
    assert "parked: no-progress\n" in shown.stdout


def test_status_shows_the_budget_the_total_and_the_last_progress(
    root: Path, transcript: Path, tmp_path: Path
) -> None:
    run(root, [str(HOOK), "start", "--session", SESSION, SPEC])
    save_audit(root, transcript, row("R1", "missing"))
    stop(root, transcript)

    shown = run(
        root,
        [str(HOOK), "status", "--session", SESSION, "--projects-root", str(tmp_path / "projects")],
    )

    started = json.loads(goal_file(root).read_text())["started_at"]
    assert shown.returncode == 0, shown.stderr
    assert (
        "parked: none\n"
        "holds on this waiting set: 1 of 8\n"
        "holds in total: 1 of 30\n"
        f"last progress: {started}\n"
    ) in shown.stdout


def test_status_counts_the_holds_of_a_stale_audit_on_its_own_budget(
    root: Path, transcript: Path, tmp_path: Path
) -> None:
    run(root, [str(HOOK), "start", "--session", SESSION, SPEC])
    (root / ".agents" / "harness.toml").write_text(
        '[harness]\nbaseBranch = "trunk"\n\n[specs]\nauditDir = "state"\ncarryMaxCommits = 0\n',
        encoding="utf-8",
    )
    save_audit(root, transcript, row("R1", "done"))
    git(root, "commit", "--quiet", "--allow-empty", "-m", "peer landing")
    held = [stop(root, transcript).returncode for _ in range(2)]

    shown = run(
        root,
        [str(HOOK), "status", "--session", SESSION, "--projects-root", str(tmp_path / "projects")],
    )

    assert held == [2, 2]
    assert "now: stale-audit\n" in shown.stdout
    assert "holds on this waiting set: 2 of 8\n" in shown.stdout


APP = "src/app.py"


def commit_app(root: Path, changed: dict[int, str] | None = None) -> str:
    """Write the 30 lines of the app file, each line number its own text unless `changed` says
    otherwise, commit them and give the trunk commit."""
    text = [(changed or {}).get(number, f"line {number}") for number in range(1, 31)]
    (root / "src").mkdir(exist_ok=True)
    (root / APP).write_text("\n".join(text) + "\n", encoding="utf-8")
    git(root, "add", APP)
    git(root, "commit", "--quiet", "-m", "app")
    return git(root, "rev-parse", "trunk")


def commit_other(root: Path) -> None:
    (root / "docs" / "other.md").write_text("other\n", encoding="utf-8")
    git(root, "add", "docs/other.md")
    git(root, "commit", "--quiet", "-m", "other")


def cited(rid: str, read: str, *paths: str) -> dict[str, Any]:
    return {"id": rid, "requirement": "r", "state": "done", "paths": list(paths), "read": read}


def set_carry_cap(root: Path, commits: int) -> None:
    (root / ".agents" / "harness.toml").write_text(
        '[harness]\nbaseBranch = "trunk"\n\n[specs]\nauditDir = "state"\n'
        f"carryMaxCommits = {commits}\n",
        encoding="utf-8",
    )


def test_carries_an_audit_across_a_move_outside_every_footprint(
    root: Path, transcript: Path
) -> None:
    read = commit_app(root)
    run(root, [str(HOOK), "start", "--session", SESSION, SPEC])
    save_audit(root, transcript, cited("R1", read, f"{APP}:10-20"))
    commit_other(root)
    commit_app(root, {3: "version 2"})

    done = stop(root, transcript)

    assert (done.returncode, done.stderr) == (0, "")
    goal = json.loads(goal_file(root).read_text())
    assert goal["status"] == "met"


@pytest.mark.parametrize(
    ("move", "said"),
    [
        (["commit-line-15"], f"{APP} line 15 changed"),
        (["rm", "--quiet", APP], f"{APP} deleted"),
        (["mv", APP, "src/main.py"], f"{APP} renamed"),
    ],
)
def test_holds_the_rows_whose_footprint_a_move_changed(
    root: Path, transcript: Path, move: list[str], said: str
) -> None:
    read = commit_app(root)
    run(root, [str(HOOK), "start", "--session", SESSION, SPEC])
    save_audit(root, transcript, cited("R1", read, f"{APP}:10-20"), cited("R2", read, SPEC))
    if move == ["commit-line-15"]:
        commit_app(root, {15: "changed"})
    else:
        git(root, *move)
        git(root, "commit", "--quiet", "-m", "move")

    held = stop(root, transcript)

    assert held.returncode == 2
    assert held.stderr == (
        "goal-spec: not done (rows-touched)\n"
        f"{STEM}: trunk moved 1 commit since R1 was read\n"
        f"  R1 (r): {said}\n"
        f"Run /lw-spec-audit {STEM} --rows R1.\n"
    )


def test_a_partial_pass_over_the_touched_rows_refills_the_budget_then_meets(
    root: Path, transcript: Path
) -> None:
    read = commit_app(root)
    run(root, [str(HOOK), "start", "--session", SESSION, SPEC])
    save_audit(root, transcript, cited("R1", read, f"{APP}:10-12"), cited("R2", read, f"{APP}:14"))
    head = commit_app(root, {11: "changed", 14: "changed"})

    both = stop(root, transcript)
    save_audit(root, transcript, cited("R1", head, f"{APP}:10-12"), cited("R2", read, f"{APP}:14"))
    one = stop(root, transcript)
    progress = json.loads(goal_file(root).read_text())
    save_audit(root, transcript, cited("R1", head, f"{APP}:10-12"), cited("R2", head, f"{APP}:14"))
    done = stop(root, transcript)

    assert [both.returncode, one.returncode, done.returncode] == [2, 2, 0]
    assert one.stderr.startswith(f"goal-spec: not done (rows-touched)\n{STEM}: trunk moved")
    assert progress["best"] == [f"{STEM}:R2"]
    assert list(progress["spent"].values()) == [1]
    assert json.loads(goal_file(root).read_text())["status"] == "met"


def test_holds_a_stale_audit_when_the_move_changes_the_spec_file(
    root: Path, transcript: Path
) -> None:
    read = commit_app(root)
    run(root, [str(HOOK), "start", "--session", SESSION, SPEC])
    save_audit(root, transcript, cited("R1", read, f"{APP}:10-20"))
    with (root / SPEC).open("a", encoding="utf-8") as spec:
        spec.write("\nA new paragraph.\n")
    git(root, "commit", "--quiet", "-am", "spec")

    held = stop(root, transcript)

    assert held.returncode == 2
    assert held.stderr.startswith(
        f"goal-spec: not done (stale-audit)\n{STEM}: the audit read trunk at {read[:9]}, "
        "and the spec has a newer commit in its own repository\n"
    )


def test_holds_a_stale_audit_when_the_move_passes_the_commit_cap(
    root: Path, transcript: Path
) -> None:
    read = commit_app(root)
    set_carry_cap(root, 1)
    run(root, [str(HOOK), "start", "--session", SESSION, SPEC])
    save_audit(root, transcript, cited("R1", read, f"{APP}:10-20"))
    commit_other(root)
    head = commit_app(root, {3: "version 2"})

    held = stop(root, transcript)

    assert held.returncode == 2
    assert held.stderr.startswith(
        f"goal-spec: not done (stale-audit)\n{STEM}: the audit read trunk at {read[:9]}, "
        f"trunk is {head[:9]}\n"
    )


def test_holds_a_stale_audit_when_git_does_not_know_a_read_commit(
    root: Path, transcript: Path
) -> None:
    commit_app(root)
    run(root, [str(HOOK), "start", "--session", SESSION, SPEC])
    save_audit(root, transcript, cited("R1", "f" * 40, f"{APP}:10-20"))

    held = stop(root, transcript)

    assert held.returncode == 2
    assert held.stderr.startswith("goal-spec: not done (stale-audit)\n")


def test_carries_an_old_audit_on_its_evidence_paths_and_holds_a_row_with_none(
    root: Path, transcript: Path
) -> None:
    commit_app(root)
    run(root, [str(HOOK), "start", "--session", SESSION, SPEC])
    by_file = {"id": "R1", "requirement": "r", "state": "done", "evidence": f"{APP}:12 does it"}
    by_word = {"id": "R2", "requirement": "r", "state": "done", "evidence": "the tests pass"}
    save_audit(root, transcript, by_file, by_word)
    commit_other(root)

    held = stop(root, transcript)

    assert held.returncode == 2
    assert held.stderr == (
        "goal-spec: not done (rows-touched)\n"
        f"{STEM}: trunk moved 1 commit since R2 was read\n"
        "  R2 (r): the evidence cites no file\n"
        f"Run /lw-spec-audit {STEM} --rows R2.\n"
    )


def test_status_shows_a_carried_audit_and_a_touched_one(
    root: Path, transcript: Path, tmp_path: Path
) -> None:
    read = commit_app(root)
    run(root, [str(HOOK), "start", "--session", SESSION, SPEC])
    save_audit(root, transcript, cited("R1", read, f"{APP}:10-20"))
    status = [str(HOOK), "status", "--session", SESSION, "--projects-root", str(tmp_path)]
    commit_other(root)
    head = git(root, "rev-parse", "trunk")

    carried = run(root, status)
    commit_app(root, {12: "changed"})
    touched = run(root, status)

    assert f"{STEM} audit: carried from {read[:9]} to {head[:9]}, 1 commit, no row touched\n" in (
        carried.stdout
    )
    assert f"{STEM} audit: R1 touched by 1 file\n" in touched.stdout
