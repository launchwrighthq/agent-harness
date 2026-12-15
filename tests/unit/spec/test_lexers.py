import random

import pytest

from agent_harness.spec.blocks.code import LEXERS
from agent_harness.spec.blocks.lexers import shell
from agent_harness.spec.extensions import TOKEN_KINDS

FAMILIES = ["ts", "python", "bash", "console", "json", "toml", "yaml", "hcl", "sql", "css"]
FAMILIES += ["html", "diff", "env"]
CHARS = "abcxyz019 \t\n\n'\"`\\$#{}()[]<>/*-+=:;,.!@%&|?~^_é→"
PIECES = [
    '"""', "'''", "${", "$(", "<<EOF\n", "\nEOF\n", "/*", "*/", "<!--", "-->", "<script>",
    "</script>", "<style>", "key: |\n", "  line\n", "- ", "# ", "$ ", "//", "--", "@@ ",
    "[x]", "=", "\\\n", "/a+/g", "def ", "const ", "SELECT ", "{", "}", "0x1F", "1.5e3",
]


def random_source(rng: random.Random) -> str:
    parts = []
    for _ in range(rng.randrange(0, 60)):
        parts.append(rng.choice(PIECES) if rng.random() < 0.3 else rng.choice(CHARS))
    return "".join(parts)


def tokens(word: str, source: str) -> list[tuple[str, str]]:
    return LEXERS[word](source)


def has(word: str, source: str, kind: str, text: str) -> bool:
    return (kind, text) in tokens(word, source)


def test_every_info_word_of_the_table_has_a_lexer() -> None:
    expected = (
        "ts typescript tsx js javascript jsx mjs mts python py bash sh shell zsh console json "
        "jsonc toml yaml yml hcl terraform tf sql css html xml svg diff env dotenv ini"
    )
    assert sorted(LEXERS) == sorted(expected.split())


@pytest.mark.parametrize("word", FAMILIES)
def test_random_input_keeps_its_text_and_known_kinds(word: str) -> None:
    rng = random.Random(f"lexer-{word}")
    for _ in range(400):
        source = random_source(rng)
        out = tokens(word, source)

        assert "".join(text for _, text in out) == source
        assert {kind for kind, _ in out} <= set(TOKEN_KINDS)
        assert all(text for _, text in out)


@pytest.mark.parametrize("word", FAMILIES)
def test_a_long_block_tokenizes(word: str) -> None:
    rng = random.Random(f"long-{word}")
    source = "".join(random_source(rng) for _ in range(300))

    assert "".join(text for _, text in tokens(word, source)) == source


