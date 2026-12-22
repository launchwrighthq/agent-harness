#!/usr/bin/env python3
"""Refuse a Bash command that reads a credential file.

`deny-env-reads.py` refuses the `guardedFiles` of the config to any command. This hook gates on
the reader: every other `.env*`, a session file, the key and certificate family and the
`secretFiles` of the config are refused to `cat`, `awk`, `sed` and the rest. An env file of
`harness.plainEnvFiles` that no guarded or secret entry matches is no credential. A command that
names no secret gets no verdict, because an `allow` would bypass the permission rules. A glob or a
file listing is refused for a credential file that it matches on disk. The hook prints only the
path that matched, never the contents of a file. The words of an env engine
step that `env_guard.check_line` clears are left out of the checks, and a reveal of a key that
is not public asks (docs/hooks.md, "The env engine exemption").
"""

from __future__ import annotations

import glob
import itertools
import math
import os
import re
import sys
import warnings
from collections.abc import Iterator
from dataclasses import dataclass, replace
from itertools import pairwise
from pathlib import Path
from typing import Any, NamedTuple

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from agent_harness import env_guard, find_expression, hookio, shell_steps  # noqa: E402
from agent_harness.file_listing import LIMIT, Disk  # noqa: E402
from agent_harness.shell_flow import Command, Flow, first, trace  # noqa: E402
from agent_harness.shell_globs import (  # noqa: E402
    can_match_credential,
    expand_braces,
    names_family,
    wildcard,
)
from agent_harness.shell_place import (  # noqa: E402
    MOST_VALUES,
    READS,
    SPLIT,
    Place,
    as_literal,
    as_words,
)
from agent_harness.shell_spans import (  # noqa: E402
    HEREDOC_OPEN,
    SimpleCommand,
    Word,
    blanked,
    heredoc_masked,
    simple_commands,
    substitutions,
    without_substitutions,
    word_spans,
    words,
)

HOOK = "bash-read-guard"

# A bracket expression can hold `[` or `--`, which Python's re reads as a possible nested set in
# a later version. The class means what bash means today, so the warning is noise on stderr.
warnings.simplefilter("ignore", FutureWarning)

# Commands that put a file's CONTENTS somewhere a reader can see them: on the terminal, in a copy,
# in an archive, on the clipboard or on the network. `ls`, `find` and `stat` print names and
# sizes, so they are deliberately absent.
READERS = {
    ".",
    "awk",
    "base64",
    "bat",
    "bzcat",
    "cat",
    "cmp",
    "column",
    "comm",
    "cp",
    "csplit",
    "curl",
    "cut",
    "dd",
    "diff",
    "ed",
    "egrep",
    "emacs",
    "ex",
    "expand",
    "fgrep",
    "fmt",
    "fold",
    "gawk",
    "gsed",
    "git",
    "grep",
    "gzip",
    "head",
    "hexdump",
    "iconv",
    "install",
    "join",
    "jq",
    "less",
    "look",
    "lua",
    "mawk",
    "more",
    "mv",
    "nano",
    "nawk",
    "nc",
    "ncat",
    "nl",
    "node",
    "od",
    "openssl",
    "paste",
    "pbcopy",
    "perl",
    "php",
    "pr",
    "python",
    "python3",
    "rev",
    "rg",
    "rsync",
    "Rscript",
    "ruby",
    "scp",
    "sed",
    "socat",
    "sort",
    "source",
    "split",
    "sqlite3",
    "strings",
    "tac",
    "tail",
    "tar",
    "tee",
    "tr",
    "unexpand",
    "uniq",
    "vi",
    "view",
    "vim",
    "wc",
    "wget",
    "wl-copy",
    "xclip",
    "xsel",
    "xxd",
    "xzcat",
    "yq",
    "zcat",
    "zip",
}

# The predicates of `find` whose argument is a name pattern that `find` matches, not a path.
FIND_PATTERNS = {
    "-name",
    "-iname",
    "-path",
    "-ipath",
    "-wholename",
    "-iwholename",
    "-regex",
    "-iregex",
    "-lname",
    "-ilname",
}

# The actions of `find` that run a command on each name, so the word after one is a command.
FIND_ACTIONS = {"-exec", "-execdir", "-ok", "-okdir"}

# The short magic of a git pathspec that drops names (`:!x`, `:^x`, `:/!x`), and its long magic
# list (`:(top,exclude)x`). The list drops names only when one entry is exactly `exclude`.
EXCLUDE_SHORT_MAGIC = re.compile(r":/*[!^]")
LONG_MAGIC = re.compile(r":\(([^)]*)\)")
# The magic in front of a pathspec, long or short, so the name test reads the pattern alone.
MAGIC_PREFIX = re.compile(r"^:(?:\([^)]*\)|[/!^]*:?)")

# The global options of git that take the next word as their value.
GIT_VALUE_OPTIONS = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path"}


LISTING_FILTERS = {"head", "tail", "grep", "wc", "cat"}

# The shell keywords after which the next word is a command: `while read f; do cat "$f"; done`.
KEYWORDS = {"do", "then", "else", "elif", "if", "while", "until"}

# The operators of `find` that negate the next test.
FIND_NOT = {"-not", "!"}

# The operators of `find` that join two tests. With one, a negated test can pick a name.
FIND_JOINS = {"-o", "-or", "-a", "-and", ","}

# The actions of `find` that print, write, run or delete. An action before a negated test acts on
# every name, so the negation drops none.
FIND_OUTPUTS = {
    "-print",
    "-print0",
    "-printf",
    "-fprint",
    "-fprint0",
    "-fprintf",
    "-ls",
    "-fls",
    "-delete",
    *FIND_ACTIONS,
}

# A command that can turn `dotglob` on: `shopt`, `GLOBIGNORE`, `set -o`, or a file that a shell
# runs first (`BASH_ENV`, `ENV`, `source`). zsh turns it on with `setopt` and the `GLOB_DOTS`
# option, which zsh reads in any case and with `_` anywhere, and csh and tcsh with `globdot`. A
# `(` after a glob character in the same word, or right after a `)`, can open a zsh glob
# qualifier, such as `*(D)`, `?env(.D)` or `(*.pem)(D)`, which turns it on for that glob. So does
# any group of parentheses with a `D` in it. The leading `.` command and the shells of
# `DOTGLOB_SHELLS` are tested on the command words.
DOTGLOB = re.compile(
    r"shopt|dotglob|GLOBIGNORE|\bset\s+-o|BASH_ENV|ENV=|\bsource\b|setopt"
    r"|(?i:g_*l_*o_*b_*d_*o_*t)|[*?\]][^\s()|;&<>]*\(|\)\(|\([^()\s]*D[^()\s]*\)"
)

# Commands that print file names. A reader that takes their names reads files the line never
# names.
LISTERS = {"ls", "find", "fd", "fdfind", "locate", "plocate"}

# The options of `fd` that run a command on the names, so the word after one is a command.
FD_ACTION = re.compile(r"-[A-Za-z0-9]*[xX]|--exec(-batch)?")

# The commands after a pipe that hand each name they read to a command as a file.
NAME_TAKERS = {"xargs", "parallel"}

# A shell whose own options or rc files can match a name that starts with `.` to any glob. Any
# shell with `-c` runs a command line that the guard reads only as text.
DOTGLOB_SHELLS = {"zsh", "ksh", "mksh", "fish", "csh", "tcsh"}
SHELLS = {"sh", "bash", "dash", "ash", "zsh", "ksh", "mksh", "fish", "csh", "tcsh", "busybox"}

# The programs that run a command line on another machine or in a container, with its own files.
REMOTE = {"ssh", "docker", "podman", "kubectl", "lxc", "incus"}

# The names of the stdin of a process, for a shell that takes its script from a path.
STDIN_PATHS = {"/dev/stdin", "/dev/fd/0", "/proc/self/fd/0"}

# The programs that take a program text as an argument, and the option in front of it.
INTERPRETER = re.compile(r"python[0-9.]*|node|bun|perl|ruby|php")
PROGRAM_OPTION = re.compile(r"-[A-Za-z]*[cepEr]|--eval|--print")


@dataclass(frozen=True)
class ScriptOptions:
    """The options of a tool whose first operand is a script (a regex or a program), not a path.

    Each option is one of four kinds: a flag, a value, a script (its value is the script) or a
    script file (the script comes from a file, so no operand is the script). An option outside
    these sets makes the guard read no word of the stage as a script.
    """

    flags: str
    values: str
    scripts: str
    script_files: str
    long_flags: frozenset[str]
    long_values: frozenset[str]
    long_scripts: frozenset[str]
    long_script_files: frozenset[str]


def option_set(text: str) -> frozenset[str]:
    """The blank-separated option names of `text` as a set."""
    return frozenset(text.split())


