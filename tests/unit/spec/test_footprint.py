import pytest

from agent_harness.spec.footprint import Cited, from_evidence, of_row, parse


@pytest.mark.parametrize(
    ("item", "cited"),
    [
        ("modules/ci/README.md", Cited("modules/ci/README.md")),
        ("src/a.py:7", Cited("src/a.py", (7, 7))),
        ("src/a.py:88-120", Cited("src/a.py", (88, 120))),
        ("  src/a.py:3-3  ", Cited("src/a.py", (3, 3))),
    ],
)
def test_parses_a_path_with_an_optional_line_or_range(item: str, cited: Cited) -> None:
    assert parse(item) == cited


@pytest.mark.parametrize("item", ["/etc/passwd", "../a.py", "src/../a.py", "a b.py", "", "a.py:x"])
def test_refuses_an_item_that_is_no_relative_file_path(item: str) -> None:
    with pytest.raises(ValueError, match="is no relative file path with an optional :line range"):
        parse(item)


@pytest.mark.parametrize("item", ["a.py:0", "a.py:9-3", "a.py:0-4"])
def test_refuses_an_empty_line_range(item: str) -> None:
    with pytest.raises(ValueError, match=f"the path '{item}' has an empty line range"):
        parse(item)


def test_takes_each_evidence_path_once_in_order_as_a_whole_file() -> None:
    text = "src/b.py:12 calls src/a.py, then src/b.py:40 again; README.md has no folder"

    assert from_evidence(text) == [Cited("src/b.py"), Cited("src/a.py")]


def test_reads_the_footprint_of_a_row_from_its_paths_before_its_evidence() -> None:
    row = {"evidence": "src/a.py:4", "paths": ["src/b.py:1-2"]}

    assert of_row(row) == [Cited("src/b.py", (1, 2))]


@pytest.mark.parametrize("paths", [None, []])
def test_falls_back_to_the_evidence_paths_of_a_row_without_paths(paths: list[str] | None) -> None:
    row = {"evidence": "src/a.py:4 holds it", "paths": paths}

    assert of_row(row) == [Cited("src/a.py")]
