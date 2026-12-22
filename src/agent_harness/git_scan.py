"""Each git and gh call of a Bash command, with the folders it can run in, for workspace-guard.

A call in the plain form is a step of the command itself. A call inside a loop, a substitution,
a runner such as `xargs` or the text of `bash -c` is hidden: its arguments or its folder can
depend on what runs before it. The scan names what hides it, and the guard judges the call.
"""

from __future__ import annotations

import fnmatch
import itertools
import os
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from agent_harness.shell_tokens import (
    ASSIGNMENT,
    EXPANDS,
    SEPARATORS,
    ParseError,
    Token,
    home_path,
    is_heredoc,
    literal,
    parse,
    unquote,
)

# A folder that the scan cannot know, such as the one after `cd "$DIR"`.
UNKNOWN = None
Folders = frozenset[Path | None]
# What a step leaves: the folders when it succeeds, and the folders when it fails.
Effect = tuple[Folders, Folders]

# The program name `git` in a text. `github`, `.github`, `repo.git`, `git@host` and the path part
# `git/refs` are other words. `git${IFS}stash` is the program.
GIT_WORD = re.compile(r"(?<![\w.@:-])git(?![\w.@:/-])")
# The git subcommands that can change a repository. After a program word that the scan cannot
# read, one of them says that the program can be git.
CHANGES = frozenset(
    {
        "add",
        "am",
        "apply",
        "bisect",
        "branch",
        "checkout",
        "cherry-pick",
        "clean",
        "clone",
        "commit",
        "config",
        "fetch",
        "gc",
        "init",
        "merge",
        "mv",
        "notes",
        "prune",
        "pull",
        "push",
        "rebase",
        "reflog",
        "remote",
        "repack",
        "replace",
        "reset",
        "restore",
        "revert",
        "rm",
        "sparse-checkout",
        "stash",
        "submodule",
        "switch",
        "symbolic-ref",
        "tag",
        "update-index",
        "update-ref",
        "worktree",
    }
)
SHELLS = frozenset({"bash", "sh", "dash", "zsh", "ksh", "fish"})
DECLARES = frozenset({"export", "declare", "typeset", "local", "readonly"})
# Programs that run the command named in their arguments, with the options that take the next
# word as a value.
RUNNERS: dict[str, frozenset[str]] = {
    name: frozenset(options.split())
    for name, options in {
        "env": "-u --unset -C --chdir",
        "xargs": "-I -n -P -L -d -a -E -s --max-args --max-procs --max-lines --delimiter"
        " --arg-file --max-chars",
        "parallel": "-j --jobs -a --arg-file -I --colsep --joblog --timeout --retries -n -N",
        "watch": "-n --interval",
        "nice": "-n --adjustment",
        "timeout": "-s -k --signal --kill-after",
        "sudo": "-u -g -C -D -h -p -r -t -U -T --user --group --chdir",
        "doas": "-u -C",
        "stdbuf": "-i -o -e --input --output --error",
        "ionice": "-c -n --class --classdata",
        "flock": "-w -E --timeout --conflict-exit-code",
        "chroot": "",
        "strace": "-o -e -p -s -u -P",
        "su": "-s -g -G --shell --group",
        "runuser": "-u -s -g -G --user --shell --group",
        "nsenter": "-t -S -G --target --setuid --setgid",
        "exec": "-a",
        "time": "-f -o --format --output",
        "nohup": "",
        "command": "",
        "builtin": "",
        "setsid": "",
        "unshare": "",
    }.items()
}
# The words that a runner takes before the command: a duration, a lock file, a root folder.
OPERANDS = {"timeout": 1, "flock": 1, "chroot": 1}
# Runners that start their command once, in the same folder and with the same words. Behind
# literal options, that command is a step of its own.
PLAIN_RUNNERS = {"timeout", "time", "nice", "nohup", "command"}
# Runners that add words from their input to the end of the command.
APPENDERS = {"xargs", "parallel"}
APPENDED = Token(text="$INPUT", bare="$INPUT", dynamic=True)
# Programs whose arguments are text, or a command for another machine.
DATA = frozenset(
    {
        "echo",
        "printf",
        "grep",
        "rg",
        "ag",
        "sed",
        "awk",
        "man",
        "which",
        "type",
        "whereis",
        "test",
        "[",
        "read",
        "set",
        "unset",
        "ssh",
        "docker",
        "podman",
        "kubectl",
    }
)
# The compound commands, by the word that opens each one.
OPENERS = {
    "for": "loop",
    "select": "loop",
    "while": "loop",
    "until": "loop",
    "if": "if",
    "case": "case",
    "{": "group",
}
CLOSERS = {"done": ("loop",), "fi": ("if",), "esac": ("case",), "}": ("group", "function")}
NEUTRAL = {"then", "do", "else", "elif", "!", "time", "coproc"}
LABELS = {
    "loop": "a loop",
    "if": "an `if`",
    "case": "a `case`",
    "group": "a `{ }` group",
    "function": "a function",
    "(": "a subshell",
}
PIPES = {"|", "|&"}