GREP_OPTIONS = ScriptOptions(
    flags="EFGPivwxyclLoqsbHhnTZzrRaIUV",
    values="mABCdD",
    scripts="e",
    script_files="f",
    long_flags=option_set(
        "--extended-regexp --fixed-strings --basic-regexp --perl-regexp --ignore-case"
        " --no-ignore-case --invert-match --word-regexp --line-regexp --count"
        " --files-with-matches --files-without-match --only-matching --quiet --silent"
        " --no-messages --byte-offset --with-filename --no-filename --line-number --initial-tab"
        " --null --null-data --recursive --dereference-recursive --text --color --colour"
        " --no-group-separator --line-buffered"
    ),
    long_values=option_set(
        "--max-count --after-context --before-context --context --directories --devices --label"
        " --include --exclude --exclude-dir --exclude-from --binary-files --group-separator"
    ),
    long_scripts=option_set("--regexp"),
    long_script_files=option_set("--file"),
)
RG_OPTIONS = ScriptOptions(
    flags="iswxFPclLnNoqSuUvzaHIb0.",
    values="gtTmACBMrjdE",
    scripts="e",
    script_files="f",
    long_flags=option_set(
        "--ignore-case --smart-case --case-sensitive --word-regexp --line-regexp --fixed-strings"
        " --pcre2 --count --count-matches --files-with-matches --files-without-match"
        " --line-number --no-line-number --only-matching --quiet --hidden --no-ignore"
        " --invert-match --null --text --with-filename --no-filename --no-heading --heading"
        " --json --vimgrep --multiline --follow --unrestricted --no-messages --trim --column"
        " --byte-offset --search-zip --stats"
    ),
    long_values=option_set(
        "--glob --iglob --type --type-not --max-count --max-depth --context --after-context"
        " --before-context --replace --threads --max-columns --encoding --sort --sortr --color"
        " --colors --type-add --pre --pre-glob --max-filesize --engine --ignore-file"
    ),
    long_scripts=option_set("--regexp"),
    long_script_files=option_set("--file"),
)
# awk and sed are absent: `system()`, a `|` pipe, `getline` from a command and `print >` of
# awk, and the `e` command, the `e` flag and the `w` file of sed, run a shell or write a file. So
# the family scan reads every awk program and every sed script in full.
SCRIPT_TOOLS = {
    "grep": GREP_OPTIONS,
    "egrep": GREP_OPTIONS,
    "fgrep": GREP_OPTIONS,
    "rg": RG_OPTIONS,
}
# `-O` of `git grep` opens the matched files in a pager, so it is no flag here.
GIT_GREP_OPTIONS = ScriptOptions(
    flags="aIivwhHEGFPnlLocqzWp0123456789",
    values="ABCm",
    scripts="e",
    script_files="f",
    long_flags=option_set(
        "--cached --no-index --untracked --no-exclude-standard --exclude-standard"
        " --recurse-submodules --text --textconv --no-textconv --ignore-case --invert-match"
        " --word-regexp --recursive --no-recursive --full-name --extended-regexp --basic-regexp"
        " --perl-regexp --fixed-strings --line-number --column --files-with-matches --name-only"
        " --files-without-match --only-matching --count --null --break --heading --show-function"
        " --function-context --quiet --all-match --and --or --not --no-color"
    ),
    long_values=option_set(
        "--max-depth --threads --after-context --before-context --context --max-count"
    ),
    long_scripts=frozenset(),
    long_script_files=frozenset(),
)

# The name filters of grep and rg. Each one drops files from a recursive search.
EXCLUDERS = {*SCRIPT_TOOLS, "rsync", "tar"}
EXCLUDE_OPTIONS = {"--exclude", "--exclude-dir"}
RG_GLOBS = {"-g", "--glob", "--iglob"}
FILTER_OPTIONS = {"--include", "--exclude", "--exclude-dir", "-g", "--glob", "--iglob"}

# The git subcommands that match their operands against ref names.
REF_VERBS = {"branch", "tag", "for-each-ref", "show-ref"}

# The long flags of sed that take no value, run nothing and write nothing.
SED_LONG_FLAGS = {
    *("--quiet", "--silent", "--regexp-extended", "--posix", "--separate", "--null-data"),
    *("--unbuffered", "--debug", "--sandbox"),
}

# The in-place option and the short flags of sed.
SED_FLAG = re.compile(r"--in-place.*|-[nErsuz]*i.*|-[nErsuz]+")

SECRET_BASENAME = re.compile(r"(\.env(\..+)?|.+\.secret\.env|.+\.secret|\.netrc|\.git-credentials)")

# The login files of the AWS and GitHub command lines, and the npm config of a home folder. The
# `.npmrc` of a project holds settings. `HOME/` is what the name scan leaves of `$HOME/`.
LOGIN_PATHS = (".aws/credentials", ".config/gh/hosts.yml")
HOME_NPMRC = re.compile(
    r"((^|.*/)(~|HOME|root|home/[^/]+|Users/[^/]+))?/\.npmrc",
)
# The base names that are a credential only in their folder.
PLACED_NAMES = {"credentials", "hosts.yml", ".npmrc"}

# A key or certificate name. Script text says `e.key` and `cert.pem` as property access, and a
# search pattern says `id_rsa`, so a bare word counts only when it is a path (it holds a `/`) or
# a file in the command's directory. `id_rsa.pub` is a public key.
KEY_BASENAME = re.compile(r"(.+\.(pem|key|p12|pfx)|(?!.*\.pub$)(id_rsa.*|id_ed25519.*))")

# Commands that read a file in another directory than the session's, or find one by name. With
# one of them, the existence test cannot see the file, so a key name counts by name alone.
MOVERS = {"cd", "pushd", "popd", "find", "fd", "locate", "xargs"}


# A provider session token. Matched on the directory: the basename is an ordinary `.json`.
SESSION_PATH = re.compile(r"(^|/)sessions/[^/]+\.json$")

# A word in command position starts again after any of these.
SEPARATORS = {"|", ";", "&", "(", ")", "{", "}", "<", ">", "\n", "!"}

# Runs another command, so the reader may sit further along the stage rather than at its head.
#
# Each one carries its own flags and arguments before the real command (`timeout 5 cat`,
# `nice -n 5 cat`), and `sh -c` hides the whole command inside one quoted word, so a wrapper
# makes every remaining word of that stage a candidate rather than only the next one. That
# over-refuses a contrived line; under-refusing hands a credential file to a reader.
WRAPPERS = {
    "builtin",
    "command",
    "doas",
    "env",
    "eval",
    "exec",
    "ionice",
    "nice",
    "nohup",
    "parallel",
    "setsid",
    "stdbuf",
    "sudo",
    "time",
    "timeout",
    "watch",
    "xargs",
} | SHELLS

# The programs that run the rest of their words as one command with the same output, each with the
# letters of its options that take the next word.
PREFIXES = {
    "builtin": "",
    "command": "",
    "doas": "uC",
    "env": "uCS",
    "exec": "a",
    "ionice": "cnp",
    "nice": "n",
    "nohup": "",
    "setsid": "",
    "stdbuf": "ioe",
    "sudo": "ugpCDhrtTU",
    "time": "fo",
    "timeout": "ks",
}

# `LC_ALL=C cat ...` keeps the command position: the assignment is not the command.
ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=")

# Punctuation that cannot be part of a path, so a fragment between two of them may be one.
NOT_PATH = re.compile(r"[^A-Za-z0-9_.@+~/-]+")

# A glob that gives only committed references, such as `.env*.example`.
EXAMPLE_GLOB = re.compile(r"\.env[\w.*?-]*\.example(?![\w.*?\[-])")

# The shell operators and blanks that end a word. A `$` stays, so the regex `^ *$` keeps `*$`.
SHELL_SPLIT = re.compile(r"[\s;|&()<>`]+")

# The punctuation that can sit next to a glob word: that of program text, and the `=` and `:` of
# `--include=.env*` and `HEAD:.env*`.
PROGRAM_SPLIT = re.compile(r"[,\[\](){}'\"=:]+")

# A special parameter that expands to a number: `$?`, `$#`, `$!` and `$$`.
NUMBER_PARAM = re.compile(r"\$[?#!$]")

# An expansion that can stand for any text: `$0` to `$9`, `$*`, `$@`, `$-`, `$name` and `${...}`.
TEXT_EXPANSION = re.compile(r"\$[0-9*@-]|\$\{[^}]*\}|\$[A-Za-z_][A-Za-z0-9_]*")

# A `${...}` with its name and subscript: the group is the text after them, such as `:-*.pem`.
PARAMETER = re.compile(
    r"\$\{[#!]?(?:[A-Za-z_][A-Za-z0-9_]*|[0-9]+|[*@#?$!-])(?:\[[^\]]*\])?([^}]*)\}"
)

# An argument of a function or a script. The line shows its value where it calls the function.
ARGUMENT = re.compile(r"\$[0-9@*]|\$\{[0-9@*][^}]*\}")

# The default text of `${name:-text}` and `${name:=text}`.
DEFAULT_TEXT = re.compile(r"\$\{[A-Za-z_][A-Za-z0-9_]*:?[-=]([^}]*)\}")

# An ANSI-C quoted string, `$'...'`, whose backslash escapes bash decodes.
ANSI_C = re.compile(r"\$'((?:[^'\\]|\\.)*)'")
ANSI_C_ESCAPE = re.compile(
    r"\\(x[0-9A-Fa-f]{1,2}|u[0-9A-Fa-f]{1,4}|U[0-9A-Fa-f]{1,8}|[0-7]{1,3}|c.|.)"
)

# The letter escapes of `$'...'`.
ANSI_C_LETTERS = {
    "a": "\x07",
    "b": "\b",
    "e": "\x1b",
    "E": "\x1b",
    "f": "\f",
    "n": "\n",
    "r": "\r",
    "t": "\t",
    "v": "\v",
}

# `$IFS` and `${IFS}` split words as a blank does.
IFS = re.compile(r"\$\{IFS[^}]*\}|\$IFS(?![A-Za-z0-9_])")

# The only characters the line that opens an exempt heredoc may hold.
LINE_CHARS = re.compile(r"[A-Za-z0-9_./ \t<>'-]*")

# A heredoc delimiter this guard is certain of.
DELIMITER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")

# A plain relative path: no glob, expansion, substitution, `~`, no leading `/` or `-`, and no
# segment that starts with `.`, so `.git/hooks/x`, `.claude/x` and `../x` are out.
RELATIVE_PATH = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*(/[A-Za-z0-9_][A-Za-z0-9_.-]*)*")

# A file name that a shell or an interpreter runs as a script.
SCRIPT_NAME = re.compile(r"\.(sh|bash|zsh|py|mjs|js|cjs|mts|ts|rb|pl|ps1|fish)$", re.IGNORECASE)

# The flags `git commit -F -` and `git tag -F -` may carry. Each one is a whole word: no
# abbreviation.
GIT_FLAGS = {
    "commit": {"-a", "--all", "--amend", "--allow-empty", "-q", "--quiet", "-s", "--signoff"},
    "tag": {"-a", "--annotate", "-s", "--sign", "-f", "--force"},
}

# The name `git tag` takes.
TAG_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_./-]*")


