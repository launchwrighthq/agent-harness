"""`ah refusals` counts the refused Bash calls of a made-up transcript and judges them again."""

import json
import re
import subprocess
import sys
import tomllib
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from agent_harness import refusals

sys.path.insert(0, str(Path(__file__).resolve().parent / "support"))

import hook_project
import transcript

# The `ah` fixture of conftest.py: run a launcher in the test repository.
Ah = Callable[..., subprocess.CompletedProcess[str]]

STASH_REASON = "Never stash: every worktree shares the stash stack."
READ_REASON = "`*` could match a credential file, and `.claude/rules/lw/secrets.md` forbids reading"
MANIFEST = tomllib.loads((hook_project.PACKAGE / "harness.toml").read_text(encoding="utf-8"))
BASH_GUARDS = [
    hook["id"]
    for hook in MANIFEST["hook"]
    if "PreToolUse" in hook["events"]
    and any(f["expect"] == "deny" and f.get("tool") == "Bash" for f in hook.get("fixture", []))
]


def call(minutes: int, tid: str, command: str, cwd: Path) -> transcript.Record:
    record = transcript.tool_use(minutes, tid, "Bash", {"command": command})
    return {**record, "cwd": str(cwd)}


def result(minutes: int, tid: str, text: str, error: bool = True) -> transcript.Record:
    record = transcript.tool_result(minutes, tid, text)
    record["message"]["content"][0]["is_error"] = error
    return record


def refused(minutes: int, tid: str, reason: str) -> transcript.Record:
    return result(minutes, tid, f"PreToolUse:Bash hook error: {reason}")


def folder_name(path: Path) -> str:
    return re.sub(r"[^A-Za-z0-9]", "-", str(path.resolve()))


def write(folder: Path, name: str, records: list[transcript.Record]) -> None:
    file = folder / name
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")


def run(ah: Ah, projects: Path, *args: str) -> list[str]:
    done = ah("refusals", "--projects-root", str(projects), *args)
    assert done.returncode == 0, done.stdout + done.stderr
    return done.stdout.splitlines()


def test_counts_the_calls_and_the_refusals_per_hook(repo: Path, tmp_path: Path, ah: Ah) -> None:
    projects = tmp_path / "projects"
    name = folder_name(repo)
    records = [
        call(0, "t1", "git stash", repo),
        refused(0, "t1", STASH_REASON),
        call(1, "t2", "cat *", repo),
        refused(1, "t2", READ_REASON),
        call(2, "t3", "npm publish", repo),
        refused(2, "t3", "[python3 /srv/gate.py]: the gate refused it"),
        call(3, "t4", "false", repo),
        result(3, "t4", "Exit code 1"),
    ]
    write(projects / name, "a.jsonl", records)
    # A resumed session holds the same records again.
    write(projects / name, "b.jsonl", records)
    agent = [call(4, "t5", "git stash pop", repo), refused(4, "t5", STASH_REASON)]
    write(projects / name, "a/subagents/agent-1.jsonl", agent)
    write(projects / f"{name}--claude-worktrees-x", "c.jsonl", [call(5, "t6", "ls", repo)])
    # A sibling project whose name starts with the name of this one.
    write(projects / f"{name}-other", "d.jsonl", [call(6, "t7", "ls", repo)])

    assert run(ah, projects) == [
        "Bash calls in every transcript: 6",
        "refused by a hook: 4 of 6 (66.7%)",
        "  workspace-guard  2",
        "  bash-read-guard  1",
        "  another hook     1",
    ]


def test_shows_the_commands_only_when_asked(repo: Path, tmp_path: Path, ah: Ah) -> None:
    projects = tmp_path / "projects"
    records = [call(0, "t1", "git stash", repo), refused(0, "t1", STASH_REASON)]
    write(projects / folder_name(repo), "a.jsonl", records)

    assert "git stash" not in "\n".join(run(ah, projects))
    assert run(ah, projects, "--show")[-3:] == [
        f"workspace-guard, in {repo}",
        "    git stash",
        f"  {STASH_REASON}",
    ]


