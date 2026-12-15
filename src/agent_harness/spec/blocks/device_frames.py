"""The frame table and the line parser of the `device` block.

A body line is `<key>: <value>`. A frame line (`phone:`, `tablet:`, `desktop:`, `miniapp:`) names
an asset under `assets/`. The other lines (`url:`, `bot:`, `locales:`, `caption:`) set the block.
A native app frame later adds a row to `FRAMES` with its chrome, and no new syntax.
"""

from __future__ import annotations

import posixpath
import re
from collections.abc import Sequence
from dataclasses import dataclass

from agent_harness.spec.blocks import locales
from agent_harness.spec.extensions import ExtensionError


@dataclass(frozen=True)
class Frame:
    """One row of the frame table. `chrome` names the drawing; a reserved row has none."""

    name: str
    width: int
    height: int
    chrome: str
    reserved: bool = False


FRAMES = {
    frame.name: frame
    for frame in (
        Frame("phone", 390, 844, "phone"),
        Frame("tablet", 820, 1180, "tablet"),
        Frame("desktop", 1440, 900, "browser"),
        Frame("miniapp", 390, 788, "miniapp"),
        Frame("ios", 0, 0, "", reserved=True),
        Frame("android", 0, 0, "", reserved=True),
    )
}
FIELDS = ("url", "bot", "locales", "caption")
KINDS = {
    ".html": "html",
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".webp": "image",
    ".gif": "image",
    ".svg": "image",
    ".mp4": "video",
    ".webm": "video",
}
LOCALE = "{locale}"
DEFAULT_BOT = "Bot"

LINE_RE = re.compile(r"^([A-Za-z][\w-]*):\s*(.*?)\s*\Z")
SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
NETWORK_PATH_RE = re.compile(r"^[/\\]{2}")
# The characters a browser drops from a URL before it reads the scheme.
URL_NOISE_RE = re.compile(r"[\x00-\x20\x7f]")
ASSET_RE = re.compile(r"^assets/[^/]")


@dataclass(frozen=True)
class Shot:
    """One frame line: the frame, the asset path as written and its source line."""

    frame: Frame
    path: str
    line: int


@dataclass(frozen=True)
class Device:
    """A parsed `device` block. `codes` is empty when the block has no `locales:` line."""

    shots: tuple[Shot, ...]
    url: str = ""
    bot: str = DEFAULT_BOT
    codes: tuple[str, ...] = ()
    caption: str | None = None


def asset_kind(path: str) -> str | None:
    """`html`, `image` or `video` for the extension of `path`, or None."""
    return KINDS.get(posixpath.splitext(path)[1].lower())


def locale_path(path: str, code: str | None) -> str:
    """The path of one locale: `{locale}` replaced by `code`."""
    return path if code is None else path.replace(LOCALE, code)


def check_asset(value: str, line: int) -> None:
    """Refuse a URL, a path outside `assets/`, an unknown extension and a misplaced fragment."""
    bare = URL_NOISE_RE.sub("", value)
    if SCHEME_RE.search(bare) or NETWORK_PATH_RE.search(bare):
        raise ExtensionError(
            f"a device asset must be an assets/ path, not the URL '{value}'; "
            "a spec page loads no URL",
            line,
        )
    path, fragment, _ = value.partition("#")
    if not ASSET_RE.search(path) or ".." in path.split("/"):
        raise ExtensionError(f"a device asset must be a path under assets/, not '{value}'", line)
    kind = asset_kind(path)
    if kind is None:
        names = ", ".join(KINDS)
        raise ExtensionError(f"the device asset '{path}' is no {names} file", line)
    if fragment and kind != "html":
        raise ExtensionError(f"a #fragment works only after an .html asset, not '{value}'", line)


def _shot(frame: Frame, value: str, line: int) -> Shot:
    if frame.reserved:
        raise ExtensionError(
            f"the {frame.name} frame is reserved for native app frames and has no renderer yet",
            line,
        )
    check_asset(value, line)
    return Shot(frame, value, line)


def _unknown(key: str, line: int) -> ExtensionError:
    frames = [name for name, frame in FRAMES.items() if not frame.reserved]
    names = ", ".join(f"{name}:" for name in (*frames, *FIELDS))
    return ExtensionError(f"the device block has no line '{key}:'; it takes {names}", line)


def parse(lines: Sequence[str], first: int, fence: int) -> Device:
    """Read the body. `first` is the source line of `lines[0]`, `fence` the line of the fence."""
    shots: list[Shot] = []
    fields: dict[str, tuple[str, int]] = {}
    for n, raw in enumerate(lines):
        line, text = first + n, raw.strip()
        if not text:
            continue
        match = LINE_RE.search(text)
        if match is None:
            raise ExtensionError(f"'{text}' is no device line such as 'phone: assets/<file>'", line)
        key, value = match.group(1), match.group(2)
        if key not in FRAMES and key not in FIELDS:
            raise _unknown(key, line)
        if not value:
            raise ExtensionError(f"the line '{key}:' has no value", line)
        if key in FRAMES:
            shots.append(_shot(FRAMES[key], value, line))
        elif key in fields:
            raise ExtensionError(f"the device block sets '{key}:' twice", line)
        else:
            fields[key] = (value, line)
    return _device(shots, fields, fence)


def _device(shots: list[Shot], fields: dict[str, tuple[str, int]], fence: int) -> Device:
    if not shots:
        raise ExtensionError(
            "the device block holds no frame line such as 'phone: assets/<file>'", fence
        )
    codes: tuple[str, ...] = ()
    if "locales" in fields:
        codes = locales.parse_locales(*fields["locales"])
    for shot in shots:
        if LOCALE in shot.path and not codes:
            raise ExtensionError(
                f"the path '{shot.path}' holds {LOCALE}, but the block has no locales: line",
                shot.line,
            )
    caption = fields["caption"][0] if "caption" in fields else None
    return Device(
        tuple(shots),
        fields.get("url", ("", 0))[0],
        fields.get("bot", (DEFAULT_BOT, 0))[0],
        codes,
        caption,
    )