class Names:
    """The credential names of the project: the config entries and the glob targets."""

    def __init__(self, cfg: Any) -> None:
        extra = hookio.patterns(hookio.harness_value(cfg, "secretFiles"), HOOK) + hookio.patterns(
            hookio.harness_value(cfg, "guardedFiles"), HOOK
        )
        self.extra = [(entry, hookio.name_pattern(entry["pattern"])) for entry in extra]
        self.plain = hookio.plain_env_test(cfg, HOOK)
        # Names a glob is tested against: a pattern that could expand to one of them reads it.
        self.glob_targets = [".env", ".env.local", ".env.production"] + [
            entry["pattern"] for entry in extra if not re.search(r"[*?]", entry["pattern"])
        ]
        configured = hookio.harness_value(cfg, "envCommand")
        self.env_command = configured if isinstance(configured, str) and configured else "ah env"
        self.env_commands = hookio.env_commands(cfg)
        # Every base name that `is_credential` can accept, for a cheap first test of a folder.
        self.suspects = re.compile(
            "|".join(
                [
                    *(rx.pattern for _, rx in self.extra),
                    *(SECRET_BASENAME.pattern, KEY_BASENAME.pattern),
                    r"credentials|hosts\.yml|\.npmrc|.+\.json",
                ]
            ),
            re.IGNORECASE,
        )

    def disk(self) -> Disk:
        """A fresh view of the disk, with its own entry limit."""
        return Disk(lambda path: is_credential(path, self, True), self.suspects)


def decode_escape(esc: str) -> str:
    """One escape of `$'...'` decoded. A code point past U+10FFFF or a surrogate gives U+FFFD."""
    if esc[0] in "xuU":
        point = int(esc[1:], 16)
        return "�" if point > 0x10FFFF or 0xD800 <= point <= 0xDFFF else chr(point)
    if esc[0] in "01234567":
        return chr(int(esc, 8) & 0xFF)
    if esc.startswith("c"):
        # A `\c` at the end of the string has no character to control. Node read it as NUL.
        return chr(ord(esc[1]) & 0x1F) if len(esc) > 1 else "\x00"
    return ANSI_C_LETTERS.get(esc, esc)


def decode_ansi_c(text: str) -> str:
    """The text of each `$'...'` with its escapes decoded, so `$'\\x2eenv'` reads as `.env`.

    A quote or a backslash in the decoded text is literal data to bash, so it becomes `_` and
    cannot change where the guard splits words.
    """

    def decode(found: re.Match[str]) -> str:
        body = ANSI_C_ESCAPE.sub(lambda m: decode_escape(m.group(1)), found.group(1))
        return re.sub(r"['\"\\]", "_", body)

    return ANSI_C.sub(decode, text)


def exempt_shape(args: list[str], target: str | None) -> bool:
    """True when the words, without the heredoc and its one stdout redirection, are an exempt
    shape: `cat` alone, or `git commit|tag ... -F -` with only the flags of `GIT_FLAGS` (and the
    tag name)."""
    if len(args) == 1 and args[0] == "cat":
        return True
    if len(args) < 2:
        return False
    git, verb, *rest = args
    if git != "git" or target is not None or verb not in GIT_FLAGS:
        return False
    if "-F" not in rest:
        return False
    at = rest.index("-F")
    if at + 1 >= len(rest) or rest[at + 1] != "-":
        return False
    others = rest[:at] + rest[at + 2 :]
    names = [a for a in others if a not in GIT_FLAGS[verb]]
    if verb == "commit":
        return not names
    return len(names) == 1 and TAG_NAME.fullmatch(names[0]) is not None


def scanned_text(command: str) -> str:
    """The text this guard scans: the whole command, or only its first line when the command is
    one exempt heredoc.

    A heredoc body is data: a scan of it would deny a commit whose message names `grep` and a
    file. The exemption is an allowlist of exact shapes, listed in docs/hooks.md ("Heredocs and
    key names in the read guard"). Anything else on the line gets every byte scanned. The body
    ends at the first line that equals the delimiter, and only blanks may follow it. An unquoted
    body with a `$` or a backtick is scanned, because bash expands it.
    """
    newline = command.find("\n")
    if newline < 0:
        return command
    line = command[:newline]
    if not LINE_CHARS.fullmatch(line):
        return command
    parts = [w for w in re.split(r"[ \t]+", line) if w != ""]
    args: list[str] = []
    delimiter: str | None = None
    quoted = False
    target: str | None = None
    k = 0
    while k < len(parts):
        part = parts[k]
        if part.startswith("<<"):
            if delimiter is not None:
                return command
            if len(part) > 2:
                word = part[2:]
            else:
                k += 1
                word = parts[k] if k < len(parts) else ""
            in_quotes = re.fullmatch(r"'([^']*)'", word)
            delimiter = in_quotes.group(1) if in_quotes else word
            quoted = in_quotes is not None
            if not DELIMITER.fullmatch(delimiter):
                return command
        elif part.startswith(">"):
            if target is not None:
                return command
            if len(part) > 1:
                target = part[1:]
            else:
                k += 1
                target = parts[k] if k < len(parts) else ""
            plain = RELATIVE_PATH.fullmatch(target) and not SCRIPT_NAME.search(target)
            if target != "/dev/null" and not plain:
                return command
        elif re.search(r"[<>']", part):
            return command
        else:
            args.append(part)
        k += 1
    if delimiter is None or not exempt_shape(args, target):
        return command
    lines = command[newline + 1 :].split("\n")
    if delimiter not in lines:
        return command
    end = lines.index(delimiter)
    if any(rest.strip() != "" for rest in lines[end + 1 :]):
        return command
    if not quoted and re.search(r"[$`]", "\n".join(lines[:end])):
        return command
    return line


def script_operands(args: list[Word], options: ScriptOptions) -> list[Word]:
    """The words of `args` that a grep, sed or rg run reads as a script, not as a path.

    That is the value of each script option (`-e`), else the first operand. An unknown option
    gives no word, so a value that the guard cannot place is never read as a script.
    """
    scripts: list[Word] = []
    operands: list[Word] = []
    script_from_option = False
    options_end = False
    i = 0
    while i < len(args):
        word = args[i]
        text = word.text
        if options_end or text == "-" or not text.startswith("-"):
            operands.append(word)
        elif text == "--":
            options_end = True
        elif text.startswith("--"):
            name, inline, _ = text.partition("=")
            if name in options.long_flags:
                pass
            elif name in options.long_values | options.long_scripts | options.long_script_files:
                script_from_option = script_from_option or name not in options.long_values
                value = word if inline else (args[i + 1] if i + 1 < len(args) else None)
                if not inline:
                    i += 1
                if name in options.long_scripts and value is not None:
                    scripts.append(value)
            else:
                return []
        else:
            for at, letter in enumerate(text[1:], start=1):
                if letter in options.flags:
                    continue
                if letter not in options.values + options.scripts + options.script_files:
                    return []
                script_from_option = script_from_option or letter not in options.values
                attached = at + 1 < len(text)
                value = word if attached else (args[i + 1] if i + 1 < len(args) else None)
                if not attached:
                    i += 1
                if letter in options.scripts and value is not None:
                    scripts.append(value)
                break
        i += 1
    if not script_from_option and operands:
        scripts.append(operands[0])
    return scripts


def stage_patterns(stage: list[Word]) -> tuple[list[Word], list[str]]:
    """The words of one stage that its command reads as a pattern or a script, not as a path,
    and the name patterns that pick the files of a `find`.

    A `find` pattern after `-not` or `!` drops names, so it is a pattern, when the expression has
    no join, no group and no action in front of it. Any other `find` pattern picks names that a
    pipe to `xargs cat` or a `-exec cat` reads, so it stays a pick.
    """
    while stage and ASSIGNMENT.match(stage[0].text):
        stage = stage[1:]
    if not stage:
        return [], []
    name, args = basename(stage[0].text), stage[1:]
    if name == "find":
        # A join, a group or an earlier action can turn a dropped name into a read one.
        texts = [a.text for a in args]
        joined = any(t in FIND_JOINS or t in ("(", ")") for t in texts)
        acts = next((i for i, t in enumerate(texts) if t in FIND_OUTPUTS), len(texts))
        patterns: list[Word] = []
        picks: list[str] = []
        for i in range(len(args) - 1):
            if args[i].text not in FIND_PATTERNS:
                continue
            negated = i > 0 and args[i - 1].text in FIND_NOT
            twice = i > 1 and args[i - 2].text in FIND_NOT
            if i < acts and not joined and negated and not twice:
                patterns.append(args[i + 1])
            else:
                # `-iname` and the other `-i` tests ignore case, and every credential name is
                # lower case.
                pick = args[i + 1].text
                picks.append(pick.lower() if args[i].text.startswith("-i") else pick)
        return patterns, picks
    if name == "git":
        verb = git_subcommand(args)
        if verb is not None and args[verb].text in REF_VERBS:
            return ref_patterns(args[verb + 1 :]), []
        excludes, specs = git_pathspecs(args)
        forms = [form for spec in specs for form in pathspec_forms(spec.text)]
        return excludes + search_scripts(stage), forms
    return search_scripts(stage), []


def search_scripts(stage: list[Word]) -> list[Word]:
    """The words of one stage that a grep, rg, `git grep` or sed run reads as its script.

    The tool matches a script against lines, so a name in it names no file. A sed script counts
    only when `sed_script_words` can vouch for it.
    """
    while stage and ASSIGNMENT.match(stage[0].text):
        stage = stage[1:]
    if not stage:
        return []
    name, args = basename(stage[0].text), stage[1:]
    if name == "git":
        verb = git_subcommand(args)
        if verb is None or args[verb].text != "grep":
            return []
        return script_operands(args[verb + 1 :], GIT_GREP_OPTIONS)
    if name == "sed":
        found = sed_script_words([a.text for a in args])
        return [] if found is None else [args[k] for k in found]
    options = SCRIPT_TOOLS.get(name)
    return [] if options is None else script_operands(args, options)


def git_subcommand(args: list[Word]) -> int | None:
    """The index of the git subcommand in `args`, past the global options and their values."""
    k = 0
    while k < len(args) and args[k].text.startswith("-"):
        k += 2 if args[k].text in GIT_VALUE_OPTIONS else 1
    return k if k < len(args) else None


def ref_patterns(args: list[Word]) -> list[Word]:
    """The quoted words after `git branch`, `git tag` or `git for-each-ref`: ref patterns.

    A message file of `git tag -F` or `--file` is a path, so a stage with one gives no word.
    """
    if any(re.match(r"-F|--file", a.text) for a in args):
        return []
    return [a for a in args if not a.text.startswith("-")]


