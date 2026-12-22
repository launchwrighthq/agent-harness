#!/usr/bin/env python3
"""Refuse git calls that harm another session or lose work, and ask before `gh repo delete`.

`agent_harness.git_scan` finds each git and gh call of a Bash command. A call that only reads
passes in any shell form and any folder. A call that changes something runs only in the plain
form, in the main checkout of the project, in a worktree that the session owns, or in a
repository of `harness.workspace.repos`. The project is the one that holds this file, never a
folder that the payload names. The guard stops accidents by cooperating agents and is no sandbox.
docs/hooks.md, "Git commands", gives the verdicts.
"""

from __future__ import annotations

import fnmatch
import functools
import itertools
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from agent_harness import HarnessError, hookio, lost_work  # noqa: E402
from agent_harness.git_reads import long_flag, read_only  # noqa: E402
from agent_harness.git_scan import (  # noqa: E402
    APPENDED,
    UNKNOWN,
    Call,
    deletes_repository,
    known_values,
    scan,
)
from agent_harness.shell_tokens import ASSIGNMENT, Token, home_path, literal  # noqa: E402

# Flags that make a git subcommand run a program or write a file, per subcommand. A long flag also
# matches its abbreviation and its `=value` form. A short flag also matches inside a bundle such
# as `-qu`, and with an attached value such as `-ux`.
REFUSED_FLAGS = {
    "fetch": ("--upload-pack", "--exec", "-u"),
    "pull": ("--upload-pack", "--exec", "-u"),
    "ls-remote": ("--upload-pack", "--exec", "-u"),
    "clone": ("--upload-pack", "-u"),
    "grep": ("--open-files-in-pager", "-O"),
    "log": ("--output", "--ext-diff"),
    "diff": ("--output", "--ext-diff"),
    "show": ("--output", "--ext-diff"),
    "whatchanged": ("--output", "--ext-diff"),
    "diff-files": ("--output", "--ext-diff"),
    "diff-index": ("--output", "--ext-diff"),
    "diff-tree": ("--output", "--ext-diff"),
    "range-diff": ("--output", "--ext-diff"),
    "stash": ("--output", "--ext-diff"),
}
# The `git fetch` and `git pull` flags that bring more refspecs, and those that take the next
# word as their value.
REFSPEC_FLAGS = ("--stdin", "--refmap")
FETCH_VALUES = (
    "--depth",
    "--deepen",
    "--shallow-since",
    "--shallow-exclude",
    "--jobs",
    "--negotiation-tip",
    "--server-option",
    "--filter",
    "--recurse-submodules-default",
    "--submodule-prefix",
    "--strategy",
    "--strategy-option",
)
# The subcommands that take a repository URL. The `ext::` transport runs a program.
URL_TAKERS = {"remote", "fetch", "pull", "push", "clone", "ls-remote", "archive", "submodule"}
PROGRAM_TRANSPORT = re.compile(r"(^|=)ext::", re.IGNORECASE)
# The `git worktree` commands that change one worktree. Each may name only the caller's own.
WORKTREE_CHANGES = {"remove", "move", "lock", "unlock", "repair"}
# The name of a new worktree folder.
WORKTREE_NAME = re.compile(r"[A-Za-z0-9._-]+")
# The `git clone` flags that are refused outright. `clone_refusal` checks `-c` and `--config`.
CLONE_REFUSED = ("--template", "--separate-git-dir", "--reference", "--reference-if-able")
# The keys `git -c` may set when `workspace.gitConfigAllow` is not set. A `*` matches any rest of
# the key. Git compares section and key names without case, so both sides are lowercased. `diff`
# and `format` are named key by key: `diff.orderFile` and `format.signatureFile` read a file.
DEFAULT_CONFIG_ALLOW = (
    "user.name",
    "user.email",
    "color.*",
    "core.pager",
    "core.quotepath",
    "advice.*",
    "diff.algorithm",
    "diff.colormoved",
    "diff.colormovedws",
    "diff.context",
    "diff.indentheuristic",
    "diff.interhunkcontext",
    "diff.mnemonicprefix",
    "diff.noprefix",
    "diff.relative",
    "diff.renamelimit",
    "diff.renames",
    "diff.statgraphwidth",
    "log.*",
    "format.pretty",
    "format.numbered",
    "format.subjectprefix",
    "format.signoff",
    "merge.conflictstyle",
    "pull.rebase",
    "init.defaultbranch",
)
# Keys that run a program. No allowlist pattern admits them: `diff.external=git stash` would turn
# the read-only `git diff` into a stash.
COMMAND_KEY = re.compile(r"^diff\.external$|\.(command|textconv|cmd)$")
# The pagers `core.pager` may name: a pager is a program too.
SAFE_PAGER = re.compile(r"^(cat|more|less(\s+-[A-Za-z]+)*)?$")
# The only variables that may stand in front of a git change, plus `LC_*`.
ENV_ALLOW = frozenset(
    {
        "GIT_AUTHOR_NAME",
        "GIT_AUTHOR_EMAIL",
        "GIT_AUTHOR_DATE",
        "GIT_COMMITTER_NAME",
        "GIT_COMMITTER_EMAIL",
        "GIT_COMMITTER_DATE",
        "LANG",
        "TZ",
        "NO_COLOR",
        "TERM",
        "GIT_TERMINAL_PROMPT",
    }
)
LOCALE = re.compile(r"^LC_[A-Z_]+$")
# Variables that make git run a program or read other configuration, so not even a read passes.
RUNS_PROGRAM = re.compile(
    r"GIT_(PAGER|EDITOR|SEQUENCE_EDITOR|SSH|SSH_COMMAND|ASKPASS|EXTERNAL_DIFF|PROXY_COMMAND"
    r"|EXEC_PATH|TEMPLATE_DIR|TRACE\w*)|(LD|DYLD)_\w+|LESS\w*|PAGER|EDITOR|VISUAL|HOME"
    r"|XDG_CONFIG_HOME|SSH_ASKPASS|BASH_ENV"
)
# Variables that move git to another repository or index. A change refuses them too.
MOVES_REPOSITORY = re.compile(
    r"GIT_(DIR|WORK_TREE|COMMON_DIR|INDEX_FILE|OBJECT_DIRECTORY|NAMESPACE"
    r"|ALTERNATE_OBJECT_DIRECTORIES)"
)
# The global git options that move git to another repository. The first four take a value.
ELSEWHERE = ("--git-dir", "--work-tree", "--namespace", "--super-prefix", "--bare")
# Pathspecs that name the whole checkout.
WHOLE_TREE = {":/", ":", "*"}

