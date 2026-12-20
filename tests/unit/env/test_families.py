from pathlib import Path

from agent_harness.env import command, envfile, families, layout, stores

MASTER = (
    "# Generated top block.\n\n"
    "# Cloudflare\n# The main account.\nCF_ID_MAIN=\nCF_TOKEN_MAIN=\n"
    "# Each further account, numbered from 1.\nCF_ID_<n>=\nCF_TOKEN_<n>=\nCF_API_<n>=\n"
    "CF_ZONE=\n\n"
    "# Mail\nMAIL_KEY=\n"
)


def check(texts: dict[str, str]) -> list[str]:
    return [str(f) for f in layout.check_texts(texts, {name: name for name in texts})]


def test_names_the_member_number_of_a_family() -> None:
    assert families.number_in("CF_ID_<n>", "CF_ID_12") == 12
    assert families.number_in("CF_ID_<n>", "CF_ID_0") is None
    assert families.number_in("CF_ID_<n>", "CF_ID_01") is None
    assert families.number_in("CF_ID_<n>", "CF_ID_MAIN") is None
    assert families.number_in("A_<n>_B", "A_3_B") == 3
    assert families.member_of("CF_API_2", ["CF_ZONE", "CF_API_<n>"]) == ("CF_API_<n>", 2)


def test_reads_a_family_line_of_the_master_as_no_key() -> None:
    env = envfile.parse(MASTER)

    assert env.key_names() == ["CF_ID_MAIN", "CF_TOKEN_MAIN", "CF_ZONE", "MAIL_KEY"]
    assert env.family_names() == ["CF_ID_<n>", "CF_TOKEN_<n>", "CF_API_<n>"]


def test_accepts_members_grouped_by_number_in_the_family_block() -> None:
    texts = {
        ".env.example": MASTER,
        ".env.ci": "# Cloudflare\nCF_ID_MAIN=a\nCF_ID_1=b\nCF_TOKEN_1=c\nCF_API_1=d\n"
        "CF_ID_2=e\nCF_API_2=f\nCF_ID_11=g\nCF_ZONE=h\n\n# Mail\nMAIL_KEY=i\n",
    }

    assert check(texts) == []


def test_finds_members_in_family_order_instead_of_number_order() -> None:
    texts = {
        ".env.example": MASTER,
        ".env.ci": "# Cloudflare\nCF_ID_1=a\nCF_ID_2=b\nCF_TOKEN_1=c\n",
    }

    assert check(texts) == [".env.ci:4 L4 key CF_TOKEN_1 is out of the master's key order"]


def test_finds_a_member_outside_its_family_block_and_a_number_outside_the_family() -> None:
    texts = {
        ".env.example": MASTER,
        ".env.ci": "# Cloudflare\nCF_ID_0=a\n\n# Mail\nCF_ID_1=b\n",
    }

    assert check(texts) == [
        ".env.ci:2 L4 key CF_ID_0 is not in the master",
        ".env.ci:5 L4 key CF_ID_1 belongs under 'Cloudflare' in the master",
    ]


def test_allows_the_family_line_in_a_template_only() -> None:
    texts = {
        ".env.example": MASTER,
        ".env.ci.example": "# Deploy\n# Each deploy host, numbered from 1.\nHOST_<n>=\n",
        ".env.ci": "# Deploy\nHOST_<n>=\nHOST_1=a\nHOST_2=b\n",
        ".env.production.example": "# Cloudflare\nCF_ID_MAIN=\nCF_ID_<n>=\n",
    }

    assert check(texts) == [".env.ci:2 L3 the family line HOST_<n> in a plain file"]


def test_reorders_members_under_their_family_block() -> None:
    env = envfile.parse(
        "# Other\nCF_TOKEN_1=a\nCF_ID_2=b\nCF_ZONE=c\nCF_ID_1=d\nMAIL_KEY=e\nSTRAY=f\n"
    )

    fixed, extra = layout.reorder(env, layout.shape_of_master(MASTER))

    assert extra == ["STRAY"]
    assert fixed.render() == (
        "# Cloudflare\nCF_ID_1=d\nCF_TOKEN_1=a\nCF_ID_2=b\nCF_ZONE=c\n\n"
        "# Mail\nMAIL_KEY=e\n\n# Other\nSTRAY=f\n"
    )


def test_puts_a_new_member_after_the_members_of_lower_numbers() -> None:
    env = envfile.parse("# Cloudflare\nCF_ID_1=a\nCF_TOKEN_1=b\nCF_ID_3=c\nCF_ZONE=d\n")

    layout.put(env, "CF_API_2", ["CF_API_2=x"], layout.shape_of_master(MASTER))

    assert env.render() == (
        "# Cloudflare\nCF_ID_1=a\nCF_TOKEN_1=b\nCF_API_2=x\nCF_ID_3=c\nCF_ZONE=d\n"
    )


def run_env(root: Path, *argv: str) -> tuple[int, list[str]]:
    out: list[str] = []
    code = command.main(
        ["--root", str(root), *argv],
        out=out.append,
        err=out.append,
        runner=lambda argv, stdin: stores.Done(0, "", ""),
    )
    return code, out


def test_counts_members_as_master_keys_in_status_check_and_init(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    (tmp_path / ".env.example").write_text(MASTER, encoding="utf-8")
    (tmp_path / ".env.local").write_text(
        "# Cloudflare\nCF_ID_MAIN=a\nCF_TOKEN_MAIN=b\nCF_ID_1=c\nCF_ZONE=d\n\n# Mail\nMAIL_KEY=e\n",
        encoding="utf-8",
    )

    assert run_env(tmp_path, "status", ".env.local") == (
        0,
        [
            ".env.example: 4 keys (the master)",
            ".env.local: 5 keys, 0 empty, 0 missing against the master, 0 not in the master",
        ],
    )
    _, out = run_env(tmp_path, "check")
    assert not [line for line in out if "CF_ID_1" in line], out
    assert run_env(tmp_path, "init", ".env.test")[0] == 0
    assert "<n>" not in (tmp_path / ".env.test").read_text(encoding="utf-8")