def exclusions(stage: list[Word]) -> list[Word]:
    """The words of one stage that name files its command leaves out: a `find` name after `!`,
    and the value of an exclude option. They read nothing."""
    while stage and ASSIGNMENT.match(stage[0].text):
        stage = stage[1:]
    if not stage:
        return []
    name, args = basename(stage[0].text), stage[1:]
    if name == "find":
        return [word for word in stage_patterns(stage)[0] if not word.open_glob]
    if name not in EXCLUDERS:
        return []
    found: list[Word] = []
    for word, after in zip(args, [*args[1:], None], strict=True):
        option, inline, value = word.text.partition("=")
        if option not in EXCLUDE_OPTIONS and not (name == "rg" and option in RG_GLOBS):
            continue
        held = word if inline else after
        dropped = value if inline else after.text if after is not None else ""
        if held is None or (option in RG_GLOBS and not dropped.startswith("!")):
            continue
        if inline or not held.open_glob:
            found.append(held)
    return found


def name_filters(stage: list[Word], names: Names) -> list[Word]:
    """The name filter values of a grep or rg stage that the glob scan skips.

    A filter drops files from a recursive search, and the same search with no filter reads every
    file, so a filter reads nothing more. A filter that names a credential family by its literal
    part (`*.pem`, `.env*`) or the start of a guarded name (`vault*`), or that holds a bracket
    class, still counts. An unquoted `--include=*` is safe: every name that bash makes of it
    starts with `--include=`.
    """
    if not stage or stage[0].text not in SCRIPT_TOOLS:
        return []
    found: list[Word] = []
    args = stage[1:]
    for k, word in enumerate(args):
        name, inline, value = word.text.partition("=")
        if inline and name in FILTER_OPTIONS:
            found.extend([word] if broad_filter(value, names) else [])
        elif word.text in FILTER_OPTIONS and k + 1 < len(args):
            value_word = args[k + 1]
            if not value_word.open_glob and broad_filter(value_word.text, names):
                found.append(value_word)
    return found


def broad_filter(glob: str, names: Names) -> bool:
    """True when the name filter `glob` names no credential family by its literal part, and its
    literal start (`vault` of `vault*`) starts no guarded name."""
    start = re.split(r"[*?]", basename(glob))[0]
    if "[" in glob or (
        re.search(r"[A-Za-z0-9]", start)
        and any(basename(t).startswith(start) for t in names.glob_targets)
    ):
        return False
    for fill in (re.sub(r"[*?]", letter, glob) for letter in ("", "x")):
        base = basename(fill)
        if base.endswith(".example"):
            continue
        if SECRET_BASENAME.fullmatch(base) or KEY_BASENAME.fullmatch(base):
            return False
    return True


def sed_script_words(args: list[str]) -> list[int] | None:
    """The indexes of the script words of a sed stage.

    None when an option is unknown, a script comes from a file (`-f`), or a script is not plain
    (see `plain_sed_script`).
    """
    scripts: list[int] = []
    operands: list[int] = []
    from_option = False
    k = 0
    while k < len(args):
        text = args[k]
        if text == "--" or not text.startswith("-") or text == "-":
            operands.append(k)
        elif text in ("-e", "--expression"):
            from_option = True
            scripts.append(k + 1)
            k += 1
        elif text not in SED_LONG_FLAGS and not SED_FLAG.fullmatch(text):
            return None
        k += 1
    operands = [k for k in operands if args[k] != "--"]
    if not from_option:
        scripts = operands[:1]
    if not scripts or any(k >= len(args) or not plain_sed_script(args[k]) for k in scripts):
        return None
    return scripts


def plain_sed_script(script: str) -> bool:
    """True when every sed command of `script` is `s`, `y`, `p`, `d`, `q`, `=`, `n` or `N`, with
    plain addresses and with `g`, `p`, `i`, `I`, `m`, `M` or a number as `s` flags.

    No such command runs a program, reads a file or writes one: `e`, `r`, `w`, the `e` and `w`
    flags of `s`, a block and a label are out.
    """
    at = 0
    while True:
        at = skip(script, at, " \t\n;")
        if at >= len(script):
            return True
        found = sed_address(script, at)
        if found is None:
            return False
        at = skip(script, found, " \t")
        if script.startswith("!", at):
            at = skip(script, at + 1, " \t")
        found = sed_command(script, at)
        if found is None:
            return False
        at = skip(script, found, " \t")
        if at < len(script) and script[at] not in ";\n":
            return False


def skip(text: str, at: int, chars: str) -> int:
    while at < len(text) and text[at] in chars:
        at += 1
    return at


def sed_address(script: str, at: int) -> int | None:
    """The end of the optional address range of a sed command that starts at `at`."""
    end = sed_one_address(script, at)
    if end is None or not script.startswith(",", end):
        return end
    step = re.match(r"[+~]\d+", script[end + 1 :])
    return end + 1 + len(step.group(0)) if step else sed_one_address(script, end + 1)


def sed_one_address(script: str, at: int) -> int | None:
    """The end of one sed address at `at`: a number, `$`, `/re/` or `\\%re%`, or no address."""
    number = re.match(r"\d+(~\d+)?|\$", script[at:])
    if number:
        return at + len(number.group(0))
    if script.startswith("\\", at) and at + 1 < len(script):
        end = sed_delimited(script, at + 2, script[at + 1])
    elif script.startswith("/", at):
        end = sed_delimited(script, at + 1, "/")
    else:
        return at
    return None if end is None else skip(script, end, "IM")


def sed_delimited(script: str, at: int, delimiter: str) -> int | None:
    """The index after the next `delimiter` from `at` that no backslash escapes."""
    while at < len(script):
        if script[at] == "\\":
            at += 2
            continue
        if script[at] == "\n":
            return None
        if script[at] == delimiter:
            return at + 1
        at += 1
    return None


def sed_command(script: str, at: int) -> int | None:
    """The end of one plain sed command at `at`, or None for any other command."""
    if at >= len(script):
        return None
    letter = script[at]
    if letter in "pdq=nN":
        return skip(script, at + 1, "0123456789") if letter == "q" else at + 1
    if letter not in "sy" or at + 1 >= len(script) or script[at + 1] in "\\\n":
        return None
    delimiter = script[at + 1]
    end = sed_delimited(script, at + 2, delimiter)
    end = None if end is None else sed_delimited(script, end, delimiter)
    if end is None:
        return None
    return skip(script, end, "gpiImM0123456789") if letter == "s" else end


def git_pathspecs(args: list[Word]) -> tuple[list[Word], list[Word]]:
    """The exclude pathspecs of a git stage, and the quoted pathspecs that pick names.

    git matches a quoted pathspec itself, and its `*` and `?` also match a name that starts with
    `.`. An exclude pathspec drops names, so it reads no file. Without `--`, git reads each word
    after the subcommand that is no option as a pathspec, except the pattern of `git grep`.
    """
    texts = [a.text for a in args]
    excludes = [a for a in args if not a.open_glob and is_exclude_pathspec(a.text)]
    candidates = args[texts.index("--") + 1 :] if "--" in texts else git_operands(args)
    picks = [
        a
        for a in candidates
        if not a.open_glob and a not in excludes and re.search(r"[*?[]", a.text)
    ]
    return excludes, picks


def pathspec_forms(text: str) -> list[str]:
    """The pattern of a pathspec without its magic, as written and in lower case.

    The `icase` magic, `--icase-pathspecs` and `GIT_ICASE_PATHSPECS` fold case, so the name
    test reads both forms: folding can change a class such as `[!A-Z]`.
    """
    pattern = MAGIC_PREFIX.sub("", text, count=1)
    return [pattern, pattern.lower()]


def is_exclude_pathspec(text: str) -> bool:
    """True for a pathspec with the short exclude magic, or with `exclude` in its long magic."""
    long = LONG_MAGIC.match(text)
    if long is not None:
        return "exclude" in (entry.strip() for entry in long.group(1).split(","))
    return EXCLUDE_SHORT_MAGIC.match(text) is not None


def git_operands(args: list[Word]) -> list[Word]:
    """The words after the git subcommand that are no option.

    The global options before the subcommand and their values are skipped. The pattern of
    `git grep` counts too: telling it from a pathspec needs every option form of git, and a
    pattern that is no glob of a credential name passes the name test anyway.
    """
    k = 0
    while k < len(args) and args[k].text.startswith("-"):
        k += 2 if args[k].text in GIT_VALUE_OPTIONS else 1
    return [a for a in args[k + 1 :] if not a.text.startswith("-")]


@dataclass
class Blanks:
    """The spans of a command that a scan skips, and the name patterns of each `find`.

    `glob` is for the glob scan and `named` for the literal name scan.
    """

    glob: list[tuple[int, int]]
    named: list[tuple[int, int]]
    picks: list[str]

    def shifted(self, by: int) -> Blanks:
        return Blanks(
            [(a + by, b + by) for a, b in self.glob],
            [(a + by, b + by) for a, b in self.named],
            self.picks,
        )


def span(word: Word) -> tuple[int, int]:
    return word.start, word.end


def without_patterns(text: str, names: Names) -> tuple[str, list[str]]:
    """`text` with each word that the glob scan skips blanked, and the name patterns of each
    `find` (see `command_blanks`)."""
    blanks = command_blanks(text, names)
    return blanked(text, blanks.glob), blanks.picks


