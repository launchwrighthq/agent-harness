"""Which git commands only read, by their arguments after the global options."""

from __future__ import annotations

import re
from collections.abc import Callable

ALWAYS = frozenset(
    {
        "annotate",
        "blame",
        "cat-file",
        "check-attr",
        "check-ignore",
        "check-mailmap",
        "check-ref-format",
        "cherry",
        "count-objects",
        "describe",
        "diff",
        "diff-files",
        "diff-index",
        "diff-tree",
        "for-each-ref",
        "fsck",
        "grep",
        "help",
        "log",
        "ls-files",
        "ls-remote",
        "ls-tree",
        "merge-base",
        "name-rev",
        "range-diff",
        "rev-list",
        "rev-parse",
        "shortlog",
        "show",
        "show-branch",
        "show-ref",
        "status",
        "var",
        "version",
        "whatchanged",
    }
)
# The `git config` options that read, that write, and that take a value.
CONFIG_READS = {"--get", "--get-all", "--get-regexp", "--get-urlmatch", "-l", "--list"}
CONFIG_WRITES = (
    "--add",
    "--unset",
    "--unset-all",
    "--replace-all",
    "--rename-section",
    "--remove-section",
    "--edit",
)
CONFIG_VALUES = ("--file", "--blob", "--type", "--default", "--comment")
# A config key: a section, an optional subsection and a name. Since git 2.46, a word with no `.`
# can be a subcommand such as `edit` or `unset`.
CONFIG_KEY = re.compile(r"^[A-Za-z][\w-]*(\.[^=\s]+)?\.[\w-]+$")
# The `git remote` forms that only read: no argument, `-v`, `show [name]` and `get-url <name>`.
REMOTE_READS = re.compile(
    r"^((-v|--verbose)|show( -n)?( [^-\s]\S*)?|get-url( --push| --all)* [^-\s]\S*)?$"
)
# The options that make `git branch` and `git tag` list names, those that only shape the list,
# and those of the second kind that take the next word as a value.
LISTS = {
    "-l",
    "--list",
    "--contains",
    "--no-contains",
    "--merged",
    "--no-merged",
    "--points-at",
}
SHAPES_LIST = {
    "--all",
    "--remotes",
    "--verbose",
    "--show-current",
    "--ignore-case",
    "--column",
    "--no-column",
    "--color",
    "--no-color",
    "--abbrev",
    "--no-abbrev",
    "--omit-empty",
    "--sort",
    "--format",
}
TAKES_VALUE = {"--sort", "--format"}
SHORT_LISTS = re.compile(r"-[ailqrv]+|-n\d*")
# The word after a subcommand that only reads with it. An empty text stands for no word. Only an
# option of VERB_OPTIONS may stand before that word: `git stash -m list` makes a stash.
READ_VERBS = {
    "bisect": {"log", "terms"},
    "bundle": {"verify", "list-heads"},
    "lfs": {"", "env", "ls-files", "status", "version"},
    "notes": {"", "list", "show"},
    "rerere": {"diff", "remaining", "status"},
    "sparse-checkout": {"list"},
    "stash": {"list", "show"},
    "submodule": {"", "status", "summary"},
    "worktree": {"list"},
}
VERB_OPTIONS = {"notes": ("--ref=",), "submodule": ("--quiet", "-q", "--cached")}


def long_flag(arg: str, flags: tuple[str, ...]) -> str | None:
    """The flag of `flags` that `arg` names in full, abbreviated or with `=value`, or None."""
    name = arg.split("=", 1)[0]
    if not arg.startswith("--") or len(name) <= 2:
        return None
    return next((f for f in flags if f.startswith(name)), None)


def read_only(args: list[str]) -> bool:
    """True for a git command that changes no state."""
    if not args:
        return True
    sub, *rest = args
    if sub in READ_VERBS:
        options = VERB_OPTIONS.get(sub, ())
        return next((a for a in rest if not a.startswith(options)), "") in READ_VERBS[sub]
    judge = JUDGES.get(sub)
    return judge(rest) if judge else sub in ALWAYS


def _config(rest: list[str]) -> bool:
    """True for a `git config` that only reads: `get`, `list`, a read option, or one key alone.

    A write option, abbreviated or not, makes it a write even beside a read option.
    """
    positional: list[str] = []
    reads = False
    words = iter(rest)
    for arg in words:
        if long_flag(arg, CONFIG_WRITES) or re.match(r"^-[A-Za-z]*e", arg):
            return False
        if arg in CONFIG_READS:
            reads = True
        elif arg == "-f" or (long_flag(arg, CONFIG_VALUES) and "=" not in arg):
            next(words, None)
        elif not arg.startswith("-"):
            positional.append(arg)
    if positional[:1] in (["get"], ["list"]):
        return True
    return reads or (len(positional) == 1 and CONFIG_KEY.match(positional[0]) is not None)


def _names(rest: list[str]) -> bool:
    """True for a `git branch` or `git tag` that lists: list options only, and an operand only
    beside an option that lists."""
    lists = False
    operands = 0
    words = iter(rest)
    for arg in words:
        name = arg.split("=", 1)[0]
        if name in LISTS:
            lists = True
        elif name in TAKES_VALUE:
            if "=" not in arg:
                next(words, None)
        elif not arg.startswith("-"):
            operands += 1
        elif name not in SHAPES_LIST and not SHORT_LISTS.fullmatch(arg):
            return False
    return lists or operands == 0


def _hash_object(rest: list[str]) -> bool:
    """True for a `git hash-object` that only prints the hash: `-w` stores the object."""
    return not any(re.match(r"-[A-Za-z]*w", arg) for arg in rest)


def _archive(rest: list[str]) -> bool:
    """True for a `git archive` that prints to stdout and starts no program."""
    writes = ("--output", "--remote", "--exec")
    return not any(arg.startswith("-o") or long_flag(arg, writes) for arg in rest)


def _reflog(rest: list[str]) -> bool:
    return rest[:1] not in (["expire"], ["delete"], ["drop"], ["write"])


def _symbolic_ref(rest: list[str]) -> bool:
    options = {"-q", "--quiet", "--short", "--recurse", "--no-recurse"}
    return len([a for a in rest if a not in options]) == 1 and not {"-d", "--delete"} & set(rest)


def _remote(rest: list[str]) -> bool:
    return REMOTE_READS.match(" ".join(rest)) is not None


JUDGES: dict[str, Callable[[list[str]], bool]] = {
    "archive": _archive,
    "hash-object": _hash_object,
    "branch": _names,
    "config": _config,
    "reflog": _reflog,
    "remote": _remote,
    "symbolic-ref": _symbolic_ref,
    "tag": _names,
}