def test_leaves_out_the_calls_before_the_period(tmp_path: Path) -> None:
    records = [
        call(0, "t1", "git stash", tmp_path),
        refused(0, "t1", STASH_REASON),
        call(10, "t2", "ls", tmp_path),
    ]
    write(tmp_path / "folder", "a.jsonl", records)

    reading = refusals.read([tmp_path / "folder"], transcript.T0 + timedelta(minutes=5))

    assert (reading.calls, reading.refusals) == (1, [])


def test_replays_the_refused_commands_and_runs_none(
    repo: Path, package: Path, tmp_path: Path, ah: Ah
) -> None:
    installed = ah("install", "--project", "--from", str(package))
    assert installed.returncode == 0, installed.stderr
    kept = repo / "build"
    kept.mkdir()
    made = repo / "made.txt"
    projects = tmp_path / "projects"
    records = [
        call(0, "t1", "rm -rf build", repo),
        refused(0, "t1", "rm -rf is refused"),
        call(1, "t2", "touch made.txt", repo),
        refused(1, "t2", "an old guard refused it"),
        call(2, "t3", "rm -rf /srv/gone", tmp_path / "gone"),
        refused(2, "t3", "rm -rf is refused"),
    ]
    write(projects / folder_name(repo), "a.jsonl", records)

    lines = run(ah, projects, "--replay")
    listed = run(ah, projects, "--replay", "--show")

    assert lines[-3:] == [
        "still refused: 2 of 3 (66.7%)",
        "  rm-guard  2",
        "still refused, from a folder that is gone: 1",
    ]
    assert "rm -rf build" not in "\n".join(lines)
    assert "    rm -rf build" in listed
    assert "    touch made.txt" not in listed
    assert kept.is_dir()
    assert not made.exists()


def test_exits_one_when_a_guard_gives_no_verdict(
    repo: Path, package: Path, tmp_path: Path, ah: Ah
) -> None:
    (package / "hooks" / "rm_guard.py").write_text("raise SystemExit(1)\n", encoding="utf-8")
    ah("install", "--project", "--from", str(package))
    projects = tmp_path / "projects"
    records = [call(0, "t1", "ls", repo), refused(0, "t1", "no")]
    write(projects / folder_name(repo), "a.jsonl", records)

    done = ah("refusals", "--projects-root", str(projects), "--replay")

    assert done.returncode == 1
    assert "no verdict: 1, such as rm-guard: exit 1" in done.stdout


def test_names_the_project_that_has_no_transcript(repo: Path, tmp_path: Path, ah: Ah) -> None:
    done = ah("refusals", "--projects-root", str(tmp_path))

    assert done.returncode == 1
    assert f"no transcript of {repo}" in done.stderr


def deny_reason(project: Path, script: str, command: str, tmp: Path) -> str:
    done = hook_project.run_hook(
        project,
        script,
        "PreToolUse",
        hook_project.bash_payload(command, project),
        hook_project.hook_env(project, "refusals", tmp),
    )
    output: dict[str, Any] = json.loads(done.stdout) if done.stdout.strip() else {}
    answer = output.get("hookSpecificOutput") or {}
    denied = answer.get("permissionDecision") == "deny"
    return str(answer["permissionDecisionReason"]) if denied else done.stderr


@pytest.mark.parametrize(
    "reason",
    [
        "git would write in /srv/a, outside this checkout (/srv/b).",
        "Cannot check Git workspace ownership: no such folder",
    ],
)
def test_names_the_workspace_guard_from_a_reason_that_no_fixture_gives(reason: str) -> None:
    assert refusals.hook_of(reason) == "workspace-guard"


@pytest.mark.parametrize("hook_id", BASH_GUARDS)
def test_names_the_guard_from_each_reason_that_it_gives(hook_id: str, tmp_path: Path) -> None:
    hook = next(hook for hook in MANIFEST["hook"] if hook["id"] == hook_id)
    project = hook_project.make_project(tmp_path / "work" / "project")
    script = str(Path(hook["script"]).relative_to("hooks"))
    wrong: list[tuple[str, str]] = []
    for fixture in hook["fixture"]:
        if fixture["expect"] != "deny" or fixture.get("tool") != "Bash" or fixture.get("decoy"):
            continue
        reason = deny_reason(project, script, fixture["command"], tmp_path)
        if reason and hook_id not in refusals.hook_of(reason):
            wrong.append((refusals.hook_of(reason), reason))

    assert wrong == []