def command_blanks(text: str, names: Names, inner: bool = False) -> Blanks:
    """The words of `text` that read no file by their name or their glob.

    A quoted pattern is a dropped `find` name, an exclude pathspec, a ref pattern of git or a
    script of grep, rg, `git grep` or a plain sed. Bash does not expand it, and the tool matches
    it against names or lines. A pattern with a glob character outside quotes stays, because
    bash expands it to file names first. A broad name filter of grep or rg and each word of a
    stage of `name_only_stages` are skipped too. A script and a stage of names also skip the
    literal name scan. A heredoc body is no command line, and a `$(...)` inside double quotes
    is one (`inner`).
    """
    masked = heredoc_masked(text)
    spans = word_spans(masked)
    listings = set() if inner else {w[0].start for w in name_only_stages(spans, masked)}
    out = Blanks([], [], [])
    stage: list[Word] = []
    for word in [*spans, None]:
        if word is not None and not word.operator:
            stage.append(word)
            continue
        if stage and stage[0].start in listings:
            keep = [w for w in stage[1:] if stage[0].text == "ls" or not w.open_glob]
            out.glob.extend(map(span, keep))
            out.named.extend(map(span, keep))
        else:
            patterns, picks = stage_patterns(stage)
            out.glob.extend(span(w) for w in patterns if not w.open_glob)
            out.glob.extend(map(span, name_filters(stage, names)))
            out.named.extend(span(w) for w in search_scripts(stage) if not w.open_glob)
            left_out = [span(w) for w in exclusions(stage)]
            out.glob.extend(left_out)
            out.named.extend(left_out)
            out.picks.extend(picks)
        stage = []
    for start, end in substitutions(masked):
        found = command_blanks(masked[start:end], names, inner=True).shifted(start)
        out.glob.extend(found.glob)
        out.named.extend(found.named)
        out.picks.extend(found.picks)
    return out


# The words that make a later command see the output of a listing: a loop, a group, a condition,
# a function, `coproc`, and `exec` and `eval`, which redirect or rerun the rest of the line.
CONTROL_WORDS = {
    *("for", "while", "until", "select", "if", "case", "do", "done", "then", "else", "elif"),
    *("fi", "esac", "function", "coproc", "exec", "eval"),
}
# The redirections that leave the output of a listing on its way to the terminal.
QUIET_REDIRECTS = {"2>/dev/null", ">/dev/null", "1>/dev/null", "2>&1"}
# The actions of `find` that run, write or delete. Without one, `find` prints names.
FIND_WRITES = {"-fprint", "-fprint0", "-fprintf", "-fls", "-delete", *FIND_ACTIONS}


# The options of `git ls-files` that pick files and take no value.
LS_FILES_OPTION = re.compile(
    r"-[comdui]+|--(cached|others|modified|deleted|ignored|exclude-standard)"
)
# The git subcommands that print the contents of the files that a pathspec picks.
GIT_CONTENT_VERBS = {"grep", "diff", "show", "log", "archive"}
# The git subcommands that read a message from `-F -`.
GIT_MESSAGE_VERBS = {"commit", "tag", "merge", "notes"}


def git_message(args: list[Word]) -> bool:
    """True when the git arguments read a message from stdin: `commit`, `tag`, `merge` or
    `notes` with `-F -`, `--file -` or `--file=-`, and no option that reads names from stdin."""
    at = git_subcommand(args)
    if at is None or args[at].text not in GIT_MESSAGE_VERBS:
        return False
    texts = [w.text for w in args[at + 1 :]]
    if any("stdin" in t or "from-file" in t for t in texts):
        return False
    return "--file=-" in texts or any(
        option in ("-F", "--file") and value == "-" for option, value in pairwise(texts)
    )


def message_heredoc(line: str, opening: re.Match[str]) -> bool:
    """True when the one heredoc of `line` has a quoted delimiter and is the message of a git
    step (`git_message`), whose output goes to the terminal or through a pipe into filters of
    `LISTING_FILTERS`."""
    quoted = opening.group(2) != "" or "\\" in opening.group(0)
    if not quoted or line.count("<") != 2 or re.search(r"[#`(){}]", line):
        return False
    if line.endswith("\\") or line[opening.end() :][:1] not in ("", " ", "\t", ";", "&", "|"):
        return False
    commands = simple_commands(word_spans(line))
    at = next(
        (k for k, (_, redirects, _) in enumerate(commands) if any("<<" in r for r in redirects)),
        None,
    )
    if at is None:
        return False
    stage, redirects, joiner = commands[at]
    if any("<<" not in r and r not in QUIET_REDIRECTS for r in redirects):
        return False
    while stage and ASSIGNMENT.match(stage[0].text):
        stage = stage[1:]
    if not stage or line[stage[0].start : stage[0].end] != "git" or not git_message(stage[1:]):
        return False
    while joiner in ("|", "|&") and at + 1 < len(commands):
        at += 1
        stage, _, joiner = commands[at]
        if not stage or stage[0].text not in LISTING_FILTERS:
            return False
    return True


def without_messages(text: str) -> str:
    """`text` with the body of each git message heredoc (`message_heredoc`) blanked, newlines
    kept. A message can name `*.pem`, and git reads it as text.

    The lines before the heredoc hold no quote, backslash, bracket or `#`, so the line that opens
    it is a command line for certain, and no function of an earlier line stands in for git.
    """
    out: list[str] = []
    pending: list[tuple[str, bool, bool]] = []
    plain = True
    for line in text.split("\n"):
        if pending:
            delimiter, tabs, skip = pending[0]
            closes = (line.lstrip("\t") if tabs else line) == delimiter
            if closes:
                pending.pop(0)
            out.append("" if skip and not closes else line)
            continue
        out.append(line)
        opens = list(HEREDOC_OPEN.finditer(line))
        skip = plain and len(opens) == 1 and message_heredoc(line, opens[0])
        pending.extend((m.group(3), m.group(1) == "-", skip) for m in opens)
        plain = plain and not re.search(r"['\"\\#`(){}]", HEREDOC_OPEN.sub("", line))
    return "\n".join(out)


def name_only_stages(spans: list[Word], text: str) -> list[list[Word]]:
    """The `ls` and `find` stages whose names reach only the terminal.

    `ls` prints names, and `find` with no action of `FIND_WRITES` prints names. A stage counts
    when its output, and the output of each `head`, `tail`, `grep`, `wc` or `cat` that a pipe
    feeds it into, goes to the terminal or `/dev/null`. A substitution, a group, a loop, `$_`,
    `exec`, a redirection to a file and `--files0-from` can carry a name on to a reader, so any
    of them anywhere in the command gives no stage.
    """
    if re.search(r"\$\(|`|<\(|>\(|\$\{?_(?![A-Za-z0-9_])|&>|>\||<>", text):
        return []
    if any(w.text in CONTROL_WORDS or (w.operator and w.text in "(){}") for w in spans):
        return []
    commands = simple_commands(spans)
    found: list[list[Word]] = []
    for k, (stage, _redirects, _joiner) in enumerate(commands):
        if not stage or stage[0].text not in ("ls", "find"):
            continue
        if stage[0].text == "find" and any(w.text in FIND_WRITES for w in stage):
            continue
        if names_reach_terminal(commands, k):
            found.append(stage)
    return found


def names_reach_terminal(commands: list[SimpleCommand], at: int) -> bool:
    """True when the output of command `at` and of each filter a pipe feeds reach the terminal."""
    while True:
        words, redirects, joiner = commands[at]
        if any(r not in QUIET_REDIRECTS for r in redirects):
            return False
        filtered = joiner == "|" and at + 1 < len(commands)
        if not filtered:
            return joiner in ("", ";", "\n", "&&", "||", "&")
        at += 1
        words = commands[at][0]
        if not words or words[0].text not in LISTING_FILTERS:
            return False
        if any("files0" in w.text for w in words):
            return False


def basename(path: str) -> str:
    return path[path.rfind("/") + 1 :]


def remove_quotes(raw: str) -> str:
    """The command after bash quote removal.

    A quote of the other kind inside quotes is a literal character, and so is a backslash
    inside single quotes. So `'"[^"]*"'` keeps its double quotes, and the class stays
    `[^"]`, which matches no credential name. Inside double quotes, a backslash escapes only
    `$`, a backtick, `"`, `\\` and a newline. With a quote that never closes, every quote and
    backslash goes, as the guard read the command before: that reads the widest set of names.
    """
    out: list[str] = []
    quote: str | None = None
    i = 0
    while i < len(raw):
        char = raw[i]
        if quote == "'":
            if char == "'":
                quote = None
            else:
                out.append(char)
        elif quote == '"':
            if char == '"':
                quote = None
            elif char == "\\" and i + 1 < len(raw) and raw[i + 1] in '$`"\\\n':
                i += 1
                out.append(raw[i])
            else:
                out.append(char)
        elif char in ("'", '"'):
            quote = char
        elif char == "\\":
            if i + 1 < len(raw):
                i += 1
                out.append(raw[i])
        else:
            out.append(char)
        i += 1
    if quote is not None:
        return re.sub(r"['\"\\]", "", raw)
    return "".join(out)


def expanded_words(raw: str) -> tuple[list[tuple[str, bool]], str | None]:
    """The blank-separated words of `raw` after quote removal and brace expansion.

    Each word comes with True when a brace group made it. The second value is a word that
    expands past 256 words, which the caller refuses.

    Quotes and backslashes go first, so `'provid''ers.json'` reads as bash reads it. Braces are
    expanded next, so `box.{pem,x}` reads as `box.pem box.x`.
    """
    out: list[tuple[str, bool]] = []
    for word in re.split(r"\s+", remove_quotes(raw)):
        expanded = expand_braces(word)
        if expanded is None:
            return out, word
        out.extend((w, expanded != [word]) for w in expanded)
    return out, None


def named_secret(
    named: str, folders: list[str], keys_by_name: bool, names: Names, program: bool = False
) -> str | None:
    """The first path in the command `named` that is a credential name, or None.

    Split on punctuation rather than taken from the parsed words, so a path inside a `node -e`
    script body is seen too. A `.example` is the committed reference and is never a secret. A key
    name with no `/` counts when it names a file in one of `folders`: in the text of a `program`,
    `field.key` is a property.
    """
    found, too_many = expanded_words(named)
    if too_many is not None:
        return too_many
    for word, from_braces in found:
        for fragment in NOT_PATH.split(EXAMPLE_GLOB.sub(".env.example", word)):
            # `curl -d @.env` names the file after an `@`.
            fragment = fragment.lstrip("@")
            if fragment == "":
                continue
            # A brace group is shell syntax, never script text, so its key name counts by name.
            keys = (
                keys_by_name
                or (from_braces and not program)
                or "/" in fragment
                or any(os.path.exists(os.path.join(folder, fragment)) for folder in folders)
            )
            if is_credential(fragment, names, keys):
                return fragment
    return None


