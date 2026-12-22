"""workspace-guard refuses a git command that would lose work, and names what would be lost."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "support"))

import hook_project
import submodule

HOOK = "workspace-guard.py"
RESETS = ["git reset --hard", "git reset --hard HEAD", "git checkout -f", "git checkout -qf main"]
SWITCHES = ["git switch --discard-changes main", "git switch -f main"]
PREFIXED = ["timeout 60 git reset --hard", "nohup nice -n 5 git reset --hard"]
# Each first step deletes the ref that alone keeps the commit of the branch `name`.
LAST_KEEPER_GOES = [
    ("sent", "git push origin --delete sent"),
    ("sent", "git push -d origin sent"),
    ("sent", "git push origin :sent"),
    ("sent", "git push origin :refs/heads/sent"),
    ("sent", "git push git@example.com:o/r.git --delete sent"),
    ("sent", "git branch -dr origin/sent"),
    ("sent", "git remote remove origin"),
    ("tagged", "git tag -d keep"),
    ("twin", "git branch -D twin-copy"),
]


def git(cwd: Path, *args: str) -> str:
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    done = subprocess.run(
        ["git", "-C", str(cwd), *identity, *args], capture_output=True, text=True, check=True
    )
    return done.stdout.strip()


def commit(cwd: Path, name: str) -> str:
    """Commit a new file `name`, and return the short hash."""
    (cwd / name).write_text("one\n", encoding="utf-8")
    git(cwd, "add", name)
    git(cwd, "commit", "--quiet", "-m", f"add {name}")
    return git(cwd, "rev-parse", "--short", "HEAD")


def answer(project: Path, command: str, cwd: Path | None = None) -> tuple[str, str]:
    """The decision for `command`, and its reason."""
    payload = hook_project.bash_payload(command, cwd or project)
    done = hook_project.run_hook(project, HOOK, "PreToolUse", payload)
    if hook_project.decision(done) == "silent":
        return "silent", ""
    output = json.loads(done.stdout)["hookSpecificOutput"]
    return output["permissionDecision"], output["permissionDecisionReason"]


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "project"
    root.mkdir()
    git(root, "init", "--quiet", "--initial-branch=main")
    (root / ".gitignore").write_text("/.claude/\nignored/\n", encoding="utf-8")
    git(root, "add", ".gitignore")
    commit(root, "a.txt")
    return hook_project.install_hooks(root)


@pytest.fixture
def tree(project: Path) -> Path:
    path = project / ".claude" / "worktrees" / "own"
    git(project, "worktree", "add", "--quiet", "-b", "own", str(path))
    return path


@pytest.mark.parametrize("command", RESETS + SWITCHES + PREFIXED)
def test_refuses_to_write_over_a_changed_tracked_file_only(command: str, project: Path) -> None:
    (project / "scratch.txt").write_text("notes\n", encoding="utf-8")
    clean = answer(project, command)
    (project / "a.txt").write_text("two\n", encoding="utf-8")

    decision, reason = answer(project, command)

    assert clean == ("silent", "")
    assert decision == "deny"
    assert "1 tracked file(s): a.txt." in reason
    assert "git restore --staged --worktree <file>" in reason


def test_counts_a_staged_new_file_as_a_tracked_file(project: Path) -> None:
    (project / "new.txt").write_text("new\n", encoding="utf-8")
    git(project, "add", "new.txt")

    decision, reason = answer(project, "git reset --hard")

    assert (decision, "new.txt" in reason) == ("deny", True)


def test_the_advice_for_a_staged_change_clears_the_way(project: Path) -> None:
    (project / "a.txt").write_text("two\n", encoding="utf-8")
    (project / "new.txt").write_text("new\n", encoding="utf-8")
    git(project, "add", "a.txt", "new.txt")
    advice = "git restore --staged --worktree"
    refused = answer(project, "git reset --hard")

    allowed = answer(project, f"{advice} a.txt new.txt")
    git(project, *advice.split()[1:], "a.txt", "new.txt")
    after = answer(project, "git reset --hard")

    assert (refused[0], advice in refused[1]) == ("deny", True)
    assert allowed == after == ("silent", "")


def test_lets_a_command_drop_the_change_of_a_named_file(project: Path) -> None:
    (project / "a.txt").write_text("two\n", encoding="utf-8")

    got = hook_project.verdicts(
        project, HOOK, ["git restore a.txt", "git checkout -f -- a.txt", "git reset a.txt"]
    )

    assert got == ["silent"] * 3


def test_removes_a_worktree_with_scratch_files_and_keeps_one_with_a_changed_tracked_file(
    project: Path, tree: Path
) -> None:
    command = f"git worktree remove --force {tree}"
    (tree / "scratch.txt").write_text("notes\n", encoding="utf-8")
    (tree / "ignored").mkdir()
    (tree / "ignored" / "x").write_text("x\n", encoding="utf-8")
    scratch = answer(project, command, tree)
    (tree / "a.txt").write_text("two\n", encoding="utf-8")

    decision, reason = answer(project, command, tree)
    short = answer(project, "git worktree remove -f .", tree)

    assert scratch == ("silent", "")
    assert (decision, "a.txt" in reason) == ("deny", True)
    assert short[0] == "deny"


def test_refuses_to_remove_a_worktree_whose_detached_head_alone_holds_a_commit(
    project: Path, tree: Path
) -> None:
    command = f"git worktree remove --force {tree}"
    git(tree, "switch", "--quiet", "--detach")
    held = answer(project, command, tree)
    lost = commit(tree, "b.txt")

    decision, reason = answer(project, command, tree)
    git(tree, "tag", "keep")
    tagged = answer(project, command, tree)

    assert held == tagged == ("silent", "")
    assert (decision, f"{lost} add b.txt" in reason) == ("deny", True)


def test_refuses_a_detached_worktree_whose_tag_an_earlier_step_deletes(
    project: Path, tree: Path
) -> None:
    git(tree, "switch", "--quiet", "--detach")
    commit(tree, "b.txt")
    git(tree, "tag", "keep")

    got = answer(project, f"git tag -d keep && git worktree remove --force {tree}", tree)

    assert (got[0], "add b.txt" in got[1]) == ("deny", True)


def test_refuses_to_remove_a_worktree_whose_submodule_would_lose_work(
    project: Path, tree: Path, tmp_path: Path
) -> None:
    command = f"git worktree remove --force {tree}"
    mod = submodule.add(tree, tmp_path)
    (mod / "scratch.txt").write_text("notes\n", encoding="utf-8")
    clean = answer(project, command, tree)
    (mod / "f.txt").write_text("two\n", encoding="utf-8")
    changed = answer(project, command, tree)
    git(mod, "commit", "--quiet", "-am", "only here")
    git(tree, "commit", "--quiet", "-am", "move mod")
    committed = answer(project, command, tree)

    assert clean == ("silent", "")
    assert (changed[0], "of the submodule `mod`: f.txt" in changed[1]) == ("deny", True)
    assert (committed[0], "only here" in committed[1]) == ("deny", True)
    assert "the submodule `mod`" in committed[1]


@pytest.mark.parametrize("flags", ["-D", "-d --force", "--delete -f", "-df"])
def test_refuses_to_delete_a_branch_that_alone_holds_a_commit(flags: str, project: Path) -> None:
    git(project, "branch", "merged")
    git(project, "switch", "--quiet", "-c", "work")
    lost = commit(project, "b.txt")
    git(project, "switch", "--quiet", "main")

    merged = answer(project, f"git branch {flags} merged")
    decision, reason = answer(project, f"git branch {flags} work")

    assert merged == ("silent", "")
    assert (decision, f"{lost} add b.txt" in reason) == ("deny", True)


def keep_branches(project: Path) -> None:
    """Three branches with a commit that one other ref keeps: a tag, a branch, a remote branch."""
    for name in ("tagged", "twin", "sent"):
        git(project, "switch", "--quiet", "-c", name, "main")
        commit(project, f"{name}.txt")
    git(project, "tag", "keep", "tagged")
    git(project, "branch", "twin-copy", "twin")
    git(project, "update-ref", "refs/remotes/origin/sent", "sent")
    git(project, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/sent")
    git(project, "switch", "--quiet", "main")


def test_refuses_a_branch_whose_last_other_ref_an_earlier_step_deletes(project: Path) -> None:
    keep_branches(project)
    commands = [f"{first} && git branch -D {name}" for name, first in LAST_KEEPER_GOES]
    free = [
        "git push fork --delete sent && git branch -D sent",
        "git push origin --delete other && git branch -D sent",
        "git push origin sent && git branch -D sent",
        "git tag -d other; git branch -D tagged",
    ]

    got = hook_project.verdicts(project, HOOK, commands + free)
    reason = answer(project, commands[0])[1]

    expected = [(c, "deny") for c in commands] + [(c, "silent") for c in free]
    assert list(zip(commands + free, got, strict=True)) == expected
    assert "after the earlier steps of this command" in reason


def test_tells_to_delete_the_branch_in_a_call_of_its_own_after_a_merge(project: Path) -> None:
    git(project, "switch", "--quiet", "-c", "work")
    commit(project, "b.txt")
    git(project, "switch", "--quiet", "main")

    decision, reason = answer(project, "git merge work && git branch -D work")
    git(project, "merge", "--quiet", "work")

    assert (decision, "in a Bash call of its own" in reason) == ("deny", True)
    assert answer(project, "git branch -D work") == ("silent", "")


def test_passes_a_branch_whose_commit_another_ref_holds(project: Path) -> None:
    keep_branches(project)

    alone = ["git branch -D tagged", "git branch -D twin", "git branch -D sent"]
    got = hook_project.verdicts(project, HOOK, [*alone, "git branch -D missing"])
    both = hook_project.verdicts(
        project,
        HOOK,
        ["git branch -D twin twin-copy", "git branch -D twin && git branch -D twin-copy"],
    )

    assert got == ["silent"] * 4
    assert both == ["deny"] * 2


def test_checks_a_listed_repository_too(tmp_path: Path) -> None:
    client = tmp_path / "client"
    client.mkdir()
    git(client, "init", "--quiet")
    commit(client, "a.txt")
    root = hook_project.make_project(tmp_path / "project")
    clean = answer(root, f"git -C {client} reset --hard")
    (client / "a.txt").write_text("two\n", encoding="utf-8")

    dirty = answer(root, f"git -C {client} reset --hard")

    assert (clean[0], dirty[0]) == ("silent", "deny")


def test_refuses_with_the_git_error_when_git_cannot_tell(project: Path) -> None:
    (project / ".git" / "index").write_bytes(b"not an index")

    decision, reason = answer(project, "git reset --hard")

    assert decision == "deny"
    assert "cannot tell what would be lost" in reason
    assert "index file" in reason


def test_a_deny_wins_over_the_question_and_the_question_names_the_loss(project: Path) -> None:
    both = answer(project, "gh repo delete o/r; git stash")
    asked = answer(project, "gh repo delete o/r")

    assert (both[0], "Never stash" in both[1]) == ("deny", True)
    assert (asked[0], "issues, releases and settings" in asked[1]) == ("ask", True)


def test_the_codex_adapter_refuses_each_repository_delete(project: Path) -> None:
    home = project / hook_project.INSTALLED
    hook_project.copy_tree(hook_project.PACKAGE / "codex", home / "codex")
    commands = [
        "gh repo delete o/r",
        "cd /srv && gh repo delete o/r",
        "for r in a b; do gh repo delete o/$r; done",
        "gh release delete v1",
    ]
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE_", "AH_"))}

    got = []
    reasons = []
    for command in commands:
        payload = {
            "cwd": str(project),
            "hook_event_name": "PreToolUse",
            "tool_name": "exec_command",
            "tool_input": {"cmd": command, "workdir": str(project)},
        }
        done = subprocess.run(
            [
                sys.executable,
                str(home / "codex" / "run-hook.py"),
                str(hook_project.INSTALLED / "hooks" / HOOK),
                "PreToolUse",
            ],
            cwd=project,
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            check=False,
            env=env,
        )
        got.append(hook_project.decision(done))
        reasons.append(done.stdout)

    assert got == ["deny", "deny", "deny", "silent"]
    assert ["reveal" in reason for reason in reasons] == [False] * 4
    assert "The user runs it themselves" in reasons[0]
