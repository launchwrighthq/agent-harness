from pathlib import Path

import pytest

from agent_harness import shell_steps
from agent_harness.shell_place import LITERAL, SPLIT, Place, as_literal, as_words, merged


@pytest.fixture
def root(tmp_path: Path) -> Path:
    (tmp_path / "app").mkdir()
    return tmp_path


def after(root: Path, text: str) -> Place:
    """The place after the steps of `text`, each one a success."""
    place = Place.start(str(root))
    for step in shell_steps.parse(text):
        found = place.after(step)[0]
        assert found is not None
        place = found
    return place


def test_follows_a_literal_cd_and_a_variable_of_the_line(root: Path) -> None:
    place = after(root, f"W={root}; cd $W/app; F=a.md")

    assert place.folders == (str(root / "app"),)
    assert [place.paths(form) for form in place.forms("${F}")] == [[str(root / "app" / "a.md")]]


def test_has_no_folder_after_a_computed_cd(root: Path) -> None:
    assert after(root, "cd $X").folders == ()
    assert after(root, "cd $(pwd)").folders == ()
    assert after(root, f"cd $X; cd {root}").folders == (str(root),)


def test_fails_a_cd_only_in_a_folder_that_does_not_exist(root: Path) -> None:
    start = Place.start(str(root))
    steps = shell_steps.parse("cd app; cd none; cd $X; exit 1")

    failures = [start.after(step)[1] for step in steps]

    assert failures == [None, start, None, None]


def test_goes_back_to_each_folder_that_a_cd_left(root: Path) -> None:
    assert after(root, "cd app; cd -").folders == (str(root),)
    assert after(root, "pushd app; popd").folders == (str(root),)
    assert after(root, "cd -").folders == (str(root),)


def test_forgets_a_variable_with_a_value_that_the_text_does_not_show(root: Path) -> None:
    assert after(root, "F=a; read F").forms("$F") == ["$F"]
    assert after(root, "F=a; F=$(date)").forms("$F") == ["${_}"]
    assert after(root, "F=a; for F in *.md; do x; done").forms("$F") == ["$F"]


def test_keeps_each_value_that_a_variable_can_hold(root: Path) -> None:
    assert after(root, "for F in x y{1,2}; do z; done").forms("$F.md") == ["x.md", "y1.md", "y2.md"]
    assert after(root, "F=a; F+=b").forms("$F") == ["ab"]
    assert after(root, "read F <<< 'a b'").forms("$F") == ["a b"]
    assert after(root, ": ${F:=x}").forms("$F") == ["${F}", "x"]


def test_gives_the_default_text_of_an_expansion(root: Path) -> None:
    place = after(root, "F=a")

    assert place.forms("${F:-x}") == ["a"]
    assert place.forms("${G:-x}") == ["${G}", "x"]
    assert place.forms("${G:-${H:-x}}") == ["${G}", "${H}", "x"]
    assert place.forms("${G:+x}y") == ["xy", "y"]


def test_marks_what_quotes_keep_and_what_bash_splits(root: Path) -> None:
    place = after(root, "F='a *'")

    assert place.forms("$F", as_literal) == [f"a {LITERAL}"]
    assert place.forms("$F", as_words) == [f"a{SPLIT}*"]


def test_merges_the_folders_and_the_values_of_two_places(root: Path) -> None:
    both = merged(after(root, "F=a"), None, after(root, "cd app"))

    assert both is not None
    assert both.folders == (str(root), str(root / "app"))
    assert both.forms("$F") == ["a", "${F}"]
    assert merged(None, None) is None