def family_glob(globbed: str, picks: list[str], names: Names, dotglob: bool) -> str | None:
    """The first glob of the command that names a credential family, or None.

    `globbed` is the command without its quoted patterns, and `picks` holds the name patterns of
    `find` and git, which match a name that starts with `.`. Quoted text counts too: a shell that
    a program starts expands it.
    """
    found, too_many = expanded_words(globbed)
    if too_many is not None:
        return too_many
    command = " ".join(word for word, _ in found)
    # Split on the shell operators too, so `*.pem;` and `$(cat *.pem)` give the glob alone. The
    # blank-split words stay too, so a bracket that holds an operator (`id_[r;]sa`) is read whole.
    shell_pieces = [*command.split(), *SHELL_SPLIT.split(command)]
    program_pieces = [p for s in shell_pieces for p in PROGRAM_SPLIT.split(s) if p != s]
    for piece in dict.fromkeys([*shell_pieces, *program_pieces]):
        for form in glob_forms(piece):
            if reads_family(form, names, dotglob, "$" in piece):
                return piece
    return next((pick for pick in picks if reads_family(pick, names, True, False)), None)


def glob_forms(piece: str) -> list[str]:
    """The glob word `piece` with each expansion as `*`, and with the default text of each
    `${name:-text}`. No form when the word holds no glob character of its own."""
    # The `*` and `?` of `$*` and `$?` are no glob, so the test runs without the expansions. A
    # `${...}` keeps the text after its name and subscript, so the glob of `${x:-*.pem}` counts
    # and the subscript of `${PIPESTATUS[0]}` does not. Its text can hold a `/`, so a piece with
    # `${` is tested whole, and any other piece by its base name.
    probe = NUMBER_PARAM.sub("", piece)
    probe = re.sub(r"\$[0-9*@-]", "", probe)
    probe = PARAMETER.sub(r"\1", probe)
    probe = re.sub(r"\$\{([^}]*)\}", r"\1", probe)
    probe = re.sub(r"\$[A-Za-z_][A-Za-z0-9_]*", "", probe)
    if not wildcard(probe if "${" in piece else basename(probe)):
        return []
    forms = [piece, DEFAULT_TEXT.sub(r"\1", piece)]
    return [TEXT_EXPANSION.sub("*", NUMBER_PARAM.sub("0", form)) for form in dict.fromkeys(forms)]


def reads_family(word: str, names: Names, any_dot: bool, expanded: bool) -> bool:
    """True when the glob `word` names a credential family.

    With `dotglob` off, bash matches a name that starts with `.` only to a glob that starts with
    a literal `.`. An expansion in front can give that `.`. With `any_dot`, the glob matches such
    a name as `find` does.
    """
    base = basename(word)
    if not wildcard(base) or base.endswith(".example"):
        return False
    dot = any_dot or base.startswith(".") or (base.startswith("*") and expanded)
    if SECRET_BASENAME.fullmatch(base) or any(rx.fullmatch(base) for _, rx in names.extra):
        return True
    return names_family(base, [n for n in names.glob_targets if dot or not n.startswith(".")])


class Match(NamedTuple):
    """A word or a listing of the command, and the credential file it gives. The file is None
    when the walk of a listing stopped at its limit."""

    text: str
    path: str | None


def parsed(text: str) -> list[shell_steps.Step]:
    """The steps of `text`. Text that the parser cannot read is one step that can expand each
    word."""
    try:
        return shell_steps.parse(text)
    except shell_steps.ShellSyntaxError:
        words = [w for w in SHELL_SPLIT.split(remove_quotes(text)) if w]
        return [shell_steps.Step([shell_steps.Word(w, w, 0, 0, expands=True) for w in words])]


class Line(NamedTuple):
    """A command line that the command runs, traced to its commands."""

    flow: Flow
    # Where the line starts in the whole text, or None for text that bash reads anew.
    offset: int | None
    # The line is a substitution, so its output goes into another command.
    printed: bool


def command_lines(
    text: str, place: Place, offset: int | None = 0, printed: bool = False
) -> Iterator[Line]:
    """`text` and each command line inside it: its substitutions, those of its unquoted heredoc
    bodies, and the text that it gives to a shell."""
    flow = trace(text, place)
    yield Line(flow, offset, printed)
    for start, end in flow.outline.substitutions:
        inner = None if offset is None else offset + start
        yield from command_lines(text[start:end], flow.at(start), inner, printed=True)
    fed = shell_fed(flow)
    for k, command in enumerate(flow.commands):
        scripts = shell_scripts(texts_of(command))
        for doc in command.step.heredocs:
            if k in fed:
                scripts.append(doc.body)
            if not doc.quoted:
                # A quote in a body is a plain character.
                body = re.sub(r"['\"]", "_", doc.body)
                for start, end in substitutions(body, backticks=True):
                    yield from command_lines(doc.body[start:end], command.place, None, True)
        for script in scripts:
            yield from command_lines(script, command.place, None)


def texts_of(command: Command) -> list[str]:
    return [word.text for word in command.step.words]


def unprefixed(texts: list[str]) -> list[str]:
    """`texts` without the assignments and the programs of `PREFIXES` in front of the command."""
    while texts and (ASSIGNMENT.match(texts[0]) or basename(texts[0]) in PREFIXES):
        prefix, texts = basename(texts[0]), texts[1:]
        values = PREFIXES.get(prefix, "")
        while texts and texts[0].startswith("-") and prefix in PREFIXES:
            takes = len(texts[0]) == 2 and texts[0][1] in values
            texts = texts[2 if takes else 1 :]
        if prefix == "timeout":
            texts = texts[1:]
    return texts


def shell_words(texts: list[str]) -> list[str]:
    """The words after the shell that the step `texts` runs on this machine, else none."""
    run = unprefixed(texts)
    if not run or basename(run[0]) in REMOTE:
        return []
    at = next((k for k, text in enumerate(run) if basename(text) in SHELLS), None)
    if at is None:
        return []
    # `busybox sh` names its shell in the second word.
    return run[at + 2 :] if basename(run[at]) == "busybox" else run[at + 1 :]


def shell_scripts(texts: list[str]) -> list[str]:
    """The command lines that the step `texts` gives to a shell: `sh -c <line>` and `eval`."""
    if texts[:1] == ["eval"]:
        return [" ".join(texts[1:])]
    return [
        line
        for option, line in pairwise(shell_words(texts))
        if re.fullmatch(r"-[A-Za-z]*c[A-Za-z]*", option)
    ]


def runs_stdin(texts: list[str]) -> bool:
    """True when the step `texts` is a shell that reads its commands from its stdin."""
    run = unprefixed(texts)
    if not run or basename(run[0]) in READERS:
        return run[:1] in (["."], ["source"]) and run[1:2] != [] and run[1] in STDIN_PATHS
    if not any(basename(text) in SHELLS for text in run) or basename(run[0]) in REMOTE:
        return False
    rest = shell_words(texts)
    while rest and rest[0][:1] in ("-", "+") and rest[0] not in ("-", "--"):
        letters = "" if rest[0].startswith("--") else rest[0][1:]
        if "c" in letters or "s" in letters:
            return "c" not in letters
        takes = letters[-1:] in ("o", "O") or rest[0] in ("--rcfile", "--init-file")
        rest = rest[2 if takes else 1 :]
    if rest and rest[0] in ("-", "--"):
        rest = rest[1:]
    return not rest or rest[0] in STDIN_PATHS


def shell_fed(flow: Flow) -> set[int]:
    """The commands of `flow` whose heredoc a shell runs: a shell, and a `cat` or a `tee` that a
    pipe feeds into one."""
    out: set[int] = set()
    for k, command in enumerate(flow.commands):
        if runs_stdin(texts_of(command)):
            passed = (s for s in command.sources if texts_of(flow.commands[s])[:1] in PASSES)
            out.update((k, *passed))
    return out


# The commands that hand their stdin on as it is.
PASSES = (["cat"], ["tee"])


def program_spans(lines: list[Line]) -> list[tuple[int, int]]:
    """The spans of the whole text that hold program text: a heredoc body that no shell runs, and
    the text after `python3 -c` or `node -e`."""
    out: list[tuple[int, int]] = []
    for line in lines:
        if line.offset is None:
            continue
        fed = shell_fed(line.flow)
        for k, command in enumerate(line.flow.commands):
            docs = [] if k in fed else command.step.heredocs
            spans = [(doc.start, doc.end) for doc in docs]
            spans += [(word.start, word.end) for word in inline_programs(command.step.words)]
            out.extend((line.offset + start, line.offset + end) for start, end in spans)
    return [(start, end) for start, end in out if end > start]


def inline_programs(step: list[shell_steps.Word]) -> list[shell_steps.Word]:
    """The word of a step that an interpreter runs as its program. The option stands right after
    the interpreter and its flags."""
    at = next((k for k, w in enumerate(step) if INTERPRETER.fullmatch(basename(w.text))), None)
    for option, word in pairwise(step[at + 1 :] if at is not None else []):
        if not option.text.startswith("-"):
            break
        if PROGRAM_OPTION.fullmatch(option.text):
            return [word]
    return []


