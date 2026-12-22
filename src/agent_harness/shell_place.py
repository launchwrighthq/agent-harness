"""The folders and the variables that a step of a command line runs with, as far as its text says.

A folder that the text computes, such as `cd $(mktemp -d)`, is unknown, and a relative path then
has no folder. A variable can hold one of several values, for example after a loop. `${name}`
among them stands for a value that the text does not show. `shell_flow` follows the steps.
"""

from __future__ import annotations

import itertools
import math
import os
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace

from agent_harness.shell_globs import expand_braces
from agent_harness.shell_spans import without_substitutions
from agent_harness.shell_steps import Step

ASSIGNMENT = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)(\+?)=(.*)", re.DOTALL)
NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
VARIABLE = re.compile(r"\$(?:\{([A-Za-z_][A-Za-z0-9_]*)\}|([A-Za-z_][A-Za-z0-9_]*))")
# `${name:-text}` and its kin. The text can hold a plain `${name}`.
DEFAULT = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(:?[-=+])((?:[^{}]|\$\{[A-Za-z0-9_]+\})*)\}")
QUOTED = re.compile(r"'([^']*)'|\"([^\"]*)\"")
DECLARES = frozenset({"export", "local", "declare", "typeset", "readonly"})
LOOPS = frozenset({"for", "select"})
READS = frozenset({"read", "mapfile", "readarray"})
# The words that give a variable a value that the text does not show.
FORGETS = READS | {"getopts", "unset"}
MOST_FOLDERS = 16
MOST_VALUES = 16

# A glob character that bash reads as itself, and a border where bash splits a value into words.
# The guard takes neither one for a character of a file name.
LITERAL = "\x1e"
SPLIT = "\x1f"


def as_literal(text: str) -> str:
    """`text` with each glob character as `LITERAL`, for a value inside double quotes."""
    return re.sub(r"(?<!\$)[*?\[]", LITERAL, text)


def as_words(text: str) -> str:
    """`text` with each blank as `SPLIT`, for a value outside quotes."""
    return re.sub(r"\s+", SPLIT, text)