ASK_DELETE = (
    "`gh repo delete` removes the repository with its issues, releases and settings, and nothing "
    "in it can be restored from here. Allow it only when you want that repository gone."
)


class Refused(ValueError):
    """A git command this guard refuses. Its message is the whole reason."""


CONFIG = hookio.hook_config("workspace-guard", __file__)
LAND = hookio.harness_value(CONFIG, "landCommand") or "the land command"
WORKSPACE = hookio.harness_value(CONFIG, "workspace") or {}
WORKTREES_ONLY = bool(WORKSPACE.get("worktreesOnly"))
CONFIG_ALLOW = tuple(
    str(p).lower()
    for p in (
        WORKSPACE["gitConfigAllow"]
        if isinstance(WORKSPACE.get("gitConfigAllow"), list)
        else DEFAULT_CONFIG_ALLOW
    )
)
# Other repositories of the operator where git may change state, such as a client library beside
# the project.
# An entry with `*`, `?` or `[` is a pattern for the main checkout (`glob_repo`). A relative
# entry starts at the main checkout of the project (`trusted_repo`).
REPOS = WORKSPACE.get("repos")
TRUSTED_REPOS = tuple(
    os.path.expanduser(p)
    for p in (REPOS if isinstance(REPOS, list) else [])
    if isinstance(p, str) and p
)
GLOB = re.compile(r"[*?\[]")


def git(cwd: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(cwd), *args],
        capture_output=True,
        text=True,
        check=True,
        timeout=5,
    )
    return done.stdout.strip()


def checkout(cwd: Path) -> Path:
    return Path(git(cwd, "rev-parse", "--show-toplevel")).resolve()