# The text in front of an item of `files=(a b)`. The parser reads the items as a command.
ARRAY_ITEMS = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\+?=\([^()]*$")


def glob_match(line: Line, outer: bool, names: Names, disk: Disk, dotglob: bool) -> Match | None:
    """The first glob word of `line` that matches a credential file on disk. `outer` is the whole
    command, whose `ls` and `find` words can reach only the terminal."""
    text = line.flow.text
    for step in parsed(blanked(text, command_blanks(text, names, inner=not outer).glob)):
        place = line.flow.at(first(step))
        # The patterns of `case` and `[[` match text. A glob in command position is such a
        # pattern too, on a line after `case`.
        tests = [w.text for w in step.words[:1]] in (["case"], ["[["])
        items = 0 if ARRAY_ITEMS.search(text[: max(first(step), 0)]) else 1
        for word in [] if tests else [*step.words[items:], *step.redirects]:
            path = word_match(word.text, word, place, disk, dotglob)
            if path is not None:
                return Match(word.text, path)
        for word in step.assignments:
            value = word.text.partition("=")[2]
            path = word_match(value, word, place, disk, dotglob) if word.expands else None
            if path is not None:
                return Match(value, path)
    return None


def word_match(
    text: str, word: shell_steps.Word, place: Place, disk: Disk, dotglob: bool
) -> str | None:
    """The credential file that the text of the shell word `word` can give to a reader, or None.

    Bash expands a glob that a variable brings in only outside quotes, and there it also splits
    the value at its blanks.
    """
    opened = word.expands or word.hidden
    for part in (expand_braces(text) or []) if opened else [text]:
        part = without_substitutions(part)
        if not word.expands:
            part = as_literal(part)
        for form in place.forms(part, as_words if word.expands else as_literal):
            for piece in form.split(SPLIT):
                found = path_match(piece, opened, piece != part, place, disk, dotglob)
                if found is not None:
                    return found
    return None


def path_match(
    text: str, opened: bool, filled: bool, place: Place, disk: Disk, dotglob: bool
) -> str | None:
    """The credential file that the path or glob `text` names on disk, or None.

    An expansion in the base name reads as `*`. A path with a computed folder gives none. A path
    with a value filled in is looked up as it is: the name scan never saw it.
    """
    folder, slash, base = text.rpartition("/")
    varied = TEXT_EXPANSION.search(NUMBER_PARAM.sub("0", base))
    if re.search(r"[$`]", folder) or (not slash and varied and varied.start() == 0):
        return None
    if ARGUMENT.fullmatch(base):
        return None
    base = TEXT_EXPANSION.sub("*", NUMBER_PARAM.sub("0", base))
    globs = opened and (wildcard(base) or wildcard(folder))
    if not (globs or filled or base in PLACED_NAMES):
        return None
    dots = dotglob or varied is not None
    found = (disk.glob(path, dots) for path in place.paths(folder + slash + base))
    return next((path for path in found if path is not None), None)


def is_credential(fragment: str, names: Names, keys: bool) -> bool:
    """True when the path `fragment` names a credential file. A key name counts with `keys`."""
    if any(path in fragment for path in LOGIN_PATHS) or SESSION_PATH.search(fragment):
        return True
    if HOME_NPMRC.fullmatch(fragment) or fragment == os.path.expanduser("~/.npmrc"):
        return True
    base = basename(fragment)
    # A sentence can end in a `.example` name, and its full stop is no part of the name.
    if base.rstrip(".").endswith(".example"):
        return False
    if SECRET_BASENAME.fullmatch(base) or any(rx.fullmatch(base) for _, rx in names.extra):
        return not names.plain(fragment)
    return keys and KEY_BASENAME.fullmatch(base) is not None


def command_words(command: str) -> list[str]:
    """The words the command runs as commands, those of a command substitution inside a word too.

    Leading assignments are stepped over. After a wrapper (`env`, `sh -c`, `timeout 5`) every
    remaining word of that stage is a candidate, each blank-separated piece of it on its own.
    """
    out: list[str] = []
    expect_command = True
    in_wrapper = False
    for token in words(command):
        if token in SEPARATORS:
            expect_command = True
            in_wrapper = False
            continue
        # `find -exec cat {} +` and `fd -x cat` run the word after the action.
        lists = basename(out[-1]) if out else ""
        if token in FIND_ACTIONS or (lists in ("fd", "fdfind") and FD_ACTION.fullmatch(token)):
            expect_command = True
            continue
        # A command substitution inside one word, `"$(cat x)"` or `` `cat x` ``, runs a command.
        inner = re.search(r"\$\(|`", token)
        if inner:
            at = inner.start()
            out.extend(command_words(token[at + (1 if token[at] == "`" else 2) :]))
        if not expect_command and not in_wrapper:
            continue
        if ASSIGNMENT.match(token) or (expect_command and token in KEYWORDS):
            continue
        for piece in re.split(r"\s+", token) if in_wrapper else [token]:
            out.append(piece)
            if basename(piece) in WRAPPERS:
                in_wrapper = True
        expect_command = False
    return out


def reader_in(command: str) -> str | None:
    """A reader the command runs, or `<` when it feeds a file to something's stdin.

    A word in command position is matched by its BASENAME, so `/bin/cat` and `./cat` are the one
    reader `cat` is.
    """
    reader = next((name for name in map(basename, command_words(command)) if name in READERS), None)
    if reader is not None:
        return reader
    # `$(<file)` reads the file into the command line, also inside quotes.
    return "<" if "<" in words(command) or re.search(r"\$\(\s*<", command) else None


FORBIDDEN = "and `.claude/rules/lw/secrets.md` forbids reading one."


def hint_for(path: str, names: Names) -> str:
    base = basename(path)
    hint = next(
        (e.get("hint") for e, rx in names.extra if e.get("hint") and rx.fullmatch(base)), None
    )
    return hint or (
        f"Read `.env.example` for the key names, or ask `{names.env_command}` about a key; "
        "it prints no value."
    )


def name_reason(word: str, names: Names) -> str:
    # A glob is refused for what it could expand to.
    what = "is" if is_credential(word, names, True) else "could match"
    return f"`{word}` {what} a credential file, {FORBIDDEN} {hint_for(word, names)}"


def match_reason(found: Match, cwd: str, names: Names) -> str:
    assert found.path is not None
    path = shown(found.path, cwd)
    return (
        f"`{found.text}` matches `{path}`, which is a credential file, {FORBIDDEN} Name the files, "
        f"or use a pattern that leaves it out. {hint_for(path, names)}"
    )


def listing_reason(found: Match, cwd: str, names: Names) -> str:
    start = f"`{found.text}` lists file names, and a reader reads each one. "
    if found.path is None:
        return (
            f"{start}The guard cannot look for a credential file in all of them: it stops at "
            f"{LIMIT:,} entries. Name a narrower path, or bound the listing with a pattern such as "
            "`find . -name '*.md'`."
        )
    path = shown(found.path, cwd)
    return (
        f"{start}It gives `{path}`, which is a credential file, {FORBIDDEN} Name the files, or "
        f"bound the listing with a pattern such as `find . -name '*.md'`. {hint_for(path, names)}"
    )


def shown(path: str, cwd: str) -> str:
    """`path` from the folder of the command when it is in that folder."""
    path = os.path.normpath(path)
    return path[len(cwd) + 1 :] if path.startswith(cwd.rstrip("/") + "/") else path


def check(payload: dict[str, Any]) -> None:
    if payload.get("tool_name") != "Bash":
        return
    fields = payload.get("tool_input")
    command = fields.get("command") if isinstance(fields, dict) else None
    if not isinstance(command, str) or command == "":
        return
    cfg = hookio.hook_config(HOOK, __file__)
    names = Names(cfg)
    scope = env_guard.env_scope(
        cfg,
        payload,
        lambda path: is_credential(path, names, True),
        lambda path: any(rx.fullmatch(basename(path)) for _, rx in names.extra),
    )
    check = env_guard.check_line(command, names.env_commands, scope)
    denied = check.first("deny")
    if denied is not None:
        hookio.deny(denied.reason)
        return
    cwd = str(payload.get("cwd")) if isinstance(payload.get("cwd"), str) else os.getcwd()
    # The checks skip the words of each engine step that the env check exempts.
    target = env_guard.blank(command, check.exempt)
    reason = refusal(target, cwd, names)
    asked = check.first("ask")
    # A deny wins. An ask of the env check that no deny covers asks.
    if reason is not None:
        hookio.deny(reason)
    elif asked is not None:
        hookio.ask(asked.reason)


def runs_dotglob_shell(command: str) -> bool:
    """True when the command runs a shell of `DOTGLOB_SHELLS`, or any shell with `-c`."""
    if any(basename(word) in DOTGLOB_SHELLS for word in command_words(command)):
        return True
    tokens = words(command)
    for at, token in enumerate(tokens):
        if basename(token) not in SHELLS:
            continue
        for option in tokens[at + 1 :]:
            if option in SEPARATORS:
                break
            if re.fullmatch(r"-[A-Za-z]*c[A-Za-z]*", option):
                return True
    return False


def takes_names(command: Command, text: str) -> bool:
    """True when the command hands each line it reads to a reader as a file name. A `read` puts
    the line in a variable, and a reader of the loop takes it from there."""
    name = basename("".join(unprefixed(texts_of(command))[:1]))
    if name not in NAME_TAKERS:
        return name in READS
    return any(basename(w) in READERS for w in command_words(text[command.start : command.end]))


def runs_reader_on_each(command: Command) -> bool:
    """True for a `find` or a `fd` with an action that runs a reader or a wrapper."""
    texts = unprefixed(texts_of(command))
    fd = basename("".join(texts[:1])) in ("fd", "fdfind")
    return any(
        (FD_ACTION.fullmatch(option) if fd else option in FIND_ACTIONS)
        and basename(after) in READERS | WRAPPERS
        for option, after in pairwise(texts)
    )


def listing_match(line: Line, names: Names) -> Match | None:
    """The first listing in `line` that hands a credential file to a reader, or None.

    A listing reaches a reader through a substitution whose output keeps the names, a pipe into
    `xargs` or a `read` loop, or a `find` action. `cat $(ls -a | grep env)` reads `.env`.
    """
    text, commands = line.flow.text, line.flow.commands
    for command in commands:
        read = [commands[k] for k in command.sources] if takes_names(command, text) else []
        if runs_reader_on_each(command):
            read.append(command)
        hits = (listed_file(text, source, names) for source in read)
        hit = next((hit for hit in hits if hit is not None), None)
        hit = hit or pathspec_file(command.words, command.place, names)
        if hit is not None:
            return hit
    printed = line.flow.printed if line.printed else ()
    hits = (listed_file(text, commands[k], names) for k in printed)
    return next((hit for hit in hits if hit is not None), None)


def argument_lists(step: list[shell_steps.Word], place: Place) -> list[list[str]]:
    """The words of a step as bash passes them, its globs as written: one list for each value
    that a variable can hold."""
    choices: list[list[list[str]]] = []
    for word in step:
        parts = (expand_braces(word.text) if word.expands else None) or [word.text]
        forms = [place.forms(part, as_words if word.expands else str) for part in parts]
        if len(parts) == 1:
            choices.append([form.split(SPLIT) for form in forms[0]])
        else:
            choices.append([[form for each in forms for form in each]])
    if math.prod(map(len, choices)) > MOST_VALUES:
        return [[word.text for word in step]]
    return [list(itertools.chain(*chosen)) for chosen in itertools.product(*choices)]


def listed_file(text: str, command: Command, names: Names) -> Match | None:
    """The credential file that the listing `command` prints, or None. The match has no file when
    the walk stops at its limit."""
    line = text[command.start : command.end]
    disk = names.disk()
    for texts in argument_lists(command.step.words, command.place):
        name, *args = unprefixed(texts) or [""]
        name = basename(name)
        if name in ("locate", "plocate"):
            return Match(line, None)
        if name not in LISTERS | {"git"}:
            continue
        lister = {"find": find_file, "ls": ls_file, "git": git_file}.get(name, fd_file)
        for folder in command.place.folders:
            path = lister(args, folder, disk, names)
            if path is not None:
                return Match(line, path)
    return Match(line, None) if disk.full else None


def on_disk(operands: list[str], folder: str) -> list[str]:
    """The operands of a listing as bash expands them in `folder`. A computed one gives none."""
    out: list[str] = []
    for operand in operands:
        if wildcard(operand):
            out.extend(sorted(glob.glob(os.path.join(folder, operand))))
        elif not re.search(r"[$`]", operand):
            out.append(operand)
    return out


def can_give(base: str, names: Names, placed: bool) -> bool:
    """True when the name pattern `base` of `find` can match a credential name. With `placed`, a
    name that is a credential only in its folder counts too, such as `credentials`."""
    if placed and (base in PLACED_NAMES or base.endswith((".json", ".yml"))):
        return True
    if not wildcard(base):
        return is_credential(f"x/{base}", names, True)
    return can_match_credential(base, names.glob_targets)


def find_can_give(find: find_expression.Find, names: Names, placed: bool) -> bool:
    """True when the tests of `find` leave room for a credential file, before any walk."""

    def answer(test: str, value: str) -> bool | None:
        if test in ("-name", "-iname"):
            base = value.lower() if test == "-iname" else value
            return None if can_give(base, names, placed) else False
        if test in ("-path", "-ipath", "-wholename", "-iwholename"):
            # A `*` of a path test crosses folders, so only the end of the test is a file name.
            end = basename(value.lower() if test.startswith("-i") else value)
            _, star, tail = end.rpartition("*")
            return None if can_give(star + tail, names, placed) else False
        if test == "-type":
            return None if set(value.split(",")) & {"f", "l"} else False
        return None

    return find.select(answer)[0]


def find_file(args: list[str], folder: str, disk: Disk, names: Names) -> str | None:
    find = find_expression.parse(args)
    roots = on_disk(list(find.roots), folder)
    # A test such as `-name '*.ts'` leaves no credential name, so no walk is needed.
    if not roots or not find_can_give(find, names, placed=True):
        return None
    found = disk.find(replace(find, roots=tuple(roots)), folder)
    # `-name '*.json'` fits a credential in a few folders only, so the limit refuses nothing.
    disk.full = disk.full and find_can_give(find, names, placed=False)
    return found


def ls_file(args: list[str], folder: str, disk: Disk, names: Names) -> str | None:
    options = [arg for arg in args if arg.startswith("-") and arg != "--"]
    letters = {c for option in options if not option.startswith("--") for c in option[1:]}
    dots = bool(letters & {"a", "A", "f"} or {"--all", "--almost-all"} & set(options))
    deep = "R" in letters or "--recursive" in options
    operands = [arg for arg in args if not arg.startswith("-")] or ["."]
    for operand in on_disk(operands, folder):
        path = os.path.join(folder, operand)
        if not os.path.isdir(path):
            if os.path.lexists(path) and disk.secret(path, True):
                return path
        elif not ("d" in letters or "--directory" in options):
            found = disk.listed(path, dots, deep)
            if found is not None:
                return found
    return None


def fd_file(args: list[str], folder: str, disk: Disk, names: Names) -> str | None:
    """`fd` lists every file below its folders. The guard reads its extensions and no pattern."""
    at = next((k for k, arg in enumerate(args) if FD_ACTION.fullmatch(arg)), len(args))
    args = args[:at]
    endings = [value for option, value in pairwise(args) if option in ("-e", "--extension")]
    if endings and not any(is_credential(f"x/x.{end}", names, True) for end in endings):
        return None
    dots = any(re.fullmatch(r"-[A-Za-z]*[Hu][A-Za-z]*|--hidden|--unrestricted", a) for a in args)
    roots = [a for a in args if os.path.isdir(os.path.join(folder, a))] or ["."]
    found = (disk.listed(os.path.join(folder, root), dots, True) for root in roots)
    return next((path for path in found if path is not None), None)


def git_folder(args: list[str], folder: str) -> str:
    """The folder that the `-C` options of a git step give, from `folder`."""
    at = 0
    while at + 1 < len(args) and args[at].startswith("-"):
        if args[at] == "-C":
            folder = os.path.join(folder, args[at + 1])
        at += 2 if args[at] in GIT_VALUE_OPTIONS else 1
    return folder


def git_file(args: list[str], folder: str, disk: Disk, names: Names) -> str | None:
    """The credential file that `git ls-files` lists. Another git command lists none."""
    if "ls-files" not in args:
        return None
    at = args.index("ls-files")
    words = args[at + 1 :]
    options = [w for w in words if LS_FILES_OPTION.fullmatch(w)]
    specs = [w for w in words if not w.startswith("-")]
    return disk.git_files(git_folder(args[:at], folder), options, specs)


def pathspec_file(stage: list[Word], place: Place, names: Names) -> Match | None:
    """The credential file that a quoted pathspec such as `'*'` picks for a git command that
    prints file contents."""
    while stage and ASSIGNMENT.match(stage[0].text):
        stage = stage[1:]
    if not stage or basename(stage[0].text) != "git":
        return None
    args = stage[1:]
    verb = git_subcommand(args)
    if verb is None or args[verb].text not in GIT_CONTENT_VERBS:
        return None
    excludes, picks = git_pathspecs(args)
    specs = [
        p.text
        for p in picks
        if any(
            can_match_credential(basename(form), names.glob_targets)
            for form in pathspec_forms(p.text)
        )
    ]
    if not specs:
        return None
    texts = [a.text for a in args]
    options = ["-co"] if "--no-index" in texts else []
    if "--untracked" in texts:
        options = ["-co", "--exclude-standard"]
    for folder in place.folders:
        path = names.disk().git_files(
            git_folder(texts, folder), options, [*specs, *(e.text for e in excludes)]
        )
        if path is not None:
            return Match(specs[0], path)
    return None


def command_forms(command: str) -> list[str]:
    """The text this guard scans, as written and with its `$'...'` escapes decoded.

    A heredoc body is exempt only in the two shapes of `scanned_text`; otherwise every byte is
    scanned. Either form counts.
    """
    scanned = IFS.sub(" ", scanned_text(command))
    return list(dict.fromkeys([scanned, decode_ansi_c(scanned)]))


def refusal(command: str, cwd: str, names: Names) -> str | None:
    """Why `command` is refused, or None when no reader of it reads a credential file."""
    forms = command_forms(command)
    if all(reader_in(text) is None for text in forms):
        return None
    # `git -C`, `--git-dir`, `--work-tree`, `env --chdir` and a script's `chdir` read in another
    # directory too.
    keys_by_name = any(
        any(basename(w) in MOVERS for w in command_words(text))
        or "-C" in words(text)
        or re.search(r"chdir|--git-dir|--work-tree", text)
        for text in forms
    )
    bare = [without_messages(text) for text in forms]
    dotglob = any(
        DOTGLOB.search(text)
        or DOTGLOB.search(remove_quotes(text))
        or "." in command_words(text)
        or runs_dotglob_shell(text)
        for text in bare
    )
    start = Place.start(cwd)
    lines: list[list[Line]] = []
    for text, without in zip(forms, bare, strict=True):
        found = list(command_lines(text, start))
        name = first_name(text, found, cwd, keys_by_name, names)
        if name is not None:
            return name_reason(name, names)
        globbed, picks = without_patterns(without, names)
        family = family_glob(globbed, picks, names, dotglob)
        if family is not None:
            return name_reason(family, names)
        lines.append(found if without == text else list(command_lines(without, start)))
    return disk_reason(lines, cwd, names, dotglob)


def first_name(
    text: str, lines: list[Line], cwd: str, keys_by_name: bool, names: Names
) -> str | None:
    """The first credential name of `text`: in a command line, then in its program text."""
    scanned = blanked(text, command_blanks(text, names).named)
    programs = program_spans(lines)
    name = named_secret(blanked(scanned, programs), [cwd], keys_by_name, names)
    if name is not None:
        return name
    folders = [f for line in lines for c in line.flow.commands for f in c.place.folders]
    folders = list(dict.fromkeys([cwd, *folders]))
    # A program that changes its own folder can read a key by its bare name.
    texts = (scanned[start:end] for start, end in programs)
    found = (named_secret(t, folders, "chdir" in t, names, program=True) for t in texts)
    return next((name for name in found if name is not None), None)


def disk_reason(forms: list[list[Line]], cwd: str, names: Names, dotglob: bool) -> str | None:
    """Why a glob or a listing of the command lines is refused, after a look at the disk."""
    disk = names.disk()
    for lines in forms:
        for k, line in enumerate(lines):
            found = glob_match(line, k == 0, names, disk, dotglob)
            if found is not None:
                return match_reason(found, cwd, names)
        for line in lines:
            found = listing_match(line, names)
            if found is not None:
                return listing_reason(found, cwd, names)
    return None


def main() -> None:
    payload = hookio.read_payload(HOOK)
    if payload is None:
        return
    try:
        check(payload)
    except Exception as error:  # noqa: BLE001 - an unreadable command is refused, never let through
        hookio.deny(
            f"bash-read-guard cannot read this command ({error}), so it refuses it. Split it into "
            "simpler commands."
        )


if __name__ == "__main__":
    main()
