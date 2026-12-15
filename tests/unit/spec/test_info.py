import pytest

from agent_harness.spec.blocks.info import parse_info
from agent_harness.spec.extensions import Info


def parse(info: str, line: int = 5) -> tuple[Info, list[tuple[str, int]]]:
    warnings: list[tuple[str, int]] = []
    return parse_info(info, line, lambda message, at: warnings.append((message, at))), warnings


@pytest.mark.parametrize("info", ["", "   "])
def test_an_empty_info_string_is_text(info: str) -> None:
    assert parse(info) == (Info(word="text"), [])


def test_the_word_is_lower_case() -> None:
    assert parse("TypeScript") == (Info(word="typescript"), [])


def test_a_label_follows_the_word() -> None:
    assert parse("ts [Type Script]") == (Info(word="ts", label="Type Script"), [])


def test_a_title_follows_the_word() -> None:
    info, warnings = parse('ts title="modules/queue/ts/src/index.mts"')

    assert info == Info(word="ts", title="modules/queue/ts/src/index.mts")
    assert warnings == []


def test_a_label_and_a_title_come_in_any_order() -> None:
    assert parse('python title="a.py" [Python]')[0] == Info(
        word="python", label="Python", title="a.py"
    )


def test_a_label_with_no_word_gives_the_word_text() -> None:
    assert parse("[Notes]")[0] == Info(word="text", label="Notes")


def test_another_part_warns_with_the_line_and_stays_in_extra() -> None:
    info, warnings = parse("ts foo=1", line=12)

    assert info == Info(word="ts", extra=("foo=1",))
    assert warnings == [
        (
            "the info string part 'foo=1' is no [Label] and no title=\"...\"; "
            "it stays in the label",
            12,
        )
    ]


def test_a_second_label_and_an_empty_label_are_other_parts() -> None:
    info, warnings = parse("ts [A] [B] []")

    assert info == Info(word="ts", label="A", extra=("[B]", "[]"))
    assert len(warnings) == 2


def test_each_unknown_part_warns_once() -> None:
    info, warnings = parse("ts {1,3} showLineNumbers")

    assert info.extra == ("{1,3}", "showLineNumbers")
    assert [message.split("'")[1] for message, _ in warnings] == ["{1,3}", "showLineNumbers"]