@dataclass(frozen=True)
class Call:
    """One git or gh call. `words` are its arguments, `prefix` the variables in front of it."""

    program: str
    words: tuple[Token, ...]
    prefix: tuple[Token, ...]
    # Every variable that the command sets for the call.
    names: frozenset[str]
    # What hides the call, such as "a loop", or None for a step of the command itself.
    hidden: str | None
    folders: Folders
    # A step that is not git runs before this one.
    after_other: bool
    # The delimiter of a heredoc of the call whose body bash expands.
    expanded: str | None
    # Each value that a step of the command gives to a variable.
    values: Mapping[str, list[str]]


@dataclass
class Scan:
    calls: list[Call] = field(default_factory=list)
    # Every variable that the command sets, for git or for another program.
    names: set[str] = field(default_factory=set)
    # The program words that can be git and that the scan cannot read.
    computed: list[str] = field(default_factory=list)
    # Why a part of the command that holds the word git has no tokens.
    unparsed: str | None = None


def scan(command: str, cwd: Path) -> Scan:
    out = Scan()
    _Script(out, {}, None, cwd, frozenset()).run(command)
    return out


def deletes_repository(words: Iterable[Token]) -> bool:
    """True for the arguments of `gh repo delete`."""
    texts = [word.text for word in words]
    operands: list[str] = []
    rest = iter(texts)
    for text in rest:
        if text in ("-R", "--repo", "--hostname"):
            next(rest, None)
        elif not text.startswith("-"):
            operands.append(text)
    return operands[:2] == ["repo", "delete"] and "--help" not in texts


def subcommand(words: Iterable[Token]) -> str | None:
    """The first operand of git arguments, after the global options."""
    rest = iter(words)
    for word in rest:
        if word.text in ("-C", "-c"):
            next(rest, None)
        elif not word.text.startswith("-"):
            return word.text
    return None


def program_name(word: Token) -> str | None:
    """The base name of the program that a command word names, or None when bash computes it."""
    last = word.text.rsplit("/", 1)[-1]
    if word.dynamic:
        return last if re.fullmatch(r"[\w.+-]+", last) else None
    if EXPANDS.search(word.bare) and word.text not in ("[", "[["):
        return None
    return last


def pattern_names(pattern: str, name: str) -> bool:
    """True when the glob or brace list `pattern` can expand to a program called `name`."""
    found = re.search(r"\{([^{}]*)\}", pattern)
    if found and "," in found.group(1):
        return any(
            pattern_names(pattern[: found.start()] + part + pattern[found.end() :], name)
            for part in found.group(1).split(",")
        )
    return fnmatch.fnmatchcase(name, pattern.rsplit("/", 1)[-1])


def known_values(text: str, values: Mapping[str, list[str]]) -> list[str]:
    """Each value that the command gives to the variable that `text` names."""
    found = re.fullmatch(r"\$(?:(\w+)|\{(\w+)(?:\[[@*]\])?\})", text)
    return values.get(found.group(1) or found.group(2), []) if found else []


