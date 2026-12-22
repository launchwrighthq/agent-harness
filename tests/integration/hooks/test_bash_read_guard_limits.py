"""The entry limit and the time of the disk check of bash-read-guard, in a full folder."""

import importlib.util
import sys
import time
from pathlib import Path
from types import ModuleType

import pytest

from agent_harness import config, file_listing

HOOK = Path(__file__).resolve().parents[3] / "hooks" / "bash-read-guard.py"
BOUND_SECONDS = 0.150


@pytest.fixture(scope="module")
def guard() -> ModuleType:
    spec = importlib.util.spec_from_file_location("bash_read_guard", HOOK)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # A dataclass of the module looks its own module up by name.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def full_folder(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A folder with as many files as the guard reads."""
    folder = tmp_path_factory.mktemp("full")
    for k in range(file_listing.LIMIT):
        (folder / f"note-{k}.md").touch()
    return folder


def refusal(guard: ModuleType, command: str, folder: Path) -> str | None:
    names = guard.Names(config.Config(folder, {}, None))
    reason = guard.refusal(command, str(folder), names)
    assert reason is None or isinstance(reason, str)
    return reason


def test_refuses_a_listing_past_the_limit_and_passes_a_pattern_there(
    guard: ModuleType, full_folder: Path
) -> None:
    listing = "find . -type f | xargs cat"
    at_limit = refusal(guard, listing, full_folder)
    extra = full_folder / "one-more.md"
    extra.touch()
    try:
        past_limit = refusal(guard, listing, full_folder)
        pattern = refusal(guard, "cat *", full_folder)
        bounded = [
            refusal(guard, f"find . {test} | xargs cat", full_folder)
            for test in ("-name '*.md'", "-name '*.json'", "-path '*/notes/*.md'")
        ]
    finally:
        extra.unlink()

    assert at_limit is None
    assert past_limit is not None
    assert "Name a narrower path" in past_limit
    assert pattern is None
    assert bounded == [None, None, None]


@pytest.mark.parametrize(
    "command", ["cat *", "cat **/*", "find . -type f | xargs cat", "cat $(ls -a)", "cat ./$F"]
)
def test_checks_a_full_folder_inside_its_time_bound(
    command: str, guard: ModuleType, full_folder: Path
) -> None:
    # The CPU time of this process leaves out the wait for a busy host, and the best of several
    # runs leaves out a cold cache.
    runs = []
    for _ in range(7):
        start = time.process_time()
        assert refusal(guard, command, full_folder) is None
        runs.append(time.process_time() - start)

    assert min(runs) < BOUND_SECONDS
    print(f"{command}: {min(runs) * 1000:.0f} ms")
