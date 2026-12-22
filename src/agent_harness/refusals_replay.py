"""Give refused commands to the installed guards again, for `ah refusals --replay`.

No command runs. Each guard gets the PreToolUse payload of the recorded call, with its folder and
its session, and answers as it does for a live call. The state files of the guards go to a
temporary folder.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from agent_harness import config
from agent_harness.install.plan import PlannedHook, interpreter_for
from agent_harness.install.project import installed_manifests, plan_for, require_lock
from agent_harness.refusals import Refusal

EVENT = "PreToolUse"
WORKERS = 4
TIMEOUT = 30


@dataclass(frozen=True)
class Answer:
    """`deny`, `ask`, `pass`, or `failed` for a guard that gave no verdict."""

    verdict: str
    hook: str = ""
    reason: str = ""


PASS = Answer("pass")


def guards(root: Path) -> list[PlannedHook]:
    """The installed hooks that run before a Bash call."""
    plan = plan_for(root, config.load(root), installed_manifests(root, require_lock(root)))
    return [
        hook
        for hook in plan.hooks
        if EVENT in hook.events
        and (hook.matcher in (None, "*") or re.fullmatch(hook.matcher or "", "Bash"))
    ]


def answer_of(hook: str, done: subprocess.CompletedProcess[str]) -> Answer:
    if done.returncode == 2:
        return Answer("deny", hook, done.stderr.strip())
    if done.returncode != 0:
        return Answer("failed", hook, f"exit {done.returncode}: {done.stderr.strip()}")
    if not done.stdout.strip():
        return PASS
    try:
        output = json.loads(done.stdout).get("hookSpecificOutput") or {}
    except (ValueError, AttributeError):
        return Answer("failed", hook, "its output is no JSON object")
    verdict = output.get("permissionDecision")
    if verdict not in ("deny", "ask"):
        return PASS
    return Answer(verdict, hook, str(output.get("permissionDecisionReason") or ""))


def _ask_guard(root: Path, hook: PlannedHook, refusal: Refusal, tmp: str) -> Answer:
    payload = {
        "session_id": refusal.session,
        "cwd": refusal.cwd,
        "hook_event_name": EVENT,
        "transcript_path": "",
        "tool_name": "Bash",
        "tool_input": {"command": refusal.command},
    }
    env = {
        **os.environ,
        "CLAUDE_PROJECT_DIR": str(root),
        "CLAUDE_CODE_SESSION_ID": refusal.session,
        "TMPDIR": tmp,
        "XDG_RUNTIME_DIR": tmp,
    }
    try:
        done = subprocess.run(
            [interpreter_for(hook.script), str(root / hook.script), EVENT],
            cwd=refusal.cwd if Path(refusal.cwd).is_dir() else root,
            env=env,
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            timeout=max(TIMEOUT, hook.timeout),
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return Answer("failed", hook.id, f"could not run: {type(error).__name__}")
    return answer_of(hook.id, done)


def judge(root: Path, hooks: Sequence[PlannedHook], refusal: Refusal, tmp: str) -> Answer:
    """The answer of the guards together: a deny wins, then a guard that failed, then an ask."""
    answers = []
    for hook in hooks:
        answer = _ask_guard(root, hook, refusal, tmp)
        if answer.verdict == "deny":
            return answer
        answers.append(answer)
    for verdict in ("failed", "ask"):
        for answer in answers:
            if answer.verdict == verdict:
                return answer
    return PASS


def replay(root: Path, refusals: Sequence[Refusal]) -> list[Answer]:
    """The answer of the guards installed at `root` for each refusal, in the same order."""
    hooks = guards(root)
    with (
        tempfile.TemporaryDirectory(prefix="ah-refusals-") as tmp,
        ThreadPoolExecutor(WORKERS) as pool,
    ):
        return list(pool.map(lambda refusal: judge(root, hooks, refusal, tmp), refusals))