def project_root() -> Path:
    """The checkout that holds this hook: three levels above `.claude/agent-harness/hooks/`.

    `CLAUDE_PROJECT_DIR` and the payload cannot move it. A copy outside the installed layout
    (the package source) takes the top of the Git checkout it sits in.
    """
    here = Path(os.path.abspath(__file__)).parent
    if here.parts[-3:] == hookio.INSTALLED_HOOKS:
        return here.parents[2].resolve()
    return checkout(here)


def config_key_refusal(setting: str) -> str | None:
    """Why `git -c <setting>` is refused, or None for an allowlisted key."""
    key, _, value = setting.partition("=")
    key = key.lower()
    allowed = any(fnmatch.fnmatchcase(key, pattern) for pattern in CONFIG_ALLOW)
    if COMMAND_KEY.search(key) or (key == "core.pager" and not SAFE_PAGER.match(value.strip())):
        allowed = False
    if allowed:
        return None
    return (
        f"Do not set the Git config key `{key}` in an agent command. `git -c` and "
        "`git clone --config` may set only the keys in `harness.workspace.gitConfigAllow` of the "
        "config, and never a key that runs a program."
    )


def env_allowed(name: str) -> bool:
    return name in ENV_ALLOW or bool(LOCALE.match(name))


def env_refusal(name: str) -> str:
    return (
        f"Do not set {name} in a command that runs git: it can make Git, or a program it starts, "
        "run or read something else. In front of a git change, only "
        f"{', '.join(sorted(ENV_ALLOW))} and LC_* may stand."
    )


def split_call(words: tuple[Token, ...]) -> tuple[list[Token], list[Token], str | None]:
    """The git arguments from the subcommand on, each `-C` path, and the option that moves git to
    another repository.

    Raises Refused for a computed subcommand, a refused `-c` key and an option that makes git run
    other programs.
    """
    rest = list(words)
    moves: list[Token] = []
    elsewhere: str | None = None
    while rest:
        if not literal(rest[0]):
            raise Refused(
                f"workspace-guard cannot tell which command `git {rest[0].text}` runs. Write the "
                "git subcommand, and each option before it, literally."
            )
        if not rest[0].text.startswith("-"):
            break
        flag = rest.pop(0).text
        if flag in ("-C", "-c"):
            if not rest:
                raise Refused(f"`git {flag}` needs a value.")
            value = rest.pop(0)
            if flag == "-C":
                moves.append(value)
            elif not literal(value):
                raise Refused(f"Write the value of `git -c {value.text}` literally.")
            elif refusal := config_key_refusal(value.text):
                raise Refused(refusal)
        elif flag.startswith("-c"):
            if refusal := config_key_refusal(flag[2:]):
                raise Refused(refusal)
        elif flag.startswith("--config-env"):
            raise Refused("Do not set Git configuration through --config-env in an agent command.")
        elif flag.startswith("-C"):
            moves.append(Token(text=flag[2:], bare=flag[2:]))
        elif flag.startswith("--exec-path="):
            raise Refused(
                "Do not set --exec-path in an agent command: it makes Git run programs from "
                "another folder."
            )
        elif flag.startswith(ELSEWHERE):
            elsewhere = flag
            if flag in ELSEWHERE[:4] and rest:
                rest.pop(0)
    return rest, moves, elsewhere


def path_text(word: Token) -> str:
    return os.path.expanduser(word.text) if home_path(word) else word.text


@functools.cache
def common_dir(directory: Path) -> Path:
    """The absolute common Git directory of the repository at `directory`."""
    return Path(git(directory, "rev-parse", "--path-format=absolute", "--git-common-dir")).resolve()


def trusted_repo(directory: Path, root: Path) -> Path | None:
    """The repository of `harness.workspace.repos` that `directory` is a folder of, or None.
    git at `directory` must use that repository, so a nested repository in it is no member. A
    relative entry starts at the main checkout of `root`, the same from each of its worktrees."""
    main = shared_checkout(root)
    for entry in (os.path.join(main, e) for e in TRUSTED_REPOS):
        if GLOB.search(entry):
            if (found := glob_repo(directory, entry)) is not None:
                return found
            continue
        repo = Path(entry).resolve()
        if not directory.is_relative_to(repo):
            continue
        try:
            same = common_dir(directory) == common_dir(repo)
        except (subprocess.SubprocessError, OSError):
            return None
        return repo if same else None
    return None


