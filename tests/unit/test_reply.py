"""reply finds a row ID with no words, and reads the reply that ends a turn."""

import json
from pathlib import Path

import pytest

from agent_harness import reply


@pytest.mark.parametrize(
    "text",
    [
        "Needs R4 first.",
        "Blocked by R5 to R7.",
        "The audit closes `D8` today on the base branch.",
        "- A3 is open.",
        "| Push the library | Needs R4 first |",
    ],
)
def test_reports_an_id_that_has_no_words_before_it(text: str) -> None:
    assert reply.findings(text)


@pytest.mark.parametrize(
    "text",
    [
        "Needs the app on the new version (R4) first.",
        "The three live readings (L1 to L3) wait on a token.",
        "| R4 | The app runs the new version. | done |",
        "Release v0.5.2 is on origin, and Python 3.11 runs it.",
        "Run `ah spec codex task --ids R1,R2` for the two rows.",
        "```\nR4 R5 R6\n```",
        "The file `docs/R4/notes.md` holds the detail.",
    ],
)
def test_passes_an_id_in_parentheses_after_words_and_text_that_is_no_reply_prose(
    text: str,
) -> None:
    assert reply.findings(text) == []


@pytest.mark.parametrize(
    "text",
    [
        "A row ID such as R4 names one row.",
        "For example, R4 names one row.",
        "A token, e.g. R4, names one row.",
        "A token (E.g., R4) names one row.",
        "A token like R4 names one row.",
        "A token such as `R4` names one row.",
    ],
)
def test_passes_an_id_right_after_an_example_marker(text: str) -> None:
    assert reply.findings(text) == []


@pytest.mark.parametrize("text", ["R4 is open.", "Needs `R4` first.", "Unlike R4, the gate runs."])
def test_reports_an_id_with_no_example_marker_before_it(text: str) -> None:
    assert reply.findings(text) == [f'"R4" has no words before it in: {text.replace("`", "")}']


def test_flags_each_token_once_in_sorted_order() -> None:
    assert reply.flagged("Needs R5 first. Needs R4 and R5 first.") == ["R4", "R5"]


def test_flags_the_line_of_a_cell_that_points_at_another_row() -> None:
    assert reply.flagged("| Publish the library | See above |") == [
        "the table cell points at another row: See above"
    ]


def test_names_the_id_and_the_sentence_that_holds_it() -> None:
    found = reply.findings("The gate is green. Needs R4 first.")

    assert found == ['"R4" has no words before it in: Needs R4 first.']


def test_reports_an_id_in_parentheses_that_has_no_words_before_them() -> None:
    assert reply.findings("(R4) is open.") == ['"R4" has no words before it in: (R4) is open.']


def test_reports_an_id_cell_of_a_row_that_has_no_words() -> None:
    found = reply.findings("| R4 | done |")

    assert found == ['"R4" has no words in its table row: | R4 | done |']


@pytest.mark.parametrize("cell", ["Same: needs 0.4.0 on GitHub", "same", "See above", "Same as R3"])
def test_reports_a_table_cell_that_points_at_another_row(cell: str) -> None:
    found = reply.findings(f"| Publish the library | {cell} |")

    assert f"the table cell points at another row: {cell}" in found


def test_passes_a_table_cell_that_starts_with_the_word_same_in_a_sentence() -> None:
    assert reply.findings("| Deliver the parcel | Same day delivery works |") == []


def test_joins_the_lines_of_one_paragraph_before_it_reads_a_sentence() -> None:
    assert reply.findings("The app on the new\nversion (R4) is open.") == []


def test_lists_eight_findings_and_counts_the_rest() -> None:
    found = reply.findings("\n\n".join(f"Needs R{n} first." for n in range(1, 11)))

    assert len(found) == 9
    assert found[-1] == "and 2 more"


def test_reads_the_reply_from_the_payload() -> None:
    assert reply.last_reply({"last_assistant_message": "Needs R4 first."}) == "Needs R4 first."


def test_reads_the_last_reply_with_text_from_the_transcript(tmp_path: Path) -> None:
    def record(kind: str, content: object) -> str:
        return json.dumps({"type": kind, "message": {"content": content}})

    lines = [
        record("assistant", [{"type": "text", "text": "an earlier reply"}]),
        record("user", "a prompt"),
        record("assistant", [{"type": "text", "text": "the last reply"}]),
        record("assistant", [{"type": "tool_use", "name": "Bash"}]),
    ]
    transcript = tmp_path / "session.jsonl"
    transcript.write_text("\n".join(lines) + "\n", encoding="utf-8")

    assert reply.last_reply({"transcript_path": str(transcript)}) == "the last reply"


def test_reads_no_reply_from_a_transcript_that_is_missing(tmp_path: Path) -> None:
    assert reply.last_reply({"transcript_path": str(tmp_path / "none.jsonl")}) == ""
