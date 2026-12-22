"""The first credential file that a glob, a `find`, an `ls` or a `git ls-files` gives on disk.

`bash-read-guard` asks a `Disk` what a command would hand to a reader. A disk reads at most
`LIMIT` folder entries, nearest folders first, and sets `full` when it stops there.
"""

from __future__ import annotations

import fnmatch
import os
import re
import subprocess
from collections import deque
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field

from agent_harness import find_expression, shell_globs

LIMIT = 20_000


@dataclass
class Disk:
    # The test of a whole path, and a cheap pattern that holds every base name it can accept.
    credential: Callable[[str], bool]
    suspects: re.Pattern[str]
    limit: int = LIMIT
    read: int = 0
    full: bool = False
    folders: dict[str, list[os.DirEntry[str]]] = field(default_factory=dict)

    def entries(self, folder: str) -> list[os.DirEntry[str]]:
        """The entries of `folder` up to the limit. A folder that this process cannot list is
        empty: the agent runs as the same user."""
        if folder in self.folders:
            return self.folders[folder]
        out: list[os.DirEntry[str]] = []
        try:
            with os.scandir(folder) as found:
                for entry in found:
                    if self.read >= self.limit:
                        self.full = True
                        break
                    self.read += 1
                    out.append(entry)
        except OSError:
            out = []
        self.folders[folder] = out
        return out

    def secret(self, path: str, link: bool) -> bool:
        """True when `path`, or the target of a link, is a credential file."""
        if self.suspects.fullmatch(os.path.basename(path)) and self.credential(path):
            return not os.path.isdir(path)
        if not link:
            return False
        try:
            target = os.path.realpath(path)
        except OSError:
            # The agent runs as the same user, so it cannot follow this link either.
            return False
        return self.credential(target) and not os.path.isdir(path)

    def below(self, folder: str, dots: bool) -> Iterator[str]:
        """`folder` and each folder under it, nearest first, links not followed."""
        queue = deque([folder])
        while queue:
            here = queue.popleft()
            yield here
            queue.extend(
                entry.path
                for entry in self.entries(here)
                if (dots or entry.name[0] != ".") and entry.is_dir(follow_symlinks=False)
            )

    def glob(self, pattern: str, dots: bool) -> str | None:
        """The first credential file that the absolute glob `pattern` matches.

        With `dots`, the last part matches a name that starts with `.` too.
        """
        parts = [part for part in pattern.split("/") if part not in ("", ".")]
        if not parts:
            return None
        folders: Iterable[str] = ["/"]
        for part in parts[:-1]:
            folders = self.step(folders, part)
        last = parts[-1]
        if last == "**":
            folders, last = self.step(folders, last), "*"
        if not shell_globs.wildcard(last):
            paths = (os.path.join(folder, last) for folder in folders)
            return next((p for p in paths if os.path.isfile(p) and self.secret(p, True)), None)
        name = shell_globs.glob_to_regex(last)
        dots = dots or last[0] == "."
        for folder in folders:
            for entry in self.entries(folder):
                if (
                    (dots or entry.name[0] != ".")
                    and (entry.is_symlink() or self.suspects.fullmatch(entry.name))
                    and name.fullmatch(entry.name)
                    and self.secret(entry.path, entry.is_symlink())
                ):
                    return entry.path
        return None

    def step(self, folders: Iterable[str], part: str) -> Iterator[str]:
        """The folders that the folder part `part` of a glob gives from each of `folders`."""
        if part == "**":
            for folder in folders:
                yield from self.below(folder, dots=False)
            return
        if not shell_globs.wildcard(part):
            yield from (os.path.join(folder, part) for folder in folders)
            return
        name = shell_globs.glob_to_regex(part)
        for folder in folders:
            for entry in self.entries(folder):
                visible = part[0] == "." or entry.name[0] != "."
                if visible and name.fullmatch(entry.name) and leads_to_folder(entry):
                    yield entry.path

    def listed(self, folder: str, dots: bool, deep: bool) -> str | None:
        """The first credential file that `ls` prints for `folder`: a name that starts with `.`
        with `dots`, and the folders below it with `deep`."""
        for here in self.below(folder, dots) if deep else [folder]:
            for entry in self.entries(here):
                if (dots or entry.name[0] != ".") and self.secret(entry.path, entry.is_symlink()):
                    return entry.path
        return None

    def find(self, find: find_expression.Find, folder: str) -> str | None:
        """The first credential file that `find` selects when it runs in `folder`."""
        prunes = find.prunes()
        queue: deque[tuple[str, str, int]] = deque()
        for root in find.roots:
            path = os.path.join(folder, root)
            if os.path.isdir(path):
                queue.append((path, root, 1))
            elif os.path.lexists(path) and self.secret(path, True):
                selected, _ = find.select(answers(root, os.path.basename(root), "f"))
                if selected and find.least == 0:
                    return path
        while queue:
            here, shown, depth = queue.popleft()
            if find.most is not None and depth > find.most:
                continue
            for entry in self.entries(here):
                link = entry.is_symlink() and not find.follows
                kind = "l" if link else "d" if leads_to_folder(entry) else "f"
                name = os.path.join(shown, entry.name)
                if kind == "d":
                    pruned = prunes and find.select(answers(name, entry.name, kind))[1]
                    if not pruned:
                        queue.append((entry.path, name, depth + 1))
                elif (
                    depth >= find.least
                    and self.secret(entry.path, entry.is_symlink())
                    and find.select(answers(name, entry.name, kind))[0]
                ):
                    return entry.path
        return None

    def git_files(self, folder: str, options: list[str], specs: list[str]) -> str | None:
        """The first credential file that `git ls-files <options> -- <specs>` lists in `folder`."""
        # `core.fsmonitor` can name a program, and a listing needs none.
        command = ["git", "-c", "core.fsmonitor=false", "-C", folder, "ls-files", "-z"]
        with subprocess.Popen(
            [*command, *options, "--", *specs],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        ) as run:
            assert run.stdout is not None
            rest = b""
            while chunk := run.stdout.read(65536):
                *names, rest = (rest + chunk).split(b"\0")
                for raw in names:
                    if self.read >= self.limit:
                        self.full = True
                        run.kill()
                        return None
                    self.read += 1
                    name = os.fsdecode(raw)
                    if self.suspects.fullmatch(os.path.basename(name)):
                        path = os.path.join(folder, name)
                        if self.credential(path):
                            run.kill()
                            return path
        return None


def leads_to_folder(entry: os.DirEntry[str]) -> bool:
    """True for a folder and for a link to one. A target that this process cannot reach is none,
    because the agent runs as the same user."""
    try:
        return entry.is_dir()
    except OSError:
        return False


def answers(path: str, name: str, kind: str) -> find_expression.Answer:
    """The answers of one file to the `find` tests of its name, its path and its type."""

    def answer(test: str, value: str) -> bool | None:
        if test == "-name":
            return fnmatch.fnmatchcase(name, value)
        if test == "-iname":
            return fnmatch.fnmatchcase(name.lower(), value.lower())
        if test in ("-path", "-wholename"):
            return fnmatch.fnmatchcase(path, value)
        if test in ("-ipath", "-iwholename"):
            return fnmatch.fnmatchcase(path.lower(), value.lower())
        if test == "-type":
            return kind in value.split(",")
        return None

    return answer