def glob_repo(directory: Path, pattern: str) -> Path | None:
    """The main checkout of the repository at `directory` when `pattern` matches it, or None.

    `*` matches across `/`, so `../*` takes a sibling repository at any depth. A repository that
    sits inside another checkout below the fixed part of the pattern (a vendored clone, a
    submodule) does not match.
    """
    parts = Path(pattern).parts
    fixed = len(list(itertools.takewhile(lambda part: not GLOB.search(part), parts)))
    base = Path(*parts[:fixed]).resolve()
    try:
        main = common_dir(directory).parent
    except (subprocess.SubprocessError, OSError):
        return None
    if not fnmatch.fnmatchcase(str(main), str(base.joinpath(*parts[fixed:]))):
        return None
    if any((p / ".git").exists() for p in main.parents if p.is_relative_to(base)):
        return None
    return main


def planned_worktree(directory: Path, root: Path) -> Path | None:
    """The main checkout of the listed repository whose `.claude/worktrees/<name>` is
    `directory`, a folder that does not exist yet, or None. An earlier git step of the command
    can make that worktree, so git there is judged as git in its repository."""
    home = directory.parent
    if (
        os.path.lexists(directory)
        or (home.parent.name, home.name) != (".claude", "worktrees")
        or not WORKTREE_NAME.fullmatch(directory.name)
    ):
        return None
    repo = home.parent.parent
    return repo if repo.is_dir() and trusted_repo(repo, root) == repo else None


def shared_checkout(root: Path) -> Path:
    """The main checkout of the repository of `root`. A session that starts in a worktree runs
    the hooks of that worktree, and its agents work in sibling worktrees of the same repository."""
    return common_dir(root).parent


def require_shared(directory: Path, root: Path) -> None:
    """Raise Refused unless git at `directory` uses the repository of `root`, the project root.

    The directory must sit in the shared checkout (the main checkout and its worktrees), and its
    common Git directory must be the one of `root`, so a nested repository is refused too.
    """
    if trusted_repo(directory, root) is not None:
        return
    common = common_dir(root)
    shared = common.parent
    why = (
        "A git change there can harm work that this project does not own. "
        "Change git state only inside this checkout and its worktrees."
    )
    if not directory.is_relative_to(shared):
        raise Refused(f"git would write in {directory}, outside this checkout ({shared}). {why}")
    try:
        theirs = common_dir(directory)
    except (subprocess.SubprocessError, OSError) as error:
        raise Refused(
            f"git would write in {directory}, which is not a directory of this repository. {why}"
        ) from error
    if theirs != common:
        raise Refused(
            f"git would write in {directory}, a nested repository ({theirs}), not this one "
            f"({common}). {why}"
        )


def clone_refusal(rest: list[str]) -> str | None:
    """Why the arguments of `git clone` are refused, or None.

    `--template` copies hooks into the new repository, and `--separate-git-dir` and `--reference`
    move its Git directory or objects to another place. Each `-c` and `--config` key must pass the
    allowlist of `git -c`. A short `-c` may stand in a bundle (`-qc`) and hold its value (`-ckey`).
    """
    words = iter(rest)
    for arg in words:
        if hit := long_flag(arg, CLONE_REFUSED):
            return (
                f"Do not pass `{arg}` to `git clone` in an agent command: `{hit}` puts hooks, the "
                "Git directory or the objects of the new repository in another place."
            )
        setting = None
        if long_flag(arg, ("--config",)):
            setting = arg.split("=", 1)[1] if "=" in arg else next(words, None)
        elif found := re.match(r"^-[A-Za-z0-9]*c(.*)$", arg):
            setting = found.group(1) or next(words, None)
        else:
            continue
        if setting is None:
            return f"Do not pass `{arg}` to `git clone` without a config value."
        if refusal := config_key_refusal(setting):
            return refusal
    return None


