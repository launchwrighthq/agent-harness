"""The commands of a command line in order, each with the place it runs in and the pipes it reads.

`trace` follows the lists, the pipes, the groups and the loops of the line. A `cd` that a
condition can skip, or that ends with its subshell, keeps the folder before it as a possible one.
An and-or list keeps two places: one after a success and one after a failure.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from agent_harness import shell_steps
from agent_harness.shell_place import Place, merged
from agent_harness.shell_spans import Outline, Word, outline, simple_commands, word_spans

PIPES = ("|", "|&")
JOINS = ("&&", "||", *PIPES)
# The words that open a compound command, and the word that closes each one.
CLOSERS = {"if": "fi", "while": "done", "until": "done", "for": "done", "select": "done"}
CLOSERS["case"] = "esac"
# The openers whose next word is no command.
HEADS = ("for", "select", "case")
OTHER_KEYWORDS = ("then", "do", "else", "elif", "!")

# A search that prints a count or nothing in place of the lines.
SEARCHES = ("grep", "egrep", "fgrep", "rg")
COUNT_OPTION = re.compile(r"--count|--quiet|--silent|-[A-Za-z]*[cq][A-Za-z]*")

Ends = tuple[Place | None, Place | None, tuple[int, ...]]


@dataclass(frozen=True)
class Command:
    start: int
    end: int
    # The words as they stand in the text, and the step that bash runs.
    words: list[Word]
    step: shell_steps.Step
    place: Place
    # The commands of the line whose output a pipe can hand to this one.
    sources: tuple[int, ...]


@dataclass(frozen=True)
class Flow:
    text: str
    start: Place
    outline: Outline
    commands: list[Command]
    # The commands whose output leaves the line.
    printed: tuple[int, ...]

    def at(self, offset: int) -> Place:
        """The place of the command that holds the character at `offset`."""
        before = [command.place for command in self.commands if command.start <= offset]
        return before[-1] if before else self.start


def trace(text: str, start: Place) -> Flow:
    parts = outline(text)
    reader = _Reader(text, parts, start)
    spans = [word for word in word_spans(parts.masked) if not brace_of_word(word, parts.masked)]
    for words, _, joiner in simple_commands(spans):
        reader.command(words, joiner)
    return Flow(text, start, parts, reader.commands, reader.finish())


def brace_of_word(word: Word, text: str) -> bool:
    """True for a brace that opens or closes no group, such as those of `{}` and `{a,b}`."""
    if not word.operator or word.text not in "{}":
        return False
    before, after = text[word.start - 1 : word.start], text[word.end : word.end + 1]
    if before not in ("", " ", "\t", "\n", ";", "&", "|", "(", ")"):
        return True
    return word.text == "{" and after not in ("", " ", "\t", "\n")


def counts(texts: list[str]) -> bool:
    """True when the command prints a count or nothing in place of the names it reads."""
    name = texts[0].rpartition("/")[2] if texts else ""
    return name == "wc" or (
        name in SEARCHES and any(COUNT_OPTION.fullmatch(text) for text in texts[1:])
    )


@dataclass
class _Open:
    """The line itself, or a group, a loop or a condition that is not closed yet."""

    kind: str
    entry: Place
    # The commands that feed the stdin of the whole construct.
    stdin: tuple[int, ...]
    # The places after a success and after a failure of the and-or list so far.
    ok: Place | None = None
    bad: Place | None = None
    list_start: Place | None = None
    join: str = ";"
    taken: Place | None = None
    upstream: tuple[int, ...] = ()
    output: list[int] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.reset(self.entry)

    def reset(self, place: Place | None) -> None:
        self.ok = self.bad = self.list_start = place

    def input(self) -> Place:
        """The place of the next command. A command that the line cannot reach counts as one at
        the start of the construct."""
        if self.join not in PIPES:
            self.taken = self.bad if self.join == "||" else self.ok
        return self.taken or self.entry

    def reads(self) -> tuple[int, ...]:
        return self.upstream if self.join in PIPES else self.stdin

    def add(self, ends: Ends, joiner: str) -> None:
        """Take the end of one command and the joiner after it."""
        ok, bad, output = ends
        joiner = joiner if joiner in (*JOINS, "&") else ";"
        if self.taken is None:
            # The line never gets to the command, as after `cd app ||` with a folder `app`.
            ok = bad = None
        if joiner in PIPES or self.join in PIPES:
            # Each part of a pipe runs in a subshell, but for the last part in some shells.
            ok = bad = merged(self.taken, ok, bad)
        if self.join == "&&" or self.join in PIPES:
            bad = merged(self.bad, bad)
        if self.join == "||" or self.join in PIPES:
            ok = merged(self.ok, ok)
        self.ok, self.bad, self.join = ok, bad, joiner
        if joiner in PIPES:
            self.upstream = output
        else:
            self.output.extend(output)
        if joiner == "&":
            self.reset(self.list_start)
        elif joiner == ";":
            self.reset(merged(ok, bad))


class _Reader:
    def __init__(self, text: str, parts: Outline, start: Place) -> None:
        self.text = text
        self.steps = {first(step): step for step in parts.steps or []}
        self.commands: list[Command] = []
        self.open = [_Open("line", start, ())]
        # The end of a construct that just closed, until its joiner comes.
        self.closed: Ends | None = None
        # The next group is the body of a function, which no step may ever run.
        self.function = False

    def command(self, words: list[Word], joiner: str) -> None:
        """Take one simple command and the operator after it."""
        if words:
            self.settle(";")
        negated = False
        while words and (words[0].text in CLOSERS or words[0].text in OTHER_KEYWORDS):
            key = words[0].text
            if key in CLOSERS:
                self.push(key)
            elif key in ("else", "elif"):
                self.branch()
            negated = negated != (key == "!")
            if key in HEADS:
                break
            words = words[1:]
        top = self.open[-1]
        if words and words[0].text == CLOSERS.get(top.kind):
            self.pop()
            words = []
        if words:
            self.run(words, joiner, negated)
        elif self.closed is not None:
            self.settle(joiner)
        elif joiner == ";" and top.kind == "case":
            self.branch()
        self.border(words, joiner)

    def border(self, words: list[Word], joiner: str) -> None:
        """Open or close a group at a bracket after `words`."""
        top = self.open[-1]
        if joiner == "(":
            self.push("name" if words else "(")
        elif joiner == "{":
            self.push("body" if self.function or words else "{")
        elif (joiner, top.kind) in ((")", "("), (")", "name"), ("}", "{"), ("}", "body")):
            self.pop()
        self.function = joiner == ")" and top.kind == "name"

    def push(self, kind: str) -> None:
        top = self.open[-1]
        self.open.append(_Open(kind, top.input(), top.reads()))

    def pop(self) -> None:
        done = self.open.pop()
        output = tuple(done.output)
        if done.kind == "(":
            self.closed = done.entry, done.entry, output
        elif done.kind == "{":
            self.closed = done.ok, done.bad, output
        elif done.kind != "name":
            place = merged(done.entry, done.ok, done.bad)
            self.closed = place, place, output

    def branch(self) -> None:
        """The next branch of a condition starts where the condition started."""
        top = self.open[-1]
        top.join = ";"
        top.reset(merged(top.entry, top.ok, top.bad))

    def settle(self, joiner: str) -> None:
        if self.closed is not None:
            self.open[-1].add(self.closed, joiner)
            self.closed = None

    def run(self, words: list[Word], joiner: str, negated: bool) -> None:
        top = self.open[-1]
        start, end = words[0].start, words[-1].end
        step = self.steps.get(start) or self.read(start, end)
        spans = [*step.assignments, *step.words]
        end = max([end, *(word.end for word in spans)])
        place = top.input()
        sources = top.reads()
        ok, bad = place.after(step)
        if negated:
            ok, bad = bad, ok
        kept = () if counts([w.text for w in step.words]) else (*sources, len(self.commands))
        self.commands.append(Command(start, end, words, step, place, sources))
        top.add((ok, bad, kept), joiner)

    def read(self, start: int, end: int) -> shell_steps.Step:
        """The step of a part of the text that the whole line did not give, its words at their
        offsets in the whole text."""
        try:
            steps = shell_steps.parse(" " * start + self.text[start:end])
        except shell_steps.ShellSyntaxError:
            steps = []
        return steps[0] if steps else shell_steps.Step()

    def finish(self) -> tuple[int, ...]:
        """Close every construct that is still open, and give the output of the line."""
        self.settle(";")
        while len(self.open) > 1:
            self.pop()
            self.settle(";")
        return tuple(self.open[0].output)


def first(step: shell_steps.Step) -> int:
    """Where the first word of `step` starts."""
    return min((word.start for word in (*step.assignments, *step.words)), default=-1)
