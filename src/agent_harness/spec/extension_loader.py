"""Builds the `Registry` of one render from the built-in modules and the project folder.

A project name equal to a built-in name replaces the built-in and adds a `note:` line. Two
project modules with one name, a module that fails to import and a lexer that changes the code
text refuse with `ExtensionError` at line 0, which the caller maps to its own line.
"""

from __future__ import annotations

import ast
import importlib
import importlib.util
import sys
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from types import ModuleType
from typing import Any

from agent_harness.spec import blocks
from agent_harness.spec.extensions import Extension, ExtensionError, Lexer, Registry

MEMBERS = ("BLOCKS", "INLINES", "LEXERS")
# The registry field of each part, and its name in a message.
PARTS = (("blocks", "block kind"), ("inlines", "inline mark"), ("lexers", "lexer"))


def build_registry(root: Path, folder: str) -> Registry:
    """The built-in parts, then the parts of `root/folder` when `folder` is not empty."""
    registry = Registry()
    builtin = [_extension(importlib.import_module(name), name) for name in blocks.BUILTIN_MODULES]
    _merge(registry, builtin, project=False)
    if folder:
        _merge(registry, load_folder(root, folder), project=True)
    return registry


def load_folder(root: Path, folder: str) -> list[Extension]:
    """Each module of the folder, in file name order. The folder goes to the end of
    `sys.path`, so a module imports its helpers and never hides a standard module."""
    where = (root / folder).resolve()
    if str(where) not in sys.path:
        sys.path.append(str(where))
    out = []
    for file in sorted(where.glob("*.py")):
        origin = file.relative_to(root.resolve()).as_posix()
        if _defines_members(file, origin):
            out.append(_extension(_import_file(file, origin), origin))
    return out


def _defines_members(file: Path, origin: str) -> bool:
    """True when the file assigns `BLOCKS`, `INLINES` or `LEXERS` at the top level. A helper
    file stays unimported here, so it runs once, when a module imports it."""
    try:
        tree = ast.parse(file.read_text(encoding="utf-8"), str(file))
    except (SyntaxError, UnicodeDecodeError, OSError) as error:
        raise _import_error(origin, error) from error
    for node in tree.body:
        targets: list[ast.expr] = []
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, ast.AnnAssign):
            targets = [node.target]
        if any(isinstance(t, ast.Name) and t.id in MEMBERS for t in targets):
            return True
    return False


def _import_file(file: Path, origin: str) -> ModuleType:
    name = f"_lw_spec_extension_{file.stem}"
    spec = importlib.util.spec_from_file_location(name, file)
    if spec is None or spec.loader is None:
        raise ExtensionError(f"{origin} fails to import: no loader for the file", 0)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except Exception as error:
        sys.modules.pop(name, None)
        raise _import_error(origin, error) from error
    return module


def _import_error(origin: str, error: BaseException) -> ExtensionError:
    return ExtensionError(f"{origin} fails to import: {type(error).__name__}: {error}", 0)


def _extension(module: ModuleType, origin: str) -> Extension:
    css = getattr(module, "CSS", "")
    script = getattr(module, "SCRIPT", "")
    if not isinstance(css, str) or not isinstance(script, str):
        raise ExtensionError(f"{origin}: CSS and SCRIPT must be strings", 0)
    return Extension(
        origin=origin,
        blocks=_table(module, "BLOCKS", origin),
        inlines=_table(module, "INLINES", origin),
        lexers=_table(module, "LEXERS", origin),
        css=css,
        script=script,
    )


def _table(module: ModuleType, member: str, origin: str) -> dict[str, Any]:
    value = getattr(module, member, {})
    if not isinstance(value, Mapping) or not all(
        isinstance(key, str) and callable(part) for key, part in value.items()
    ):
        raise ExtensionError(f"{origin}: {member} must be a dict of names to functions", 0)
    return dict(value)


def _merge(registry: Registry, extensions: Iterable[Extension], project: bool) -> None:
    """Adds the parts of `extensions`. Two of them with one name refuse. A project part
    replaces a built-in part of its name with a note."""
    origins: dict[tuple[str, str], str] = {}
    for ext in extensions:
        for field, noun in PARTS:
            table: dict[str, tuple[Callable[..., Any], Extension]] = getattr(registry, field)
            parts: Mapping[str, Callable[..., Any]] = getattr(ext, field)
            for name, part in parts.items():
                first = origins.setdefault((field, name), ext.origin)
                if first != ext.origin:
                    raise ExtensionError(
                        f"{first} and {ext.origin} both define the {noun} '{name}'", 0
                    )
                if project and name in table:
                    registry.notes.append(
                        f"note: {ext.origin} replaces the built-in {noun} '{name}'"
                    )
                wrapped = checked_lexer(part, ext.origin) if field == "lexers" else part
                table[name] = (wrapped, ext)


def checked_lexer(lexer: Lexer, origin: str) -> Lexer:
    """`lexer` with a check that the texts of its tokens join to the source."""

    def tokens(source: str) -> list[tuple[str, str]]:
        out = lexer(source)
        if "".join(text for _, text in out) != source:
            raise ExtensionError(f"the lexer of {origin} changed the code text", 0)
        return out

    return tokens