def plain_text(word: Token) -> str | None:
    """The text of a word with no quoted part, as a shell keyword must be, or None."""
    return word.text if word.bare == word.text and not word.dynamic else None


@dataclass
class _Step:
    words: list[Token] = field(default_factory=list)
    heredocs: list[Token] = field(default_factory=list)
    # The text of each here-string.
    strings: list[str] = field(default_factory=list)

    def stdin(self) -> list[str]:
        return [token.body for token in self.heredocs] + self.strings


class _Folders:
    """The folders the next step can start in. A `cd` that fails leaves the folder as it was,
    and `&&` and `||` pick the steps that run after it."""

    def __init__(self, cwd: Path | None) -> None:
        self.after_success: Folders = frozenset({cwd})
        self.after_failure: Folders = frozenset()
        self.joiner = ";"

    def start(self) -> Folders:
        if self.joiner == "&&":
            return self.after_success
        if self.joiner == "||":
            return self.after_failure
        return self.after_success | self.after_failure

    def finish(self, effect: Effect, joiner: str) -> None:
        success, failure = effect
        if self.joiner == "&&":
            failure |= self.after_failure
        elif self.joiner == "||":
            success |= self.after_success
        self.after_success, self.after_failure, self.joiner = success, failure, joiner

    def unsure(self) -> None:
        self.after_success |= {UNKNOWN}
        self.after_failure |= {UNKNOWN}


