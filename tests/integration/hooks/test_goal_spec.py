"""The goal-spec hook reads the base branch and the audit folder from the config."""

import json
import os
import subprocess
import sys
from pathlib import Path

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


def save_audit(root: Path, transcript: Path, *rows: dict[str, str]) -> None:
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