@dataclass(frozen=True)
class Place:
    # Every folder the step can run in. Empty when the text computes it.
    folders: tuple[str, ...]
    values: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    # Every folder that a `cd` left. `cd -` and `popd` can go back to each one.
    left: tuple[str, ...] = ()

    @classmethod
    def start(cls, cwd: str) -> Place:
        return cls((cwd,), {"HOME": (os.path.expanduser("~"),), "PWD": (cwd,)})

    def forms(self, text: str, fit: Callable[[str], str] = str) -> list[str]:
        """Each text that `text` can stand for, with its leading `~`, its known variables and its
        defaults replaced. `fit` changes each value before it goes in."""
        if text.startswith("~"):
            text = os.path.expanduser(text)
        out = [text]
        # Each round replaces the innermost defaults.
        for _ in range(4):
            out = spread(out, DEFAULT, lambda found: self.defaults(found, fit))
        return spread(out, VARIABLE, lambda found: self.known(found, fit))

    def known(self, found: re.Match[str], fit: Callable[[str], str]) -> list[str]:
        values = self.values.get(found.group(1) or found.group(2))
        return [found.group(0)] if values is None else [fit(value) for value in values]

    def defaults(self, found: re.Match[str], fit: Callable[[str], str]) -> list[str]:
        """The value and the default text of one `${name:-text}`, as far as each can count."""
        name, operator, text = found.groups()
        text = fit(QUOTED.sub(lambda m: as_literal(m.group(1) or m.group(2) or ""), text))
        if operator.endswith("+"):
            return [text, ""]
        value = f"${{{name}}}"
        shown = all(known and "$" not in known for known in self.values.get(name, ("",)))
        return [value] if shown else [value, text]

    def paths(self, text: str) -> list[str]:
        """The absolute forms of the path `text`, one per folder."""
        if text.startswith("/"):
            return [text]
        return [os.path.join(folder, text) for folder in self.folders]

    def after(self, step: Step) -> tuple[Place | None, Place | None]:
        """The place after `step` when it succeeds and when it fails. None when the line cannot
        go on that way."""
        words = [without_substitutions(word.text) for word in step.words]
        while words and words[0] in ("builtin", "command", "time"):
            words = words[1:]
        here = self
        for name, operator, text in DEFAULT.findall(" ".join(words)):
            if operator.endswith("="):
                here = here.given(name, here.forms(f"${{{name}:-{text}}}"))
        if not words:
            here = here.assigned(without_substitutions(w.text) for w in step.assignments)
        elif words[0] in DECLARES:
            here = here.assigned(words[1:])
        elif words[0] in LOOPS:
            here = here.looped(step)
        elif words[0] in FORGETS:
            here = here.read(words, step)
        elif words[0] in ("cd", "pushd", "popd"):
            return here.moved(words)
        elif words[0] == "exit":
            return None, None
        return here, here

    def given(self, name: str, values: Iterable[str]) -> Place:
        """This place with the values of one variable. No value or too many make it unknown."""
        rest = {key: value for key, value in self.values.items() if key != name}
        found = tuple(dict.fromkeys(values))
        if 0 < len(found) <= MOST_VALUES:
            rest[name] = found
        return replace(self, values=rest)

    def assigned(self, words: Iterable[str]) -> Place:
        here = self
        for word in words:
            found = ASSIGNMENT.fullmatch(word)
            if found is not None:
                name, more, text = found.groups()
                here = here.given(name, here.forms(f"${{{name}}}{text}" if more else text))
        return here

    def looped(self, step: Step) -> Place:
        """The place inside `for name in words`: the variable holds one of the words."""
        name = step.words[1].text if len(step.words) > 1 else ""
        values: list[str] = []
        for word in step.words[3:]:
            text = without_substitutions(word.text)
            if word.expands and re.search(r"(?<!\$)[*?\[]", text):
                # Bash puts file names in, so the value holds no glob and is not known.
                return self.given(name, ())
            for part in (expand_braces(text) or [text]) if word.expands else [text]:
                values.extend(self.forms(part))
        return self.given(name, values)

    def read(self, words: list[str], step: Step) -> Place:
        """The place after a command that sets variables. A `read` takes its text from a heredoc
        or a here-string of the step."""
        names = [word for word in words[1:] if NAME.fullmatch(word)]
        text = step.heredocs[-1].body.strip() if step.heredocs and words[0] in READS else ""
        here = self
        for name in names:
            here = here.given(name, [text] if text and len(names) == 1 else text.split())
        return here

    def moved(self, words: list[str]) -> tuple[Place, Place | None]:
        """The place after a `cd`. It cannot fail in a folder that exists, and a computed folder
        counts as one."""
        left = tuple(dict.fromkeys((*self.left, *self.folders)))[:MOST_FOLDERS]
        target = next((word for word in words[1:] if not word.startswith("-")), "")
        if words[0] == "popd" or "-" in words[1:] or (words[0] == "pushd" and not target):
            back = self.left or self.folders
            return replace(self, folders=back, left=left, values=self.values_in(back)), None
        found: list[str] = []
        for path in self.forms(target or "~"):
            if not re.search(r"[$`*?\[]", path):
                found.extend(os.path.normpath(p) for p in self.paths(path))
        folders = tuple(dict.fromkeys(found))[:MOST_FOLDERS]
        there = replace(self, folders=folders, left=left, values=self.values_in(folders))
        return there, None if all(map(os.path.isdir, folders)) else self

    def values_in(self, folders: tuple[str, ...]) -> Mapping[str, tuple[str, ...]]:
        rest = {key: value for key, value in self.values.items() if key != "PWD"}
        return {**rest, "PWD": folders} if folders else rest


def spread(
    texts: list[str], pattern: re.Pattern[str], options: Callable[[re.Match[str]], list[str]]
) -> list[str]:
    """Each form of `texts` with one option in place of each match of `pattern`. A text with more
    than `MOST_VALUES` forms stays as it is."""
    out: list[str] = []
    for text in texts:
        found = list(pattern.finditer(text))
        choices = [options(match) for match in found]
        if not found or math.prod(map(len, choices)) > MOST_VALUES:
            out.append(text)
            continue
        borders = [0, *(at for match in found for at in match.span()), len(text)]
        plain = [text[a:b] for a, b in zip(borders[::2], borders[1::2], strict=True)]
        for chosen in itertools.product(*choices):
            out.append("".join(a + b for a, b in zip(plain, (*chosen, ""), strict=True)))
    return list(dict.fromkeys(out))


def merged(*places: Place | None) -> Place | None:
    """The place that holds every folder and every value of `places`. None when each one is."""
    known = [place for place in places if place is not None]
    if not known or all(place == known[0] for place in known):
        return known[0] if known else None
    values: dict[str, tuple[str, ...]] = {}
    for name in dict.fromkeys(name for place in known for name in place.values):
        every = [v for place in known for v in place.values.get(name, (f"${{{name}}}",))]
        found = tuple(dict.fromkeys(every))
        if len(found) <= MOST_VALUES:
            values[name] = found
    folders = tuple(dict.fromkeys(f for place in known for f in place.folders))
    left = tuple(dict.fromkeys(f for place in known for f in place.left))
    return Place(folders[:MOST_FOLDERS], values, left[:MOST_FOLDERS])
