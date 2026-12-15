"""The interface of a spec extension: block kinds, inline marks and code lexers.

A built-in module under `agent_harness.spec.blocks` and a project module in the folder that
`specs.extensions` names have the same members: `BLOCKS`, `INLINES`, `LEXERS`, `CSS` and `SCRIPT`.
docs/spec.md ("Extensions") gives the rules. The renderer builds one `Registry` per render.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

# The token kinds a lexer gives. The page colours each one as `<span class="tk-<kind>">`, and the
# kind `text` gets no span.
TOKEN_KINDS = ("k", "s", "n", "c", "f", "t", "p", "r", "o", "v", "prompt", "out", "text")

# Why an `assets/` path has no file, or None. The check of `render.render_file`.
AssetCheck = Callable[[str], str | None]
# The `src` that shows an `assets/` file in place of its path, or None (a board with links).
AssetSource = Callable[[str], str | None]


class ExtensionError(Exception):
    """A refusal of a block kind, an inline mark or a lexer. `line` is 1-based in the source."""

    def __init__(self, message: str, line: int) -> None:
        super().__init__(message)
        self.message = message
        self.line = line


@dataclass(frozen=True)
class Info:
    """The parts of a fence info string: `ts [TypeScript] title="a.ts"`."""

    word: str
    label: str | None = None
    title: str | None = None
    extra: tuple[str, ...] = ()


@dataclass(frozen=True)
class Assets:
    """How a block reaches `assets/`: the `../` walk of the page, the file check and the board
    source. `placeholder` is True when a missing file renders as a box and a warning."""

    prefix: str
    check: AssetCheck | None = None
    source: AssetSource | None = None
    placeholder: bool = False


@dataclass(frozen=True)
class Block:
    """One fenced block of a block kind. `line` is the line of the opening fence, and body line
    `n` of `lines` sits at source line `line + 1 + n`."""

    lines: tuple[str, ...]
    line: int
    info: Info
    assets: Assets
    inline: Callable[[str], str]
    warn: Callable[[str, int], None]


@dataclass(frozen=True)
class Mark:
    """One inline mark `:name[content]{key="value"}`. `content` is already rendered HTML."""

    name: str
    content: str
    attrs: Mapping[str, str]
    line: int


BlockRender = Callable[[Block], str]
InlineRender = Callable[[Mark], str]
Lexer = Callable[[str], list[tuple[str, str]]]


@dataclass(frozen=True)
class Extension:
    """The members of one module. `origin` is a dotted module name or a project file path."""

    origin: str
    blocks: Mapping[str, BlockRender] = field(default_factory=dict)
    inlines: Mapping[str, InlineRender] = field(default_factory=dict)
    lexers: Mapping[str, Lexer] = field(default_factory=dict)
    css: str = ""
    script: str = ""


@dataclass
class Registry:
    """The parts that one render may use, and the modules whose CSS and script the page needs.

    `use` records a module when the page uses one of its parts, so the page holds each CSS and
    script string once, in the order of first use."""

    blocks: dict[str, tuple[BlockRender, Extension]] = field(default_factory=dict)
    inlines: dict[str, tuple[InlineRender, Extension]] = field(default_factory=dict)
    lexers: dict[str, tuple[Lexer, Extension]] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    used: list[Extension] = field(default_factory=list)

    def use(self, extension: Extension) -> None:
        if all(extension is not seen for seen in self.used):
            self.used.append(extension)

    def css(self) -> str:
        return "\n".join(ext.css for ext in self.used if ext.css)

    def script(self) -> str:
        return "\n".join(ext.script for ext in self.used if ext.script)
