from agent_harness.spec.blocks.highlight import Sub, Words, lexer, merge, rule, tokenize, words


def test_text_that_no_rule_matches_becomes_one_text_token() -> None:
    states = {"root": [rule(r"\d+", "n")]}

    assert tokenize("ab12cd", states) == [("text", "ab"), ("n", "12"), ("text", "cd")]


def test_merge_drops_empty_texts_and_joins_neighbours_of_one_kind() -> None:
    assert merge([("k", "a"), ("k", "b"), ("s", ""), ("text", "c")]) == [
        ("k", "ab"),
        ("text", "c"),
    ]


def test_a_group_rule_gives_each_group_its_kind_and_the_gaps_text() -> None:
    states = {"root": [rule(r"(def) +(\w+)", ("k", "f"))]}

    assert tokenize("def run", states) == [("k", "def"), ("text", " "), ("f", "run")]


def test_a_group_that_matched_nothing_is_skipped() -> None:
    states = {"root": [rule(r"(-)?(\d+)", ("o", "n"))]}

    assert tokenize("7", states) == [("n", "7")]


def test_push_and_pop_change_the_rules() -> None:
    states = {
        "root": [rule('"', "s", push="string"), rule(r"\w+", "k")],
        "string": [rule('"', "s", pop=True), rule(r"[^\"]+", "s")],
    }

    assert tokenize('if "if" if', states) == [
        ("k", "if"),
        ("text", " "),
        ("s", '"if"'),
        ("text", " "),
        ("k", "if"),
    ]


def test_the_bottom_state_never_pops() -> None:
    states = {"root": [rule(r"\}", "o", pop=True), rule(r"\w", "k")]}

    assert tokenize("}}a", states) == [("o", "}}"), ("k", "a")]


def test_words_picks_the_kind_by_word_and_can_fold_case() -> None:
    table = Words(words("k", "select from"), "f", fold=True)
    states = {"root": [rule(r"\w+", table)]}

    assert tokenize("SELECT x", states) == [("k", "SELECT"), ("text", " "), ("f", "x")]


def test_a_sub_lexer_colours_its_group() -> None:
    inner = lexer({"root": [rule(r"\d", "n")]})
    states = {"root": [rule(r"(<)([^>]*)(>)", ("o", Sub(inner), "o"))]}

    assert tokenize("<a1>", states) == [
        ("o", "<"),
        ("text", "a"),
        ("n", "1"),
        ("o", ">"),
    ]


def test_a_sub_lexer_that_changes_the_text_falls_back_to_text() -> None:
    def broken(source: str) -> list[tuple[str, str]]:
        return [("k", source + "!")]

    states = {"root": [rule(r"\w+", Sub(broken))]}

    assert tokenize("abc", states) == [("text", "abc")]


def test_a_rule_that_matches_nothing_and_loops_ends_in_text() -> None:
    states = {
        "root": [rule(r"(?=a)", "k", push="other")],
        "other": [rule(r"(?=a)", "k", pop=True)],
    }

    assert tokenize("aa", states) == [("text", "aa")]


def test_a_multi_line_match_stays_one_token() -> None:
    states = {"root": [rule(r"/\*[\s\S]*?\*/", "c")]}

    assert tokenize("/* a\nb */x", states) == [("c", "/* a\nb */"), ("text", "x")]
