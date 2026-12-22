"""What a git command would drop: changes to tracked files, and commits that nothing else holds.

`workspace-guard` asks before a git call runs, and `ah worktree remove` before it deletes a
folder. An untracked or ignored file is no loss here. A staged new file is a tracked file.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from agent_harness import HarnessError

# How many files or commits a message names.
SHOWN = 5
# Refs that git deletes together with their worktree.
WORKTREE_REFS = ("refs/bisect/*", "refs/worktree/*", "refs/rewritten/*")
# The refs that keep a commit when a branch goes: other branches, tags and remote branches.
KEEPERS = ("refs/heads/*", "refs/tags/*", "refs/remotes/*")
# A symbolic ref to a remote branch. It keeps nothing when that branch goes.
REMOTE_HEADS = "refs/remotes/*/HEAD"
SHORT_DELETE = re.compile(r"-[A-Za-z]*[dD][A-Za-z]*")
# The `git push` options that take the next word as a value.
PUSH_VALUES = {"-o", "--push-option", "--repo", "--receive-pack", "--exec"}
# The mode of a submodule in the index.
SUBMODULE = "160000 "


def _git(cwd: Path, *args: str, missing: bool = False) -> str | None:
    """The output of a git read. With `missing`, exit 1 is the answer None.

    Raises HarnessError with the message of git, because an unknown loss is no safe answer.
    """
    try:
        done = subprocess.run(
            ["git", "-C", str(cwd), "--no-optional-locks", *args],
            capture_output=True,
            text=True,
            errors="replace",
            check=False,
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise HarnessError(f"cannot tell what would be lost in {cwd}: {error}") from error
    if missing and done.returncode == 1:
        return None
    if done.returncode != 0:
        raise HarnessError(
            f"cannot tell what would be lost in {cwd}: git {args[0]} failed: {done.stderr.strip()}"
        )
    return done.stdout


def tracked_changes(cwd: Path, *options: str) -> list[str]:
    """Each tracked file of the checkout at `cwd` with a change that no commit holds. `options`
    go to `git status`."""
    status = _git(cwd, "status", "--porcelain=v1", "-z", "-uno", *options)
    entries = iter((status or "").split("\0"))
    files: list[str] = []
    for entry in entries:
        if entry:
            files.append(entry[3:])
            if entry[0] in "RC" or entry[1] in "RC":
                next(entries, None)
    return files


def _commits(cwd: Path, *revisions: str) -> list[str]:
    listing = _git(cwd, "log", "--no-show-signature", "--no-color", "--format=%h %s", *revisions)
    return (listing or "").splitlines()


def submodules(cwd: Path) -> list[str]:
    """The path of each submodule with a checkout of its own in the checkout at `cwd`."""
    entries = (_git(cwd, "ls-files", "--stage", "-z") or "").split("\0")
    paths = {entry.split("\t", 1)[1] for entry in entries if entry.startswith(SUBMODULE)}
    return sorted(path for path in paths if (cwd / path / ".git").exists())


def unpushed_commits(cwd: Path) -> list[str]:
    """The commits of HEAD and of the local branches that no remote-tracking ref holds."""
    if _git(cwd, "rev-parse", "--verify", "--quiet", "HEAD", missing=True) is None:
        return []
    return _commits(cwd, "HEAD", "--branches", "--not", "--remotes")


def detached_commits(cwd: Path, gone: frozenset[str] = frozenset()) -> list[str]:
    """The commits that the detached HEAD of the worktree at `cwd` holds and no ref outside
    `gone` does."""
    if _git(cwd, "symbolic-ref", "--quiet", "HEAD", missing=True) is not None:
        return []
    excluded = [f"--exclude={ref}" for ref in (*WORKTREE_REFS, REMOTE_HEADS, *sorted(gone))]
    return _commits(cwd, "HEAD", "--not", *excluded, "--glob=refs/*")


def branch_commits(cwd: Path, name: str, gone: frozenset[str]) -> list[str]:
    """The commits of the local branch `name` that no other branch, tag or remote branch outside
    `gone` holds."""
    ref = f"refs/heads/{name}"
    if _git(cwd, "show-ref", "--verify", "--quiet", ref, missing=True) is None:
        return []
    # git forgets the exclusions after each `--glob`.
    excluded = [f"--exclude={other}" for other in sorted(gone | {ref, REMOTE_HEADS})]
    kept = [word for keeper in KEEPERS for word in (*excluded, f"--glob={keeper}")]
    return _commits(cwd, ref, "--not", *kept)


def listed(items: list[str]) -> str:
    more = len(items) - SHOWN
    return ", ".join(items[:SHOWN]) + (f" and {more} more" if more > 0 else "")


def changes_message(command: str, files: list[str], place: str = "") -> str:
    return (
        f"{command} would lose changes that no commit holds, in {len(files)} tracked "
        f"file(s){place}: {listed(files)}. Commit them first. To drop one on purpose, name the "
        "file: `git restore --staged --worktree <file>`."
    )


def detached_message(command: str, commits: list[str]) -> str:
    return (
        f"{command} would lose {len(commits)} commit(s) that no branch or tag holds: "
        f"{listed(commits)}. Keep them first with `git branch <name> HEAD` in that worktree."
    )


def submodule_loss(folder: Path, command: str, outer: str = "") -> str | None:
    """What the removal of the checkout `folder` would lose in its submodules, or None. The Git
    folder of a submodule goes with its worktree."""
    for path in submodules(folder):
        name = f"{outer}{path}"
        if files := tracked_changes(folder / path):
            return changes_message(command, files, f" of the submodule `{name}`")
        if commits := unpushed_commits(folder / path):
            return (
                f"{command} would lose {len(commits)} commit(s) of the submodule `{name}` that no "
                f"remote branch in it holds: {listed(commits)}. Push them from the submodule "
                f"first. To drop them on purpose, run `git submodule deinit -f {path}` in "
                f"{folder}."
            )
        if lost := submodule_loss(folder / path, command, f"{name}/"):
            return lost
    return None


def worktree_loss(folder: Path, command: str, gone: frozenset[str] = frozenset()) -> str | None:
    """What a forced removal of the worktree `folder` would lose, or None."""
    if lost := submodule_loss(folder, command):
        return lost
    # `submodule.<name>.ignore` can hide a moved submodule.
    if files := tracked_changes(folder, "--ignore-submodules=untracked"):
        return changes_message(command, files)
    if commits := detached_commits(folder, gone):
        return detached_message(command, commits)
    return None


def _long(arg: str, flag: str, shortest: str) -> bool:
    """True when `arg` is `flag` or an abbreviation of it with at least `shortest`."""
    return arg.startswith(shortest) and flag.startswith(arg)


def _forced(args: list[str]) -> bool:
    return any(_long(a, "--force", "--f") or re.fullmatch(r"-[A-Za-z]*f[A-Za-z]*", a) for a in args)


def deletes_branch(rest: list[str]) -> bool:
    """True for the arguments of a `git branch` that deletes local branches."""
    return any(_long(a, "--delete", "--d") or SHORT_DELETE.fullmatch(a) for a in rest)


def _remote_branches(rest: list[str]) -> bool:
    return any(_long(a, "--remotes", "--r") or re.fullmatch(r"-[A-Za-z]*r.*", a) for a in rest)


def forced_branches(cwd: Path, args: list[str]) -> list[str]:
    """The local branches that `git <args>` deletes without a merge check."""
    sub, rest = args[0], args[1:]
    unchecked = _forced(rest) or any(re.fullmatch(r"-[A-Za-z]*D[A-Za-z]*", a) for a in rest)
    if sub != "branch" or _remote_branches(rest) or not (deletes_branch(rest) and unchecked):
        return []
    return _branch_names(cwd, rest)


def _branch_names(cwd: Path, rest: list[str]) -> list[str]:
    """The branches that the arguments of a `git branch -d` name."""
    names: list[str] = []
    for name in (a for a in rest if not a.startswith("-") or a == "-"):
        if name == "-" or name.startswith("@{"):
            wanted = "@{-1}" if name == "-" else name
            name = (_git(cwd, "rev-parse", "--abbrev-ref", wanted) or "").strip()
        names.append(name)
    return names


def deleted_refs(cwd: Path, args: list[str]) -> set[str]:
    """The refs of the repository at `cwd` that keep no commit after `git <args>`, in full or as
    a pattern. A branch deleted on a remote takes its remote-tracking ref along."""
    sub, rest = args[0], args[1:]
    if sub == "push":
        return _pushed_deletes(rest)
    if sub == "remote" and rest[:1] in (["remove"], ["rm"]):
        return {f"refs/remotes/{name}/*" for name in rest[1:]}
    if sub not in ("branch", "tag") or not deletes_branch(rest):
        return set()
    if sub == "tag":
        return {f"refs/tags/{name}" for name in rest if not name.startswith("-")}
    space = "refs/remotes" if _remote_branches(rest) else "refs/heads"
    return {f"{space}/{name}" for name in _branch_names(cwd, rest)}


def _pushed_deletes(rest: list[str]) -> set[str]:
    """The remote-tracking refs that a `git push` with these arguments deletes."""
    operands: list[str] = []
    words = iter(rest)
    for word in words:
        if word in PUSH_VALUES:
            next(words, None)
        elif not word.startswith("-"):
            operands.append(word)
    deletes = any(_long(a, "--delete", "--de") or SHORT_DELETE.fullmatch(a) for a in rest)
    names = [spec.lstrip("+") for spec in operands[1:]]
    names = names if deletes else [name[1:] for name in names if name.startswith(":")]
    # A remote named by its URL can have any name here.
    remote = operands[0] if operands and re.fullmatch(r"[\w.-]+", operands[0]) else "*"
    branches = (name.removeprefix("refs/").removeprefix("heads/") for name in names)
    return {f"refs/remotes/{remote}/{name}" for name in branches if name}


def drops_changes(args: list[str]) -> bool:
    """True for a git call that writes over every changed file of its checkout."""
    sub, rest = args[0], args[1:]
    if sub == "reset":
        return any(_long(a, "--hard", "--h") for a in rest)
    if sub == "switch":
        return _forced(rest) or any(_long(a, "--discard-changes", "--di") for a in rest)
    names_files = "--" in rest and rest[-1] != "--"
    return sub == "checkout" and not names_files and _forced(rest)


def refusal(args: list[str], cwd: Path, gone: frozenset[str] = frozenset()) -> str | None:
    """Why `git <args>` in `cwd` would lose work, or None. `gone` names the refs that an earlier
    step of the same command deletes (`deleted_refs`)."""
    command = f"`git {' '.join(args)}`"
    if drops_changes(args):
        files = tracked_changes(cwd)
        return changes_message(command, files) if files else None
    if args[:2] == ["worktree", "remove"] and _forced(args[2:]):
        for path in (a for a in args[2:] if not a.startswith("-")):
            if (cwd / path).is_dir() and (lost := worktree_loss(cwd / path, command, gone)):
                return lost
        return None
    names = forced_branches(cwd, args)
    leaving = gone | {f"refs/heads/{name}" for name in names}
    after = " after the earlier steps of this command" if gone else ""
    for name in names:
        if commits := branch_commits(cwd, name, leaving):
            return (
                f"`git branch -D {name}` would lose {len(commits)} commit(s) that no other branch, "
                f"tag or remote branch holds{after}: {listed(commits)}. Merge the branch, or keep "
                f"the commits with `git tag <tag> {name}`. Then run the delete in a Bash call of "
                "its own: this look comes before the command, so it sees no merge or tag that the "
                "same command makes."
            )
    return None
