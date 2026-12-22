"""Shell globs and brace groups, and the credential names that a glob can match or names.

A glob matches a credential name when some name of that kind fits it: `*` and `b*` fit `b.pem`.
A glob names a credential family when its own letters spell the name, as `.env*`, `*.pem` and
`id_*` do. `bash-read-guard` refuses the second kind at once and looks for the first on disk.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable

# A bracket expression with its POSIX classes (`[[:alpha:]]`, `[[=a=]]`, `[[.a.]]`) kept whole.
BRACKET = re.compile(r"\[!?\]?(?:\[([:=.]).*?\1\]|[^\]])*\]")


# The tails a private key name carries: none, or a backup suffix. `.pub` is a public key.
KEY_TAILS = ["", ".old", ".bak", ".backup", ".orig", ".save", ".1", "~", "_old", "_backup", "-old"]


Token = str | Callable[[str], bool]


def bracket_at(glob: str, i: int) -> tuple[str, int] | None:
    """The bracket expression at `i` of a glob as a regex source for one character, and its last
    index, or None when `[` opens none.

    A POSIX class matches any character: the guard does not model the class, so it reads the
    widest set. So does a class with `*` or `?`, which a brace range inside the brackets
    (`[{m..o}]`) leaves, and a class with a reversed range such as `[e-a]` of program text
    (`["instance-agnostic"]`), which `re` cannot read. The widest set still stands for one
    character, so the word matches no longer name than before.
    """
    found = BRACKET.match(glob, i)
    if not found:
        return None
    body = found.group(0)[1:-1]
    if re.search(r"\[[:=.]|[*?]", body):
        source = "[^/]"
    else:
        inner = re.sub(r"^!", "^", body).replace("\\", "\\\\").replace("]", "\\]")
        # `[]` matches nothing and `[^]` matches any character. Python's re refuses both, so
        # they get their meaning spelled out.
        source = {"": "(?!)", "^": r"[\s\S]"}.get(inner, f"[{inner}]")
        try:
            re.compile(source)
        except re.error:
            source = "[^/]"
    return source, i + len(found.group(0)) - 1


def glob_tokens(glob: str) -> list[Token]:
    """The tokens of a glob basename: `*`, or a test of one character (a literal, `?` or a
    class)."""
    out: list[Token] = []
    i = 0
    while i < len(glob):
        c = glob[i]
        bracket = bracket_at(glob, i) if c == "[" else None
        if c == "*":
            out.append("*")
        elif c == "?":
            out.append(lambda x: x != "/")
        elif bracket:
            rx = re.compile(bracket[0])
            out.append(lambda x, rx=rx: rx.fullmatch(x) is not None)  # type: ignore[misc]
            i = bracket[1]
        else:
            out.append(lambda x, c=c: x == c)  # type: ignore[misc]
        i += 1
    return out


def brace_group(word: str) -> tuple[int, int, list[str]] | None:
    """The first brace group of `word` that bash expands, with its parts, or None.

    The scan balances the braces and splits on the top-level commas only, so `{.env,{x}}` gives
    `.env` and `{x}`. A range such as `{j..l}` gives its items (`range_parts`). Bash does not
    brace-expand a parameter expansion, so the scan steps over each
    `${...}` whole: `${x:-{a,b}}` stays one word.
    """
    open_at = next_brace(word, 0)
    while open_at >= 0:
        depth = 0
        start = open_at + 1
        parts: list[str] = []
        i = open_at
        while i < len(word):
            if word[i] == "{" and i > 0 and word[i - 1] == "$":
                i = parameter_end(word, i)
            elif word[i] == "{":
                depth += 1
            elif word[i] == "," and depth == 1:
                parts.append(word[start:i])
                start = i + 1
            elif word[i] == "}":
                depth -= 1
                if depth == 0:
                    body = word[open_at + 1 : i]
                    if parts:
                        return open_at, i, [*parts, word[start:i]]
                    if ".." in body:
                        return open_at, i, range_parts(body)
                    break
            i += 1
        open_at = next_brace(word, open_at + 1)
    return None


def range_parts(body: str) -> list[str]:
    """The items of the brace range `body`, such as `j..l` or `1..3`. A range with a step or with
    more than 64 items is `*`."""
    letters = re.fullmatch(r"([A-Za-z])\.\.([A-Za-z])", body)
    numbers = re.fullmatch(r"([+-]?\d{1,9})\.\.([+-]?\d{1,9})", body)
    if letters:
        low, high = sorted(map(ord, letters.groups()))
    elif numbers:
        low, high = sorted(map(int, numbers.groups()))
    else:
        return ["*"]
    if high - low >= 64:
        return ["*"]
    return [chr(k) if letters else str(k) for k in range(low, high + 1)]


def parameter_end(word: str, open_at: int) -> int:
    """The index of the `}` that closes the `${` whose brace is at `open_at`, or the last index."""
    depth = 0
    for i in range(open_at, len(word)):
        if word[i] == "{":
            depth += 1
        elif word[i] == "}":
            depth -= 1
            if depth == 0:
                return i
    return len(word) - 1


def next_brace(word: str, start: int) -> int:
    """The index of the first `{` at or after `start` that can open a brace group, or -1."""
    at = word.find("{", start)
    while at > 0 and word[at - 1] == "$":
        at = word.find("{", parameter_end(word, at) + 1)
    return at


def expand_braces(word: str) -> list[str] | None:
    """Every word that bash makes of `word` by brace expansion. None past 256 words, which the
    caller refuses."""
    out = [word]
    for _ in range(64):
        changed = False
        nxt: list[str] = []
        for w in out:
            group = brace_group(w)
            if not group:
                nxt.append(w)
                continue
            changed = True
            open_at, close, parts = group
            nxt.extend(w[:open_at] + part + w[close + 1 :] for part in parts)
        out = nxt
        if len(out) > 256:
            return None
        if not changed:
            return out
    return None


def can_end_with(tokens: list[Token], suffix: str, longer: bool) -> bool:
    """True when some name that the tokens match ends with `suffix`.

    With `longer`, the name must also hold at least one character before the suffix. The search
    walks the tokens and the suffix from the right, and a `*` takes zero or more characters of
    the suffix.
    """
    seen: set[tuple[int, int]] = set()

    def walk(i: int, k: int) -> bool:
        if (i, k) in seen:
            return False
        seen.add((i, k))
        if k == 0:
            return not longer or i > 0
        if i == 0:
            return False
        token = tokens[i - 1]
        if token == "*":
            return walk(i - 1, k) or walk(i, k - 1)
        assert callable(token)
        return token(suffix[k - 1]) and walk(i - 1, k - 1)

    return walk(len(tokens), len(suffix))


def glob_matches_key(base: str) -> bool:
    """True when a glob basename can expand to a key name of `KEY_BASENAME`."""
    tokens = glob_tokens(base)
    if any(can_end_with(tokens, ext, True) for ext in (".pem", ".key", ".p12", ".pfx")):
        return True
    # A leading `*` can put `id_rsa` in front of any tail, so `*.ts` would match `id_rsa.ts`. Such
    # a glob counts when it matches a private key name: the bare name or a backup of it.
    if tokens and tokens[0] == "*":
        glob = glob_to_regex(base)
        return any(
            glob.fullmatch(name + tail) for name in ("id_rsa", "id_ed25519") for tail in KEY_TAILS
        )
    # A name that starts with a prefix is a reversed name that ends with the reversed prefix.
    reversed_tokens = list(reversed(tokens))
    return any(
        can_end_with(reversed_tokens, start[::-1], False) for start in ("id_rsa", "id_ed25519")
    )


def glob_to_regex(glob: str) -> re.Pattern[str]:
    """A shell glob as a whole-name regex: `*`, `?` and a `[...]` class; everything else literal.

    Match it with `fullmatch`.
    """
    out = ""
    i = 0
    while i < len(glob):
        c = glob[i]
        bracket = bracket_at(glob, i) if c == "[" else None
        if c == "*":
            out += "[^/]*"
        elif c == "?":
            out += "[^/]"
        elif bracket:
            out += bracket[0]
            i = bracket[1]
        else:
            out += re.escape(c)
        i += 1
    return re.compile(out)


# The endings of a key, a certificate and a secret file name.
FAMILY_ENDINGS = (".pem", ".key", ".p12", ".pfx", ".secret", ".secret.env")
KEY_NAMES = ("id_rsa", "id_ed25519")


def wildcard(text: str) -> bool:
    """True when `text` holds a `*`, a `?` or a bracket expression. An index such as `[0]` of
    program text is none."""
    return re.search(r"[*?]", text) is not None or (
        BRACKET.search(re.sub(r"\[\d+\]", "", text)) is not None
    )


def can_match_credential(base: str, targets: Iterable[str]) -> bool:
    """True when the glob basename `base` can match a name of `targets` or a key name."""
    glob = glob_to_regex(base)
    return any(glob.fullmatch(name) for name in targets) or glob_matches_key(base)


def names_family(base: str, targets: Iterable[str]) -> bool:
    """True when the letters of the glob basename `base` spell a credential name of `targets`, a
    credential ending or the start of a private key name."""
    if not wildcard(base) or base.endswith((".example", ".pub")):
        return False
    units = glob_units(base)
    # The `?` of `models?key` opens the query of a URL, so the `.` of an ending stands as itself.
    ends = [end for end in FAMILY_ENDINGS if len(units) > len(end) and units[-len(end)] != "?"]
    if any(spells(units[-len(end) :], end) for end in ends):
        return True
    led = units[0] == "*"
    rest = units
    while rest and rest[0] == "*":
        rest = rest[1:]
    glob = glob_to_regex("".join(rest))
    if any(spells_start(rest, name) and glob.fullmatch(name) for name in targets):
        return True
    if not glob_matches_key(base):
        return False
    if not led:
        return spells(rest[:3], "id_")
    ends = [name[at:] for name in KEY_NAMES for at in range(len(name) - 2)]
    return any(spells(rest[: len(end)], end) for end in ends)


def glob_units(base: str) -> list[str]:
    """`base` as its characters, each bracket expression one unit."""
    out: list[str] = []
    i = 0
    while i < len(base):
        found = bracket_at(base, i) if base[i] == "[" else None
        end = i + 1 if found is None else found[1] + 1
        out.append(base[i:end])
        i = end
    return out


def spells(units: list[str], text: str) -> bool:
    """True when `units` match `text` one for one, with no `*` and with at least half of the
    characters spelled out."""
    if len(units) != len(text) or "*" in units:
        return False
    if not all(glob_to_regex(u).fullmatch(c) for u, c in zip(units, text, strict=True)):
        return False
    return 2 * sum(map(spelled, units)) >= len(text)


def spells_start(units: list[str], name: str) -> bool:
    """True when the units before the first `*` spell the start of `name`: two characters of a
    name that starts with `.`, three of another."""
    head = units[: units.index("*")] if "*" in units else units
    need = 2 if name.startswith(".") else 3
    return sum(map(spelled, head)) >= need and spells(head, name[: len(head)])


def spelled(unit: str) -> bool:
    """True for a literal character and for a short set such as `[kp]`."""
    if len(unit) == 1:
        return unit not in "*?"
    return re.fullmatch(r"\[[^!^\[:-][^\[:-]{0,3}\]", unit) is not None
