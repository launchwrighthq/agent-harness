"""The expression of a `find` command, and which files it selects.

A test that this module does not model, such as `-mtime`, gives None: the file can match. A
caller that looks for a credential file counts such a file as selected.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field


def _names(text: str) -> frozenset[str]:
    return frozenset(text.split())


# The tests, options and actions that take one word as their value.
ONE_VALUE = _names(
    "-name -iname -path -ipath -wholename -iwholename -regex -iregex -lname -ilname -type -xtype"
    " -maxdepth -mindepth -mtime -atime -ctime -mmin -amin -cmin -size -newer -anewer -cnewer"
    " -user -group -uid -gid -perm -links -inum -fstype -samefile -used -context -regextype"
    " -printf -fprint -fprint0 -fls"
)
COMMAND_ACTIONS = frozenset({"-exec", "-execdir", "-ok", "-okdir"})
# The actions that hand on the file they reach.
OUTPUTS = COMMAND_ACTIONS | _names("-print -print0 -printf -ls -fprint -fprint0 -fprintf -fls")
# With one of these, `find` adds no `-print` of its own.
ACTIONS = OUTPUTS | {"-delete", "-quit"}
SETTINGS = _names("-depth -d -mount -xdev -daystart -follow -noleaf -true")
STARTS = frozenset({"(", ")", "!", ","})

# The answer to one test: its name and its value give True, False or None for "it depends".
Answer = Callable[[str, str], bool | None]


@dataclass(frozen=True)
class Node:
    kind: str  # `and`, `or`, `not`, `list` or `test`
    parts: tuple[Node, ...] = ()
    name: str = ""
    value: str = ""


@dataclass(frozen=True)
class Find:
    """One `find` command: its start folders, its depth limits and its expression."""

    roots: tuple[str, ...]
    follows: bool
    least: int
    most: int | None
    node: Node
    has_action: bool

    def select(self, answer: Answer) -> tuple[bool, bool]:
        """Whether a file with these answers can be selected, and whether it is pruned."""
        visit = _Visit(answer)
        result = visit.run(self.node, sure=True)
        return (visit.output if self.has_action else result is not False), visit.pruned

    def prunes(self) -> bool:
        return any(node.name == "-prune" for node in tests(self.node))


def tests(node: Node) -> list[Node]:
    if node.kind == "test":
        return [node]
    return [leaf for part in node.parts for leaf in tests(part)]


@dataclass
class _Visit:
    answer: Answer
    output: bool = False
    pruned: bool = False

    def run(self, node: Node, sure: bool) -> bool | None:
        if node.kind == "test":
            return self.test(node, sure)
        if node.kind == "not":
            inner = self.run(node.parts[0], sure)
            return None if inner is None else not inner
        # `and` stops at a false part, `or` at a true one, and `,` runs every part.
        stop = {"and": False, "or": True}.get(node.kind)
        result: bool | None = node.kind != "or"
        for part in node.parts:
            got = self.run(part, sure)
            if got is stop and stop is not None:
                return stop
            if stop is None:
                result = got
            elif got is None:
                result, sure = None, False
        return result

    def test(self, node: Node, sure: bool) -> bool | None:
        if node.name in OUTPUTS:
            self.output = True
            return None if node.name in COMMAND_ACTIONS else True
        if node.name == "-prune":
            self.pruned = self.pruned or sure
            return True
        if node.name == "-false":
            return False
        if node.name in SETTINGS or node.name in ("-maxdepth", "-mindepth", "-delete", "-quit"):
            return True
        return self.answer(node.name, node.value)


def parse(args: list[str]) -> Find:
    """The `find` command with the arguments `args`."""
    at = 0
    follows = False
    while at < len(args) and (args[at] in ("-H", "-L", "-P", "-D") or args[at].startswith("-O")):
        follows = follows or args[at] == "-L"
        at += 2 if args[at] == "-D" else 1
    start = at
    while at < len(args) and args[at] not in STARTS and not args[at].startswith("-"):
        at += 1
    node = _Parser(args[at:]).expression()
    leaves = tests(node)
    names = {leaf.name for leaf in leaves}
    return Find(
        roots=tuple(args[start:at]) or (".",),
        follows=follows or "-follow" in names,
        least=max([_depth(n) or 0 for n in leaves if n.name == "-mindepth"], default=0),
        most=min(
            [d for n in leaves if n.name == "-maxdepth" and (d := _depth(n)) is not None],
            default=None,
        ),
        node=node,
        has_action=bool(names & ACTIONS),
    )


def _depth(node: Node) -> int | None:
    return int(node.value) if node.value.isdigit() else None


@dataclass
class _Parser:
    words: list[str]
    at: int = field(default=0)

    def next(self) -> str:
        return self.words[self.at] if self.at < len(self.words) else ""

    def take(self) -> str:
        word = self.next()
        self.at += 1
        return word

    def expression(self) -> Node:
        """Every part of the words, an unmatched `)` skipped."""
        parts = [self.any_of()]
        while self.at < len(self.words):
            self.take()
            parts.append(self.any_of())
        return parts[0] if len(parts) == 1 else Node("list", tuple(parts))

    def any_of(self) -> Node:
        parts = [self.all_of()]
        while self.next() in ("-o", "-or"):
            self.take()
            parts.append(self.all_of())
        return parts[0] if len(parts) == 1 else Node("or", tuple(parts))

    def all_of(self) -> Node:
        parts: list[Node] = []
        while self.next() not in ("", ")", ",", "-o", "-or"):
            if self.next() in ("-a", "-and"):
                self.take()
            else:
                parts.append(self.one())
        return Node("and", tuple(parts))

    def one(self) -> Node:
        word = self.take()
        if word in ("!", "-not"):
            return Node("not", (self.one(),)) if self.next() else Node("test", name="-true")
        if word == "(":
            parts = [self.any_of()]
            while self.next() == ",":
                self.take()
                parts.append(self.any_of())
            self.take()
            return Node("list", tuple(parts))
        if word in COMMAND_ACTIONS:
            while self.at < len(self.words) and self.take() not in (";", "+"):
                pass
            return Node("test", name=word)
        value = self.take() if word in ONE_VALUE or word.startswith("-newer") else ""
        if word == "-fprintf":
            self.at += 2
        return Node("test", name=word, value=value)