class _Script:
    """One script text: the command itself, a substitution or the text that a shell runs."""

    def __init__(
        self,
        out: Scan,
        values: dict[str, list[str]],
        hidden: str | None,
        cwd: Path | None,
        names: frozenset[str],
    ) -> None:
        self.out = out
        self.values = values
        # The variables that every later step of this script sees.
        self.names = names
        self.outer = hidden
        self.folders = _Folders(cwd)
        self.step = _Step()
        self.redirect: str | None = None
        # The open compound commands, outermost first.
        self.nest: list[str] = []
        self.in_pattern = False
        self.in_test = False
        self.names_function = False
        # The open `name=( ... )`, and its words.
        self.array: tuple[str, list[str]] | None = None
        self.before = ";"
        # A `{ }` group that always ends in `exit`.
        self.exits = False
        self.after_other = False
        # What the earlier stages of the pipe can print.
        self.printed: list[str] = []

    def run(self, text: str) -> None:
        try:
            tokens, subs = parse(text)
        except ParseError as error:
            if GIT_WORD.search(unquote(text)):
                self.out.unparsed = self.out.unparsed or str(error)
            tokens, subs = error.tokens, error.subs
        for token in tokens:
            self._token(token)
        self._end("\n")
        for sub in subs:
            self._nested(sub, "a substitution")

    def _nested(self, text: str, label: str, prefix: tuple[Token, ...] = ()) -> None:
        names = self.names | names_of(prefix)
        _Script(self.out, self.values, self._hidden() or label, UNKNOWN, names).run(text)

    def _hidden(self) -> str | None:
        return self.outer or (LABELS[self.nest[0]] if self.nest else None)

    # --- Structure ---------------------------------------------------------------------------

    def _token(self, token: Token) -> None:
        if self.array is not None:
            variable, words = self.array
            if token.op is None:
                words.append(token.text)
            elif token.op == ")":
                self.values.setdefault(variable, []).append(" ".join(words))
                self.array = None
        elif token.op is None:
            if self.redirect is None:
                self.step.words.append(token)
            elif self.redirect == "<<<":
                self.step.strings.append(token.text)
            self.redirect = None
        elif is_heredoc(token):
            self.step.heredocs.append(token)
        elif token.op not in SEPARATORS:
            self.redirect = token.op.lstrip("0123456789")
        elif token.op == "(" and (name := self._array_name()):
            self.array = (name, [])
        else:
            self._end(token.op)

    def _array_name(self) -> str | None:
        found = ASSIGNMENT.fullmatch(self.step.words[-1].bare) if self.step.words else None
        return found.group(1) if found else None

    def _end(self, op: str) -> None:
        """Judge the step before the operator `op`, then follow `op`."""
        step, self.step, self.redirect = self.step, _Step(), None
        if self.in_pattern:
            if not (step.words and plain_text(step.words[0]) == "esac"):
                self.in_pattern = op != ")"
                return
            self.in_pattern = False
        nested = bool(self.nest)
        words = self._keywords(step.words)
        if self.in_pattern:
            self.in_pattern = op != ")"
            return
        if op == "(":
            self.names_function = self.names_function or bool(words)
            self.nest.append("(")
            self.before = ";"
            return
        start = self.folders.start()
        effect = self._command(words, step, start, op) if words else None
        if op == ")":
            self._close(("(",))
        if op.startswith(";") and len(op) > 1 and self.nest[-1:] == ["case"]:
            self.in_pattern = True
        self._follow(op, start, effect, empty=not step.words and not (nested and not self.nest))

    def _follow(self, op: str, start: Folders, effect: Effect | None, empty: bool) -> None:
        if empty:
            if op != "\n":
                self.before = op
                if not self.nest:
                    self.folders.joiner = op
            return
        piped = op in PIPES or self.before in PIPES
        self.before = op
        if op not in PIPES:
            self.printed = []
        if self.nest:
            moves = effect is not None and bool(effect[0])
            if moves and "(" not in self.nest and not piped:
                self.folders.unsure()
            return
        exits, self.exits = self.exits, False
        if op in PIPES:
            return
        if piped or op == "&":
            effect = None
        elif exits:
            effect = (frozenset(), frozenset())
        self.folders.finish(effect or (start, start), op)

    def _close(self, labels: tuple[str, ...]) -> None:
        if self.nest and self.nest[-1] in labels:
            self.nest.pop()

    def _keywords(self, words: list[Token]) -> list[Token]:
        """The words after the shell keywords in front. Opens and closes compound commands."""
        if self.in_test:
            self.in_test = not any(plain_text(word) == "]]" for word in words)
            return []
        k = 0
        while k < len(words):
            keyword = plain_text(words[k])
            k += 1
            if keyword in CLOSERS:
                self._close(CLOSERS[keyword])
            elif keyword == "[[":
                self.in_test = not any(plain_text(word) == "]]" for word in words[k:])
                return []
            elif keyword == "function":
                self.names_function = True
                k += 1
            elif keyword in OPENERS:
                self._open(keyword)
                if keyword == "for" and words[k + 1 : k + 2] and words[k + 1].text == "in":
                    items = [word.text for word in words[k + 2 :]]
                    self.values.setdefault(words[k].text, []).extend(items)
                if keyword in ("for", "select", "case"):
                    self.in_pattern = keyword == "case"
                    return []
            elif keyword not in NEUTRAL:
                return words[k - 1 :]
            elif keyword == "time" and k < len(words) and words[k].text == "-p":
                k += 1
        return []

    def _open(self, keyword: str) -> None:
        label = OPENERS[keyword]
        if label == "group" and self.names_function:
            label = "function"
        self.names_function = False
        self.nest.append(label)
        self.before = ";"

    # --- Commands ----------------------------------------------------------------------------

    def _command(self, words: list[Token], step: _Step, start: Folders, op: str) -> Effect | None:
        prefix = list(itertools.takewhile(lambda word: ASSIGNMENT.match(word.bare), words))
        for word in prefix:
            self._record(word)
        rest = words[len(prefix) :]
        if not rest:
            self.names |= names_of(prefix)
            return None
        effect = self._run(rest, step, tuple(prefix), self._hidden(), start)
        name = program_name(rest[0])
        if name != "git":
            self.after_other = True
        if name == "exit" and self.nest == ["group"] and self.before in (";", "\n"):
            self.exits = True
        if op in PIPES:
            self.printed += step.stdin()
            if name in ("echo", "printf"):
                self.printed.append(" ".join(word.text for word in rest[1:]))
        return effect

    def _record(self, word: Token) -> None:
        if found := ASSIGNMENT.match(word.text):
            self.out.names.add(found.group(1))
            self.values.setdefault(found.group(1), []).append(word.text[found.end() :])

    def _run(
        self,
        words: list[Token],
        step: _Step,
        prefix: tuple[Token, ...],
        hidden: str | None,
        start: Folders,
    ) -> Effect | None:
        """Follow the program that `words` starts. Returns what it does to the folder."""
        head, args = words[0], words[1:]
        self._record(head)
        name = program_name(head)
        if name is None:
            self._computed(head, args, hidden)
        elif name in ("git", "gh"):
            self._call(name, args, step, prefix, hidden, start)
        elif name in ("cd", "pushd"):
            return changed_folder(args, start), start
        elif name == "popd":
            return frozenset({UNKNOWN}), start
        elif name == "exit":
            return frozenset(), frozenset()
        elif name in DECLARES:
            for word in args:
                self._record(word)
            self.names |= names_of(args)
        elif name in SHELLS:
            self._shell(args, step, prefix)
        elif name == "eval":
            self._nested(" ".join(word.text for word in args), "`eval`", prefix)
        elif name == "trap":
            self._nested(args[0].text if args else "", "`trap`")
        elif name in RUNNERS:
            self._runner(name, args, step, prefix, hidden, start)
        elif name == "find":
            self._find(args, step, hidden)
        elif name not in DATA:
            self._wrapper(name, args, step, hidden)
        return None

    def _call(
        self,
        program: str,
        args: list[Token],
        step: _Step,
        prefix: tuple[Token, ...],
        hidden: str | None,
        start: Folders,
    ) -> None:
        expanded = next((token.text for token in step.heredocs if token.dynamic), None)
        self.out.calls.append(
            Call(
                program=program,
                words=tuple(args),
                prefix=prefix,
                names=self.names | names_of(prefix),
                hidden=hidden,
                folders=start,
                after_other=self.after_other,
                expanded=expanded,
                values=self.values,
            )
        )

    def _computed(self, head: Token, args: list[Token], hidden: str | None) -> None:
        """Note a program word that bash computes when it can name git, or gh for a delete."""
        if head.dynamic:
            values = known_values(head.text, self.values)
            known = bool(values) and all(re.fullmatch(r"[\w.+-]+", program_of(v)) for v in values)
            is_git = any(starts_git(text) for text in (unquote(head.text), *values)) or (
                not known and subcommand(args) in CHANGES
            )
            is_gh = not known or any(program_of(value) == "gh" for value in values)
        else:
            is_git, is_gh = (pattern_names(head.text, name) for name in ("git", "gh"))
        if is_git:
            self.out.computed.append(head.text)
        if is_gh and deletes_repository(args):
            self._call("gh", args, _Step(), (), hidden, frozenset())

    def _shell(self, args: list[Token], step: _Step, prefix: tuple[Token, ...]) -> None:
        """Read the script of `bash -c`, or the one that a shell with `-s` or with no file reads
        on stdin."""
        k = 0
        takes_text = reads_stdin = False
        while k < len(args) and re.match(r"[-+].", args[k].text):
            option = args[k].text
            k += 1
            if option == "--":
                break
            takes_text = takes_text or re.fullmatch(r"-[A-Za-z]*c[A-Za-z]*", option) is not None
            reads_stdin = reads_stdin or re.fullmatch(r"-[A-Za-z]*s[A-Za-z]*", option) is not None
            if re.fullmatch(r"[-+][A-Za-z]*[oO]|--rcfile|--init-file", option):
                k += 1
        if takes_text:
            texts = [args[k].text] if k < len(args) else []
        elif reads_stdin or k >= len(args) or args[k].text == "-":
            texts = step.stdin() + self.printed
        else:
            texts = []
        for text in texts:
            self._nested(text, "the text that a shell runs", prefix)

    def _runner(
        self,
        name: str,
        args: list[Token],
        step: _Step,
        prefix: tuple[Token, ...],
        hidden: str | None,
        start: Folders,
    ) -> None:
        label = hidden or f"the runner `{name}`"
        k = 0
        while k < len(args):
            text = args[k].text
            if name == "command" and re.fullmatch(r"-[pvV]*[vV][pvV]*", text):
                return
            if (name == "env" and text in ("-S", "--split-string")) or (
                name in ("su", "runuser", "flock") and text in ("-c", "--command")
            ):
                self._nested(" ".join(word.text for word in args[k + 1 :]), label, prefix)
                return
            if name in ("env", "sudo", "doas") and ASSIGNMENT.match(text):
                self._record(args[k])
                prefix = (*prefix, args[k])
            elif not text.startswith("-") or text == "-":
                break
            elif text in RUNNERS[name]:
                k += 1
            k += 1
            if text == "--":
                break
        inner = args[k + OPERANDS.get(name, 0) :]
        if name == "flock" and inner and inner[0].text == "-c":
            self._nested(" ".join(word.text for word in inner[1:]), label, prefix)
        elif name in ("watch", "parallel"):
            texts = itertools.takewhile(lambda text: text != ":::", (word.text for word in inner))
            added = [APPENDED.text] if name in APPENDERS else []
            self._nested(" ".join([*texts, *added]), label, prefix)
        elif inner:
            words = [*inner, APPENDED] if name in APPENDERS else inner
            options = args[: len(args) - len(inner)]
            plain = name in PLAIN_RUNNERS and all(literal(word) for word in options)
            self._run(words, step, prefix, hidden if plain else label, start)

    def _find(self, args: list[Token], step: _Step, hidden: str | None) -> None:
        for k, word in enumerate(args):
            if word.text in ("-exec", "-execdir", "-ok", "-okdir"):
                inner = list(itertools.takewhile(lambda w: w.text not in (";", "+"), args[k + 1 :]))
                if inner:
                    label = hidden or f"`find {word.text}`"
                    self._run(inner, step, (), label, frozenset({UNKNOWN}))

    def _wrapper(self, name: str, args: list[Token], step: _Step, hidden: str | None) -> None:
        """Find a git change behind a program that is no known runner, such as `npx`: the program
        git or gh, or a shell and its script."""
        label = hidden or f"the arguments of `{name}`"
        for k, word in enumerate(args):
            if word.dynamic or word.text.startswith("-") or re.search(r"\s", word.text):
                continue
            program = program_name(word)
            rest = args[k + 1 :]
            changes = (program == "git" and subcommand(rest) in CHANGES) or (
                program == "gh" and deletes_repository(rest)
            )
            if changes or program in SHELLS:
                self._run(args[k:], step, (), label, frozenset({UNKNOWN}))
            if changes:
                return