def flag_refusal(args: list[str]) -> str | None:
    """Why a flag in REFUSED_FLAGS of the subcommand, or a `git clone` flag, is refused, or None.

    A `--` can be the value of the option before it (`git grep -e -- -O`), so the words after it
    are checked too. A path that looks like a refused flag is refused as well.
    """
    if not args:
        return None
    sub, *rest = args
    refused = REFUSED_FLAGS.get(sub, ())
    for arg in rest:
        hit = long_flag(arg, refused)
        if hit is None and arg.startswith("-") and not arg.startswith("--"):
            hit = next(
                (f for f in refused if len(f) == 2 and re.match(rf"^-[A-Za-z0-9]*{f[1]}", arg)),
                None,
            )
        if hit:
            return (
                f"Do not pass `{arg}` to `git {sub}` in an agent command: `{hit}` makes Git run "
                "a program or write a file. workspace-guard checks every argument, also after "
                "`--`, so a path with this name is refused too."
            )
    if sub in URL_TAKERS and (url := next((a for a in rest if PROGRAM_TRANSPORT.search(a)), None)):
        return f"Do not pass `{url}` to `git {sub}` in an agent command: `ext::` runs a program."
    if sub == "clone":
        return clone_refusal(rest)
    return None


def refspecs(rest: list[str]) -> list[str] | None:
    """The refspecs in the arguments of `git fetch` or `git pull`, or None when an option brings
    more of them. The first operand is the repository, which may be `host:path`."""
    operands: list[str] = []
    words = iter(rest)
    for arg in words:
        if long_flag(arg, REFSPEC_FLAGS):
            return None
        if (long_flag(arg, FETCH_VALUES) and "=" not in arg) or arg in ("-j", "-o", "-s", "-X"):
            next(words, None)
        elif not arg.startswith("-"):
            operands.append(arg)
    return operands[1:]


def refspec_moves(sub: str, rest: list[str]) -> bool:
    """True when `git fetch` or `git pull` writes a local ref other than a remote-tracking one: a
    refspec `src:dst` writes `dst` as `update-ref` does."""
    if sub not in ("fetch", "pull"):
        return False
    specs = refspecs(rest)
    if specs is None:
        return True
    targets = [spec.split(":", 1)[1] for spec in specs if ":" in spec]
    return any(target and not target.startswith("refs/remotes/") for target in targets)


def fetch_refusal(words: list[Token], call: Call) -> str | None:
    """Why a `git fetch` with computed words is refused, or None.

    A variable that the command sets stands for each of its values. Of the other computed words,
    only one that can be a refspec counts, and a refspec that writes `refs/remotes/` passes.
    """
    choices: list[list[list[str]]] = []
    for word in words[1:]:
        values = known_values(word.text, call.values) if word.dynamic else []
        known = bool(values) and not any("$" in value or "`" in value for value in values)
        choices.append([value.split() for value in values] if known else [[word.text]])
    for picked in itertools.product(*choices):
        rest = list(itertools.chain.from_iterable(picked))
        if refspec_moves("fetch", rest):
            return f"Never move a branch ref alone. Run `{LAND}` from your worktree."
        specs = [*(refspecs(rest) or []), *(arg for arg in rest if arg == APPENDED.text)]
        for spec in specs:
            if ("$" in spec or "`" in spec) and ":refs/remotes/" not in spec:
                shown = "that a runner appends" if spec == APPENDED.text else f"`{spec}`"
                return (
                    f"workspace-guard cannot tell which ref `git fetch` writes with the refspec "
                    f"{shown}. Write each refspec literally, or fetch with no refspec."
                )
    return None


def names_repository(word: str, cwd: Path, common: Path) -> bool:
    """True when `word` is a path or `file://` URL of a folder of the repository whose common
    Git directory is `common`. A push there, or through a remote with that URL, moves a ref."""
    path = word.removeprefix("file://")
    if word.startswith("-") or (path not in (".", "..") and "/" not in path):
        return False
    folder = (cwd / path).resolve()
    try:
        return folder.is_dir() and common_dir(folder) == common
    except (subprocess.SubprocessError, OSError):
        return False


def owned(target: Path, shared: Path, session: str | None) -> bool:
    """True when `target` is a worktree in `.claude/worktrees/` of its repository whose
    `lw-owner` file, which `ah worktree add` and `ah worktree claim` write in its private Git
    folder, names `session`. A main checkout is never owned."""
    if session is None or not target.is_relative_to(shared / ".claude" / "worktrees"):
        return False
    try:
        marker = Path(git(target, "rev-parse", "--absolute-git-dir")) / "lw-owner"
        return marker.read_text(encoding="utf-8").strip() == session
    except (subprocess.SubprocessError, OSError):
        return False