TYPICAL = [
    ("ts", "const x = 'hi'; // note\nlet n = 42;", [("k", "const"), ("s", "'hi'"),
     ("c", "// note"), ("n", "42")]),
    ("ts", "const r = /ab+c/i;\nrun(x)", [("r", "/ab+c/i"), ("f", "run")]),
    ("ts", "a = `x ${b} y`", [("s", "`x "), ("o", "${"), ("s", " y`")]),
    ("ts", "/* one\ntwo */", [("c", "/* one\ntwo */")]),
    ("ts", "{ subject: /a:b/i }", [("p", "subject"), ("r", "/a:b/i")]),
    ("ts", "type A = { name: string }", [("k", "type"), ("t", "A"), ("p", "name"),
     ("t", "string")]),
    ("python", 'def f(x):\n    return "s"  # c\nn = 3.5', [("k", "def"), ("f", "f"),
     ("k", "return"), ("s", '"s"'), ("c", "# c"), ("n", "3.5")]),
    ("python", 'x = """a\nb"""\n@cache\nclass Box:', [("s", '"""a\nb"""'), ("f", "@cache"),
     ("t", "Box")]),
    ("bash", "if [ -n \"$X\" ]; then\n  echo 'hi' 42 # c\nfi", [("k", "if"), ("k", "then"),
     ("s", "'hi'"), ("n", "42"), ("c", "# c"), ("v", "$X"), ("f", "echo"), ("p", "-n")]),
    ("bash", "cat <<EOF\nline $X\nEOF\nls", [("k", "EOF"), ("s", "\nline $X\n"), ("f", "ls")]),
    ("bash", "FOO=1 make build", [("v", "FOO"), ("f", "make")]),
    ("json", '{"a": 1, "b": "x", "c": true} // c', [("p", '"a"'), ("n", "1"), ("s", '"x"'),
     ("k", "true"), ("c", "// c")]),
    ("toml", '[tool]\nname = "x"  # c\nn = 10\nflag = true', [("t", "tool"), ("p", "name"),
     ("s", '"x"'), ("c", "# c"), ("n", "10"), ("k", "true")]),
    ("yaml", 'name: x  # c\ncount: 3\non: true\ns: "q"', [("p", "name"), ("c", "# c"),
     ("n", "3"), ("k", "true"), ("s", '"q"')]),
    ("yaml", "text: |\n  a\n  b\nnext: 1", [("s", "\n  a\n  b"), ("p", "next")]),
    ("hcl", 'resource "aws" "web" {\n  count = 2 # c\n  name = "w-${var.env}"\n  on = true\n}',
     [("k", "resource"), ("p", "count"), ("n", "2"), ("c", "# c"), ("s", '"w-'),
      ("o", "${"), ("v", "var"), ("k", "true")]),
    ("sql", "SELECT id, 'x' FROM t WHERE n = 3 -- c", [("k", "SELECT"), ("s", "'x'"),
     ("k", "FROM"), ("n", "3"), ("c", "-- c")]),
    ("sql", "select count(*)::int from t", [("k", "select"), ("f", "count"), ("t", "int")]),
    ("css", '@media print { .a { color: #fff; margin: 4px; content: "x" } } /* c */',
     [("k", "@media"), ("t", ".a"), ("p", "color"), ("n", "#fff"), ("n", "4px"),
      ("s", '"x"'), ("c", "/* c */")]),
    ("html", '<!-- c --><div class="x" data-n=3>&amp; t</div>', [("c", "<!-- c -->"),
     ("k", "div"), ("p", "class"), ("s", '"x"'), ("s", "3"), ("n", "&amp;")]),
    ("html", "<script>const a = 1</script>", [("k", "script"), ("k", "const"), ("n", "1")]),
    ("diff", "diff --git a b\n--- a\n+++ b\n@@ -1 +1 @@ f\n-old\n+new\n same",
     [("k", "diff --git a b"), ("t", "@@ -1 +1 @@"), ("r", "-old"), ("s", "+new")]),
    ("env", '# c\nexport KEY="v"\nPORT=8080\nDEBUG=true\n[section]', [("c", "# c"),
     ("k", "export"), ("p", "KEY"), ("s", '"v"'), ("n", "8080"), ("k", "true"),
     ("t", "[section]")]),
]


@pytest.mark.parametrize(("word", "source", "expected"), TYPICAL)
def test_a_typical_block_gets_its_token_kinds(
    word: str, source: str, expected: list[tuple[str, str]]
) -> None:
    out = tokens(word, source)

    assert [pair for pair in expected if pair not in out] == []


def test_console_marks_prompts_commands_and_output() -> None:
    out = shell.console("$ ls -la \\\n  /tmp\nfile.txt\n# whoami")

    assert out[:3] == [("prompt", "$ "), ("f", "ls"), ("text", " ")]
    assert ("p", "-la") in out
    assert ("out", "file.txt") in out
    assert ("prompt", "# ") in out
    assert ("f", "whoami") in out
    assert "".join(text for _, text in out) == "$ ls -la \\\n  /tmp\nfile.txt\n# whoami"


def test_console_reads_the_continued_line_as_a_command() -> None:
    out = shell.console("$ run \\\n  --flag")

    assert ("p", "--flag") in out
    assert all(kind != "out" for kind, _ in out)