def names_of(words: Iterable[Token]) -> frozenset[str]:
    """The variables that the assignments among `words` set."""
    found = (ASSIGNMENT.match(word.text) for word in words)
    return frozenset(match.group(1) for match in found if match)


def program_of(value: str) -> str:
    """The base name of the first word of a variable value."""
    first = (value.split() or [""])[0]
    return first.rsplit("/", 1)[-1]


def starts_git(value: str) -> bool:
    """True when a variable value, run as a command, can start git."""
    if GIT_WORD.search(program_of(value)):
        return True
    computes = "$" in value or "`" in value
    return (computes or program_of(value) in SHELLS | set(RUNNERS)) and bool(GIT_WORD.search(value))


def changed_folder(args: list[Token], start: Folders) -> Folders:
    """The folders after a `cd` that works, from each folder of `start`."""
    rest = [word for word in args if word.text not in ("-P", "-L", "--")]
    if not rest:
        return frozenset({Path.home()})
    path = rest[0]
    if len(rest) > 1 or not (literal(path) or home_path(path)) or path.text in ("", "-"):
        return frozenset({UNKNOWN})
    target = Path(os.path.expanduser(path.text) if home_path(path) else path.text)
    if target.is_absolute():
        return frozenset({target.resolve()})
    return frozenset(UNKNOWN if d is UNKNOWN else (d / target).resolve() for d in start)