def always_refused(args: list[str]) -> str | None:
    """Why `git <args>` is refused in every folder and every form, or None."""
    sub, *rest = args
    if refspec_moves(sub, rest):
        return f"Never move a branch ref alone. Run `{LAND}` from your worktree."
    if sub == "reflog":
        return "Never expire or delete reflog entries: they are how lost work is found again."
    if sub == "stash":
        return "Never stash: every worktree shares the stash stack."
    if sub == "add" and any(
        x in ("-A", "--all", ".", ":/", "*") or (x.startswith("-") and "A" in x) for x in rest
    ):
        return "Stage the named files you changed; never stage the whole checkout."
    return None


def reason(
    args: list[str], cwd: Path, own: Path, after_other: bool, session: str | None = None
) -> str | None:
    """Why the change `git <args>` in `cwd` is refused, by the rules of ownership, or None."""
    sub, *rest = args
    target = checkout(cwd)
    common = Path(git(target, "rev-parse", "--path-format=absolute", "--git-common-dir")).resolve()
    shared = common.parent
    if sub == "worktree" and rest and rest[0] == "add":
        values = iter(rest[1:])
        for value in values:
            if value in ("-b", "-B"):
                next(values)
            elif not value.startswith("-"):
                path = (cwd / value).resolve()
                if not path.is_relative_to(shared / ".claude/worktrees"):
                    return "Create worktrees under the shared checkout .claude/worktrees directory."
                return None
        return "Name the new worktree path."
    if sub == "worktree" and (not rest or rest[0] in ("list", "prune")):
        return None
    if (
        sub == "worktree"
        and rest[0] in WORKTREE_CHANGES
        and (refusal := worktree_refusal(rest, cwd, target, shared, after_other))
    ):
        return refusal
    if sub == "branch" and not any(
        x.startswith("-") and any(c in x for c in "fmdDM") for x in rest
    ):
        return None
    if sub == "config":
        return "Do not change shared Git configuration from an agent command."
    moves_ref = sub == "branch" and any(x in rest for x in ("-f", "-M", "--force"))
    if sub == "update-ref" or (moves_ref and not lost_work.deletes_branch(rest)):
        return f"Never move a branch ref alone. Run `{LAND}` from your worktree."
    if sub == "push" and any(names_repository(x, cwd, common) for x in rest):
        return f"Run `{LAND}` to update the local base branch; do not push into a checkout by hand."
    if sub == "remote" and any(names_repository(x, cwd, common) for x in rest):
        return (
            "Do not add a remote that names this repository: a push to it moves a branch ref "
            f"alone. Run `{LAND}` to update the local base branch."
        )
    if common != common_dir(own):
        return None  # A repository of `harness.workspace.repos`: its own rules govern it.
    if (target != own and not owned(target, shared, session)) or (
        WORKTREES_ONLY and target == shared
    ):
        return (
            f"Mutate only your own worktree. Run `{LAND}` to update the local base branch. A "
            "worktree that `ah worktree add` or `ah worktree claim` made for this session is yours "
            "from any checkout."
        )
    if sub in ("restore", "checkout") and any(
        path in WHOLE_TREE or (cwd / path).is_dir() for path in rest if not path.startswith("-")
    ):
        return "Restore only named files you own, never a directory."
    return None


def worktree_refusal(
    rest: list[str], cwd: Path, own: Path, shared: Path, after_other: bool
) -> str | None:
    """Why a `git worktree` change is refused, or None when each path it names is `own`.

    `after_other` is True when a step that is not git runs before this one in the command.
    """
    verb, *args = rest
    paths: list[str] = []
    values = iter(args)
    for arg in values:
        if arg == "--reason":
            next(values, None)
        elif not arg.startswith("-"):
            paths.append(arg)
    if verb == "move":
        if len(paths) != 2:
            return "Name the worktree and its new path in `git worktree move`."
        if refusal := move_target_refusal(paths.pop(), cwd, shared, after_other):
            return refusal
    for path in paths:
        if not exact_path(path, cwd, own):
            return (
                f"`git worktree {verb} {path}` does not name your own worktree by its exact path. "
                f"Write `git worktree {verb} {own}`: no `..`, no link and no short name."
            )
    return None


