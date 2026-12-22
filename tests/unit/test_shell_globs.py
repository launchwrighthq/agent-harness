import pytest

from agent_harness import shell_globs

TARGETS = [".env", ".env.local", ".env.production", "vault.json"]


@pytest.mark.parametrize(
    "base",
    [
        *(".env*", ".e*", ".en?", ".e?v", "?env", ".env.p*", "*.env", "*.pem", "b*.pem", "*.k?y"),
        *("box.[kp]e[my]", "*.secret", "id_*", "i?_r*", "*rsa", "*_r?a", "*rsa.old", "*id_rsa?"),
        *("vault*", "vaul?.json", "?ault.json", ".en[[=v=]]"),
    ],
)
def test_names_a_family_when_its_letters_spell_a_credential_name(base: str) -> None:
    assert shell_globs.names_family(base, TARGETS)


@pytest.mark.parametrize(
    "base",
    [
        *("*", "**", "b*", "*.*", ".*", "*.???", "*.p*", "vitest.config.*", "*.json", "*.local"),
        *(
            "v*",
            "i*",
            "*a",
            "mark*",
            "*.jsonl",
            "id_*.pub",
            "x[0].key",
            "models?key",
            ".env",
            "*env*",
        ),
    ],
)
def test_names_no_family_with_a_general_glob_or_a_plain_name(base: str) -> None:
    assert not shell_globs.names_family(base, TARGETS)


@pytest.mark.parametrize(
    ("word", "expected"),
    [
        ("box.{j..l}ey", ["box.jey", "box.key", "box.ley"]),
        ("x{+1..+3}", ["x1", "x2", "x3"]),
        ("x{3..1}", ["x1", "x2", "x3"]),
        ("x{1..900}", ["x*"]),
        ("x{a..z..2}", ["x*"]),
        ("${x:-{a,b}}", ["${x:-{a,b}}"]),
    ],
)
def test_expands_a_brace_group_as_bash_does(word: str, expected: list[str]) -> None:
    assert shell_globs.expand_braces(word) == expected
