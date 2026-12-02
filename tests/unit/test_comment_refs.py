from pathlib import Path

import pytest

from agent_harness import HarnessError, config
from agent_harness.comment_refs import HISTORY_KEY, compile_patterns, in_scope, ref_findings

DEFAULTS = config.Config(Path("."), {}, None)
PATTERNS = compile_patterns(DEFAULTS.get("harness.lint.commentPatterns"))
EXCLUDE = list(DEFAULTS.get("harness.lint.commentExclude"))
HISTORY = compile_patterns(DEFAULTS.get(HISTORY_KEY), HISTORY_KEY)


def found(name: str, text: str, allow: tuple[str, ...] = ()) -> list[str]:
    findings = ref_findings(name, text, PATTERNS, allow)
    return [f"{f.line} {f.message.split(':')[0]}" for f in findings]


def test_finds_each_default_reference_in_ts_comments() -> None:
    ts = "\n".join(
        [
            "// Row N31: the retry limit.",
            "/* P2-D4 and (A9) */ const x = 1;",
            "const id = 'R40'; // spec 4.2 says so",
            "// added 2026-11-21, ported from the old service",
            "// plain comment about retries",
        ]
    )

    assert found("a.mts", ts) == [
        '1 spec-id "N31"',
        '2 spec-id "P2-D4"',
        '2 spec-id "A9"',
        '3 spec-section "spec 4.2"',
        '4 date "2026-11-21"',
        '4 ported-from "ported from"',
    ]


def test_reads_python_docstrings_and_passes_the_gap_marker() -> None:
    py = "\n".join(
        [
            '"""Implements R7 of the cache spec."""',
            "# lw-gap N3: remove when the store returns ids",
            "x = 'D8'  # D8",
            "y = 1  # lw-lint-ok R9 quoted on purpose",
        ]
    )

    assert found("a.py", py) == ['1 spec-id "R7"', '3 spec-id "D8"']


def test_skips_allowed_words_and_values_that_are_not_ids() -> None:
    ts = "// The R2 bucket, an L2 cache, color D6D6D6, P256 curve, and sha a1b2.\n"

    assert found("a.ts", ts, allow=("R2", "L2", "p256")) == []


def test_reads_code_only_and_honors_the_exclude_list() -> None:
    assert in_scope("src/a.mts", EXCLUDE)
    assert not in_scope("docs/a.mts", EXCLUDE)
    assert not in_scope("apps/web/node_modules/x/a.js", EXCLUDE)
    assert not in_scope("pyproject.toml", EXCLUDE)
    assert ref_findings("notes.md", "Row N31.", PATTERNS) == []


def test_turns_a_pattern_off_with_an_empty_value_and_refuses_a_bad_regex() -> None:
    assert list(compile_patterns({"date": "", "x": "a"})) == ["x"]
    with pytest.raises(HarnessError, match=r'commentPatterns\."bad"'):
        compile_patterns({"bad": "("})


def told(name: str, text: str, allow: tuple[str, ...] = ()) -> list[str]:
    findings = ref_findings(name, text, PATTERNS, allow, HISTORY)
    return [f"{f.line} {f.rule} {f.message.split(':')[0]}" for f in findings]


def test_finds_each_default_history_phrase_in_a_comment() -> None:
    ts = "\n".join(
        [
            "// This used to be a dict.",
            "// Formerly `run_all`.",
            "// Renamed from fetch_all",
            "// Before this change the lock was global.",
            "// Added in 0.4.1",
            "// Fixed on 2026-11-20",
            "// The cache used to be per process, and it used to leak.",
            "// It used to return null. In the old implementation the retry ran twice.",
        ]
    )

    assert told("a.mts", ts) == [
        '1 history used-to "This used to"',
        '2 history formerly "Formerly"',
        '3 history formerly "Renamed from"',
        '4 history before-change "Before this change"',
        '5 history landed "Added in 0.4.1"',
        '6 history landed "Fixed on 2026-11-20"',
        '7 history used-to "used to be"',
        '8 history used-to "It used to"',
        '8 history before-change "In the old implementation"',
    ]


def test_gives_a_history_finding_its_own_message() -> None:
    (finding,) = ref_findings("a.py", "# Formerly a list.\n", {}, (), HISTORY)

    assert finding.format() == (
        'a.py:1:3 history formerly "Formerly": a comment tells history. '
        "Put it in the commit message or the docs"
    )


def test_passes_a_comment_that_states_a_fact_with_the_words_of_a_history_phrase() -> None:
    py = "\n".join(
        [
            "# the key used to sign the token",
            "# the key it used to sign the token, and the names we used to build the index",
            "# when the file is no longer executable",
            "# the value that the caller previously read",
            "# removed in a later call by the sweep",
            "# a file that git finds renamed from a path that the base holds",
            "# the job is moved from the queue to the table, originally by a legacy worker",
            "# added in the first pass, merged in order",
        ]
    )

    assert told("a.py", py) == []


def test_reads_a_history_phrase_in_a_python_docstring() -> None:
    py = '"""The lock.\n\nThere used to be one lock per host.\n"""\nx = 1\n'

    assert told("a.py", py) == ['3 history used-to "There used to"']


def test_skips_an_allowed_history_phrase_the_gap_marker_and_the_line_marker() -> None:
    py = "\n".join(
        [
            "# distutils: removed in 3.12",
            "# lw-gap N3: remove when the store that used to be local returns ids",
            "x = 1  # lw-lint-ok formerly quoted on purpose",
        ]
    )

    assert told("a.py", py, allow=("Removed in 3.12",)) == []
    assert told("a.py", py) == ['1 history landed "removed in 3.12"']


def test_turns_a_history_pattern_off_and_names_its_key_for_a_bad_regex() -> None:
    patterns = {**DEFAULTS.get(HISTORY_KEY), "formerly": ""}
    history = compile_patterns(patterns, HISTORY_KEY)

    assert "formerly" not in history
    assert ref_findings("a.ts", "// Formerly a list.\n", PATTERNS, (), history) == []
    with pytest.raises(HarnessError, match=r'historyPatterns\."bad"'):
        compile_patterns({"bad": "("}, HISTORY_KEY)