def exact_path(arg: str, cwd: Path, own: Path) -> bool:
    """True when `arg` is the path of `own` as written: absolute or from `cwd`, with no `..`,
    no link in any part, and nothing that resolving would change."""
    lexical = Path(os.path.normpath(cwd / arg))
    return (
        ".." not in Path(arg).parts
        and lexical == own
        and lexical == lexical.resolve()
        and not any(part.is_symlink() for part in (lexical, *lexical.parents))
    )


def move_target_refusal(target: str, cwd: Path, shared: Path, after_other: bool) -> str | None:
    """Why `git worktree move` may not put a worktree at `target`, or None.

    The target is a new folder right in `.claude/worktrees` of the shared checkout, written with
    no `..`, and no part of that folder is a link. A step before the move could create the
    target or a link, so the move runs first or after git steps only.
    """
    folder = shared / ".claude" / "worktrees"
    home = folder.resolve()
    lexical = Path(os.path.normpath(cwd / target))
    parent = lexical.parent
    if after_other:
        return "Run `git worktree move` before any step that is not git in its command."
    if (shared / ".claude").is_symlink() or folder.is_symlink():
        return f"Do not move a worktree into {folder}: a part of that folder is a link."
    if (
        ".." in Path(target).parts
        or parent != home
        or parent.resolve() != home
        or not WORKTREE_NAME.fullmatch(lexical.name)
        or os.path.lexists(lexical)
        or str(lexical) != os.path.join(os.path.realpath(parent), lexical.name)
    ):
        return (
            f"Move a worktree only to a new folder right in {home}, written with no `..`, with a "
            "name of letters, digits, `.`, `_` and `-`."
        )
    return None


def message_values(args: list[Token]) -> set[int]:
    """The indexes of the message values of a commit, tag or merge, which bash may compute."""
    if args[0].text not in ("commit", "tag", "merge"):
        return set()
    found: set[int] = set()
    for k, word in enumerate(args):
        if word.text.startswith("--message=") or re.match(r"-m.", word.text):
            found.add(k)
        elif word.text == "--message" or re.fullmatch(r"-[A-Za-z]*m", word.text):
            found.add(k + 1)
    return found


def form_refusal(call: Call, args: list[Token]) -> str | None:
    """Why a change is not in the plain form, or None. The guard can judge no other form."""
    text = " ".join(word.text for word in args)
    alone = "Run that git step in a Bash call of its own, with literal arguments."
    if call.hidden:
        return (
            f"workspace-guard refused the git change `git {text}` inside {call.hidden}: it cannot "
            f"tell what the change reaches there. {alone}"
        )
    for name in sorted(call.names):
        if MOVES_REPOSITORY.fullmatch(name):
            return env_refusal(name)
    for word in call.prefix:
        found = ASSIGNMENT.match(word.bare)
        if found and not env_allowed(found.group(1)):
            return env_refusal(found.group(1))
        if not literal(word):
            return f"workspace-guard refused the computed value `{word.text}` before git. {alone}"
    messages = message_values(args)
    for k, word in enumerate(args):
        if k not in messages and not literal(word) and not home_path(word):
            return (
                f"workspace-guard refused the computed argument `{word.text}` of the git change "
                f"`git {args[0].text}`. {alone}"
            )
    if call.expanded is not None:
        return (
            f"workspace-guard refused a heredoc body that bash expands, for `git {args[0].text}`. "
            f"Quote the delimiter: <<'{call.expanded}'."
        )
    return None


class Workspace:
    """The checkout that the command starts in, and what its git steps did so far."""

    def __init__(self, cwd: Path, session: str | None) -> None:
        self.cwd = cwd
        self.session = session
        # The refs that earlier steps delete, by the Git directory of their repository.
        self.gone: dict[Path, frozenset[str]] = {}

    @functools.cached_property
    def root(self) -> Path:
        return project_root()

    @functools.cached_property
    def own(self) -> Path:
        """The checkout of the session. Raises Refused outside the project."""
        shared = shared_checkout(self.root)
        if not self.cwd.is_relative_to(shared) and trusted_repo(self.cwd, self.root) is None:
            raise Refused(
                f"git would change a repository from {self.cwd}, outside this project ({shared}) "
                "and its worktrees. Change git state only there, or in a repository that "
                "`harness.workspace.repos` lists."
            )
        return checkout(self.cwd)

    def refusal(self, args: list[str], start: Path, moves: list[str], after: bool) -> str | None:
        """Why the change `git <args>` is refused from the folder `start`, or None."""
        own = self.own
        folder = functools.reduce(lambda at, move: (at / move).resolve(), moves, start)
        planned = planned_worktree(folder, self.root)
        folder = planned or folder
        require_shared(folder, self.root)
        if denied := reason(args, folder, own, after, self.session):
            return denied
        if planned:
            return None
        common = common_dir(folder)
        gone = self.gone.get(common, frozenset())
        if lost := lost_work.refusal(args, folder, gone):
            return lost
        self.gone[common] = gone | lost_work.deleted_refs(folder, args)
        return None


def git_refusal(call: Call, workspace: Workspace) -> str | None:
    """Why one git call is refused, or None."""
    words, moves, elsewhere = split_call(call.words)
    args = [path_text(word) for word in words]
    if refusal := flag_refusal(args):
        return refusal
    if name := next((n for n in sorted(call.names) if RUNS_PROGRAM.fullmatch(n)), None):
        return env_refusal(name)
    if read_only(args):
        return None
    if refusal := always_refused(args):
        return refusal
    if args[0] == "fetch":
        return fetch_refusal(words, call)
    if refusal := form_refusal(call, words):
        return refusal
    if elsewhere:
        return f"Use a worktree path with git -C, not an alternate Git directory (`{elsewhere}`)."
    if UNKNOWN in call.folders or not all(literal(m) or home_path(m) for m in moves):
        return (
            f"workspace-guard cannot tell in which folder `git {' '.join(args)}` runs. Write the "
            "path of the `cd` or the `git -C` before it literally, in a Bash call of its own."
        )
    for start in sorted(folder for folder in call.folders if folder is not UNKNOWN):
        paths = [path_text(move) for move in moves]
        if refusal := workspace.refusal(args, start, paths, call.after_other):
            return refusal
    return None


def check_command(command: str, cwd: Path, session: str | None = None) -> tuple[str, str] | None:
    """The decision and its reason for the command when it runs in `cwd`, or None to pass it."""
    found = scan(command, cwd)
    if any(name.startswith("GIT_CONFIG") for name in found.names):
        return "deny", (
            "Do not set Git configuration through GIT_CONFIG* variables in an agent command."
        )
    if found.unparsed:
        return "deny", (
            f"workspace-guard cannot parse this command ({found.unparsed}), so it cannot check its "
            "Git use. Balance its quotes, or put the text in a file and pass the file."
        )
    if found.computed:
        return "deny", (
            f"workspace-guard cannot tell what `{found.computed[0]}` runs, and it can be git. Name "
            "the command literally."
        )
    workspace = Workspace(cwd, session)
    for call in found.calls:
        if call.program == "git" and (refusal := git_refusal(call, workspace)):
            return "deny", refusal
    if any(call.program == "gh" and deletes_repository(call.words) for call in found.calls):
        return "ask", ASK_DELETE
    return None


def check(payload: dict[str, Any]) -> tuple[str, str] | None:
    if payload.get("tool_name") not in ("Bash", "exec_command", "shell_command"):
        return None
    fields = payload.get("tool_input") or {}
    command = fields.get("command", fields.get("cmd", ""))
    cwd = Path(fields.get("workdir") or payload.get("cwd") or Path.cwd()).resolve()
    session = payload.get("session_id")
    return check_command(command, cwd, session if isinstance(session, str) and session else None)


def main() -> int:
    try:
        verdict = check(json.load(sys.stdin))
    except Refused as error:
        verdict = "deny", str(error)
    except HarnessError as error:
        verdict = "deny", f"workspace-guard refused the command: {error}"
    except (ValueError, IndexError, StopIteration, OSError, subprocess.SubprocessError) as error:
        verdict = "deny", f"Cannot check Git workspace ownership: {error}"
    if verdict:
        hookio.decide(*verdict)
    return 0


if __name__ == "__main__":
    sys.exit(main())
