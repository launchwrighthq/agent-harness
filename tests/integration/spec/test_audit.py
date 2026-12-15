"""`ah spec audit record` takes only an auditor file of this session, stem and commit."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

PACKAGE = Path(__file__).resolve().parents[3]
LAUNCHER = PACKAGE / "bin" / "ah"
STEM = "2026-01-01-a"
SPEC = f"docs/specs/{STEM}.md"
SESSION = "s1"
ROWS: list[dict[str, Any]] = [
    {"id": "R1", "requirement": "One", "state": "done", "evidence": "a.py", "paths": ["a.py"]}
]


def git(root: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout.strip()


@pytest.fixture
def root(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "docs" / "specs").mkdir(parents=True)
    git(repo, "init", "--quiet", "--initial-branch=trunk")
    (repo / ".agents").mkdir()
    (repo / ".agents" / "harness.toml").write_text(
        '[harness]\nbaseBranch = "trunk"\n\n[specs]\nauditDir = "state"\n', encoding="utf-8"
    )
    (repo / SPEC).write_text(
        "# A\n\nDate: 2026-01-01\nStatus: in-progress\n\n## 5. Done means\n\n"
        "| ID | Requirement | How to check it | Level |\n|---|---|---|---|\n"
        "| R1 | One | Look | built |\n",
        encoding="utf-8",
    )
    (repo / "a.py").write_text("one = 1\n", encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "--quiet", "-m", "spec")
    return repo


@pytest.fixture
def projects(tmp_path: Path) -> Path:
    return tmp_path / "projects"


def meta_file(projects: Path, description: str, session: str = SESSION, name: str = "a") -> Path:
    path = projects / "slug" / session / "subagents" / f"agent-{name}.meta.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"description": description}), encoding="utf-8")
    return path


def record(
    root: Path,
    projects: Path,
    *extra: str,
    codex_home: Path | None = None,
    given: list[dict[str, Any]] = ROWS,
) -> subprocess.CompletedProcess[str]:
    rows = root.parent / "rows.json"
    rows.write_text(json.dumps(given), encoding="utf-8")
    drop = ("AGENT_STATE_DIR", "CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID", "CODEX_HOME")
    env = {k: v for k, v in os.environ.items() if k not in drop}
    if codex_home is not None:
        env["CODEX_HOME"] = str(codex_home)
    argv = ["spec", "audit", "record", SPEC, "--rows", str(rows), "--projects-root", str(projects)]
    return subprocess.run(
        [sys.executable, str(LAUNCHER), *argv, *extra],
        cwd=root,
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


def saved(root: Path) -> dict[str, object] | None:
    path = root / "state" / "spec-audit" / f"{STEM}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def test_records_rows_backed_by_an_auditor_of_this_session_and_stem(
    root: Path, projects: Path
) -> None:
    meta = meta_file(projects, f"spec-audit {STEM}")

    done = record(root, projects, "--session", SESSION, "--auditor", str(meta), "--read", "trunk")

    assert done.returncode == 0, done.stderr
    assert done.stderr == ""
    assert (saved(root) or {})["auditor"] == str(meta.resolve())


def test_finds_the_auditor_of_this_stem_and_skips_one_of_another_stem(
    root: Path, projects: Path
) -> None:
    meta_file(projects, "spec-audit 2026-01-01-ab", name="other")
    meta = meta_file(projects, f"spec-audit {STEM}", name="mine")

    done = record(root, projects, "--session", SESSION)

    assert done.returncode == 0, done.stderr
    assert (saved(root) or {})["auditor"] == str(meta)


def test_records_no_auditor_when_only_one_of_another_stem_exists(
    root: Path, projects: Path
) -> None:
    meta_file(projects, "spec-audit 2026-01-01-ab")

    done = record(root, projects, "--session", SESSION)

    assert done.returncode == 0, done.stderr
    assert (saved(root) or {})["auditor"] is None
    assert "no `spec-audit` subagent file backs this audit" in done.stderr


def test_refuses_an_auditor_outside_the_session_subagents_folder(
    root: Path, projects: Path, tmp_path: Path
) -> None:
    loose = tmp_path / "agent-x.meta.json"
    loose.write_text(json.dumps({"description": f"spec-audit {STEM}"}), encoding="utf-8")
    peer = meta_file(projects, f"spec-audit {STEM}", session="s2")
    linked = projects / "slug" / SESSION / "subagents" / "agent-link.meta.json"
    linked.parent.mkdir(parents=True)
    linked.symlink_to(loose)

    results = [
        record(root, projects, "--session", SESSION, "--auditor", str(path))
        for path in (loose, peer, linked)
    ]

    assert [r.returncode for r in results] == [2, 2, 2]
    for result, path in zip(results, (loose, peer, loose), strict=True):
        assert result.stderr == (
            f"ah spec audit: the auditor {path.resolve()} is not the agent-<id>.meta.json of a "
            f"subagent of session {SESSION} under {projects.resolve()}/<project folder>/"
            f"{SESSION}/subagents/; nothing recorded\n"
        )
    assert saved(root) is None


def test_refuses_an_auditor_whose_description_names_another_stem(
    root: Path, projects: Path
) -> None:
    meta = meta_file(projects, "spec-audit 2026-01-01-ab")

    done = record(root, projects, "--session", SESSION, "--auditor", str(meta))

    assert done.returncode == 2
    assert f"which does not start with `spec-audit` and name the stem {STEM}" in done.stderr
    assert saved(root) is None


def test_refuses_an_auditor_that_last_changed_before_the_audited_commit(
    root: Path, projects: Path
) -> None:
    meta = meta_file(projects, f"spec-audit {STEM}")
    committed = int(git(root, "show", "-s", "--format=%ct", "trunk"))
    os.utime(meta, (committed - 60, committed - 60))

    done = record(root, projects, "--session", SESSION, "--auditor", str(meta))

    assert done.returncode == 2
    assert "not after the audited commit" in done.stderr
    assert saved(root) is None


@pytest.mark.parametrize("session", ["s1/../s2", "s*", "s?", "[s]1", "s\\1"])
def test_refuses_a_session_id_that_holds_a_glob_or_a_path_character(
    root: Path, projects: Path, session: str
) -> None:
    done = record(root, projects, "--session", session)

    assert done.returncode == 1
    assert done.stderr == f"ah spec audit: --session takes one session id, not {session!r}\n"
    assert saved(root) is None


def test_refuses_a_codex_rollout_outside_the_codex_sessions_folder(
    root: Path, projects: Path, tmp_path: Path
) -> None:
    rollout = tmp_path / "rollout-x.jsonl"
    rollout.write_text("", encoding="utf-8")
    codex_home = tmp_path / "codex"

    done = record(
        root, projects, "--session", SESSION, "--auditor", str(rollout), codex_home=codex_home
    )

    assert done.returncode == 2
    assert done.stderr == (
        f"ah spec audit: the Codex rollout {rollout.resolve()} is not under "
        f"{(codex_home / 'sessions').resolve()}; nothing recorded\n"
    )
    assert saved(root) is None


def test_refuses_a_row_with_empty_evidence(root: Path, projects: Path) -> None:
    meta = meta_file(projects, f"spec-audit {STEM}")
    given = [{**ROWS[0], "evidence": "  "}]

    done = record(root, projects, "--session", SESSION, "--auditor", str(meta), given=given)

    assert done.returncode == 2
    assert done.stderr == (
        "ah spec audit: row R1 names no evidence: give the file and line, the commit, "
        "or the search that found nothing\n"
    )
    assert saved(root) is None


def test_refuses_an_empty_row_set(root: Path, projects: Path) -> None:
    meta = meta_file(projects, f"spec-audit {STEM}")

    done = record(root, projects, "--session", SESSION, "--auditor", str(meta), given=[])

    assert done.returncode == 2
    assert done.stderr == "ah spec audit: the rows file holds no row\n"
    assert saved(root) is None


def test_refuses_rows_that_skip_a_done_means_id(root: Path, projects: Path) -> None:
    meta = meta_file(projects, f"spec-audit {STEM}")
    given = [{**ROWS[0], "id": "R9"}]

    done = record(root, projects, "--session", SESSION, "--auditor", str(meta), given=given)

    assert done.returncode == 2
    assert done.stderr == "ah spec audit: the Done means rows have no audit row: R1\n"
    assert saved(root) is None


NO_PATHS = "ah spec audit: row R1 is done and lists no paths: name each file its evidence read, "
NO_PATHS += "with :<line> or :<first>-<last> where the evidence cites lines\n"


@pytest.mark.parametrize(
    "given",
    [[{k: v for k, v in ROWS[0].items() if k != "paths"}], [{**ROWS[0], "paths": []}]],
)
def test_refuses_a_done_row_without_paths(
    root: Path, projects: Path, given: list[dict[str, Any]]
) -> None:
    done = record(root, projects, "--read", "trunk", given=given)

    assert done.returncode == 2
    assert done.stderr == NO_PATHS
    assert saved(root) is None


def test_refuses_a_done_row_path_that_the_footprint_parser_refuses(
    root: Path, projects: Path
) -> None:
    given = [{**ROWS[0], "paths": ["a.py", "../b.py"]}]

    done = record(root, projects, "--read", "trunk", given=given)

    assert done.returncode == 2
    assert done.stderr == (
        "ah spec audit: row R1: the path '../b.py' is no relative file path with an optional "
        ":line range\n"
    )
    assert saved(root) is None


@pytest.mark.parametrize("path", ["b.py", "docs/specs"])
def test_refuses_a_path_that_is_no_file_at_the_read_commit(
    root: Path, projects: Path, path: str
) -> None:
    read = git(root, "rev-parse", "trunk")
    (root / "b.py").write_text("two = 2\n", encoding="utf-8")
    git(root, "add", "b.py")
    git(root, "commit", "--quiet", "-m", "b")
    given = [{**ROWS[0], "paths": ["a.py:1", path]}]

    done = record(root, projects, "--read", read, given=given)

    assert done.returncode == 2
    assert done.stderr == f"ah spec audit: row R1: the path {path} is no file at {read[:9]}\n"
    assert saved(root) is None


def test_keeps_the_paths_of_a_row_that_is_not_done_unchecked(root: Path, projects: Path) -> None:
    given = [{**ROWS[0], "state": "missing", "paths": ["/nowhere"]}]

    done = record(root, projects, "--read", "trunk", given=given)

    assert done.returncode == 0, done.stderr
    assert (saved(root) or {})["rows"][0]["paths"] == ["/nowhere"]


def test_stores_the_read_commit_as_the_head_and_on_each_row(root: Path, projects: Path) -> None:
    read = git(root, "rev-parse", "trunk")
    git(root, "commit", "--quiet", "--allow-empty", "-m", "a peer lands during the review")

    done = record(root, projects, "--read", read[:7])

    assert done.returncode == 0, done.stderr
    audit = saved(root) or {}
    assert audit["head"] == read
    assert [row["read"] for row in audit["rows"]] == [read]
    assert "no --read commit" not in done.stderr


def test_warns_that_a_record_without_a_read_commit_claims_the_base_head(
    root: Path, projects: Path
) -> None:
    head = git(root, "rev-parse", "trunk")

    done = record(root, projects)

    assert done.returncode == 0, done.stderr
    assert done.stderr.splitlines()[0] == (
        f"ah spec audit: warning: no --read commit; the audit claims the base head {head[:9]}"
    )
    audit = saved(root) or {}
    assert audit["head"] == head
    assert [row["read"] for row in audit["rows"]] == [head]


def test_refuses_a_read_commit_that_does_not_resolve(root: Path, projects: Path) -> None:
    unknown = "0" * 40

    done = record(root, projects, "--read", unknown)

    assert done.returncode == 1
    assert done.stderr == f"ah spec audit: the --read commit {unknown!r} does not resolve\n"
    assert saved(root) is None


def with_three_rows(root: Path) -> str:
    (root / SPEC).write_text(
        "# A\n\nDate: 2026-01-01\nStatus: in-progress\n\n## 5. Done means\n\n"
        "| ID | Requirement | How to check it | Level |\n|---|---|---|---|\n"
        "| R1 | One | Look | built |\n| R2 | Two | Look | built |\n| R3 | Three | Look | built |\n",
        encoding="utf-8",
    )
    git(root, "commit", "--quiet", "-am", "three rows")
    return git(root, "rev-parse", "trunk")


def write_saved(root: Path, head: str, *rows: dict[str, Any]) -> dict[str, Any]:
    """An audit as an older harness saved it: a row has no `read` unless the test gives one."""
    audit = {
        "spec": SPEC,
        "stem": STEM,
        "base": "trunk",
        "head": head,
        "level": "pushed",
        "note": "a field that record does not know",
        "audited_at": "2026-01-01T00:00:00+00:00",
        "rows": list(rows),
    }
    path = root / "state" / "spec-audit" / f"{STEM}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(audit), encoding="utf-8")
    return audit


def make_row(rid: str, state: str = "done", **extra: Any) -> dict[str, Any]:
    return {"id": rid, "requirement": rid, "state": state, "evidence": "a.py", **extra}


def test_update_replaces_the_named_rows_and_keeps_the_others_with_their_read_commit(
    root: Path, projects: Path
) -> None:
    first = git(root, "rev-parse", "trunk")
    audited = with_three_rows(root)
    old = write_saved(
        root,
        audited,
        make_row("R1"),
        make_row("R2", "missing"),
        make_row("R3", paths=["a.py"], read=first),
    )
    (root / "a.py").write_text("one = 2\n", encoding="utf-8")
    git(root, "commit", "--quiet", "-am", "R2 built")
    read = git(root, "rev-parse", "trunk")
    given = [make_row("R2", paths=["a.py:1"])]

    done = record(root, projects, "--update", "R2", "--read", read, given=given)

    assert done.returncode == 0, done.stderr
    audit = saved(root) or {}
    assert audit["rows"] == [
        {**old["rows"][0], "read": audited},
        {**given[0], "read": read},
        old["rows"][2],
    ]
    assert audit["head"] == read
    assert (audit["level"], audit["note"]) == ("pushed", old["note"])
    assert audit["audited_at"] != old["audited_at"]


def test_update_needs_a_saved_audit_of_the_spec(root: Path, projects: Path) -> None:
    done = record(root, projects, "--update", "R1", "--read", "trunk")

    assert done.returncode == 2
    assert done.stderr == f"ah spec audit: --update needs a saved audit of {STEM}\n"
    assert saved(root) is None


def test_update_refuses_an_id_that_is_no_requirement_row(root: Path, projects: Path) -> None:
    old = write_saved(root, git(root, "rev-parse", "trunk"), make_row("R1", paths=["a.py"]))
    given = [make_row("R9", paths=["a.py"])]

    done = record(root, projects, "--update", "R9", "--read", "trunk", given=given)

    assert done.returncode == 2
    assert done.stderr == "ah spec audit: --update names no row of the spec or its audit: R9\n"
    assert saved(root) == old


def test_update_replaces_an_amendment_row_that_only_the_saved_audit_holds(
    root: Path, projects: Path
) -> None:
    head = git(root, "rev-parse", "trunk")
    old = write_saved(root, head, make_row("R1", paths=["a.py"], read=head), make_row("A1"))
    given = [make_row("A1", paths=["a.py:1"])]

    done = record(root, projects, "--update", "A1", "--read", head, given=given)

    assert done.returncode == 0, done.stderr
    assert (saved(root) or {})["rows"] == [old["rows"][0], {**given[0], "read": head}]


def test_update_still_needs_a_row_for_each_done_means_id(root: Path, projects: Path) -> None:
    old = write_saved(root, with_three_rows(root), make_row("R1"), make_row("R2", "missing"))
    given = [make_row("R2", paths=["a.py"])]

    done = record(root, projects, "--update", "R2", "--read", "trunk", given=given)

    assert done.returncode == 2
    assert done.stderr == "ah spec audit: the Done means rows have no audit row: R3\n"
    assert saved(root) == old


def with_qa_report(root: Path) -> None:
    (root / ".agents" / "harness.toml").write_text(
        '[harness]\nbaseBranch = "trunk"\n\n[specs]\nauditDir = "state"\n'
        'dirs = ["docs/specs", "docs/qa"]\n\n[specs.kinds."docs/qa"]\nkind = "qa"\n',
        encoding="utf-8",
    )
    (root / "docs" / "qa").mkdir()
    (root / "docs" / "qa" / "r.md").write_text(
        "# R\n\nDate: 2026-01-01\nStatus: untested\n", encoding="utf-8"
    )


def digest(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if k != "AGENT_STATE_DIR"}
    return subprocess.run(
        [sys.executable, str(LAUNCHER), "spec", "audit", "digest", *args],
        cwd=root,
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


def test_refuses_to_digest_a_named_qa_report(root: Path) -> None:
    with_qa_report(root)

    done = digest(root, "docs/qa/r.md")

    assert done.returncode == 1
    assert done.stderr.endswith("docs/qa/r.md is a QA report, which has no rows to audit\n")


def test_leaves_a_qa_report_out_of_the_open_sweep(root: Path) -> None:
    with_qa_report(root)

    done = digest(root, "--open", "--json")

    assert done.returncode == 0, done.stderr
    assert [spec["stem"] for spec in json.loads(done.stdout)["specs"]] == [STEM]


def test_leaves_a_qa_report_that_the_session_named_out_of_the_digest(
    root: Path, projects: Path
) -> None:
    with_qa_report(root)
    text = f"I wrote docs/qa/r.md and {SPEC}."
    line = {
        "type": "assistant",
        "sessionId": SESSION,
        "timestamp": "2026-01-02T10:00:00.000Z",
        "message": {"role": "assistant", "content": [{"type": "text", "text": text}]},
    }
    transcript = projects / "slug" / f"{SESSION}.jsonl"
    transcript.parent.mkdir(parents=True)
    transcript.write_text(json.dumps(line) + "\n", encoding="utf-8")

    done = digest(root, "--session", SESSION, "--json", "--projects-root", str(projects))

    assert done.returncode == 0, done.stderr
    assert [spec["stem"] for spec in json.loads(done.stdout)["specs"]] == [STEM]


def test_digests_only_the_named_rows_under_the_base_line(root: Path) -> None:
    head = with_three_rows(root)

    done = digest(root, SPEC, "--rows", "R3,R1")

    assert done.returncode == 0, done.stderr
    lines = done.stdout.splitlines()
    assert lines[0] == f"Base: trunk at {head}"
    assert [line for line in lines if line.startswith("| R")] == [
        "| R1 | One | Look | built |",
        "| R3 | Three | Look | built |",
    ]


def test_digests_an_amendment_row_of_the_saved_audit_with_its_requirement(root: Path) -> None:
    head = git(root, "rev-parse", "trunk")
    amendment = {**make_row("A1", paths=["a.py"], read=head), "requirement": "Log the retry"}
    write_saved(root, head, make_row("R1", paths=["a.py"], read=head), amendment)

    done = digest(root, SPEC, "--rows", "A1,R1")

    assert done.returncode == 0, done.stderr
    assert [line for line in done.stdout.splitlines() if line.startswith("| ")][1:] == [
        "| R1 | One | Look | built |",
        "| A1 | Log the retry | a row of the saved audit |  |",
    ]


def test_digest_names_under_each_row_the_lines_a_move_changed(root: Path) -> None:
    (root / "b.py").write_text("two = 2\n", encoding="utf-8")
    git(root, "add", "b.py")
    git(root, "commit", "--quiet", "-m", "b")
    read = git(root, "rev-parse", "trunk")
    rows = (
        make_row("R1", paths=["a.py:1"], read=read),
        make_row("A1", paths=["b.py:1"], read=read),
    )
    write_saved(root, read, *rows)
    land(root, "a.py", "one = 2\n")

    done = digest(root, SPEC, "--rows", "R1,A1")

    assert done.returncode == 0, done.stderr
    lines = done.stdout.splitlines()
    start = lines.index("What a base move changed since the saved audit read each row:")
    assert lines[start + 1 : start + 3] == ["- R1: a.py line 1 changed", "- A1: nothing"]


def test_refuses_to_digest_a_row_id_that_no_spec_holds(root: Path) -> None:
    done = digest(root, SPEC, "--rows", "R1,R9")

    assert done.returncode == 1
    assert done.stderr == "ah spec audit: --rows names no row of the spec or its saved audit: R9\n"


def table(root: Path) -> list[str]:
    env = {k: v for k, v in os.environ.items() if k != "AGENT_STATE_DIR"}
    done = subprocess.run(
        [sys.executable, str(LAUNCHER), "spec", "audit", "table", SPEC],
        cwd=root,
        capture_output=True,
        text=True,
        env=env,
        check=True,
    )
    return done.stdout.splitlines()


def land(root: Path, path: str, text: str) -> str:
    (root / path).write_text(text, encoding="utf-8")
    git(root, "add", path)
    git(root, "commit", "--quiet", "-m", f"a peer changes {path}")
    return git(root, "rev-parse", "trunk")


def test_table_carries_an_audit_across_a_move_outside_every_footprint(root: Path) -> None:
    read = git(root, "rev-parse", "trunk")
    write_saved(root, read, make_row("R1", paths=["a.py:1"], read=read))
    head = land(root, "b.py", "two = 2\n")

    lines = table(root)

    assert lines[1] == "Done: 1 of 1. Not done: 0. Needs you: 0."
    assert lines[2].endswith(
        f". Read at {read[:9]}, carried to {head[:9]}, 1 commit, no row touched."
    )
    assert "| R1 | R1 | done | a.py |" in lines
    assert lines[-1] == f"Status line: implemented - 1 rows done, audited at trunk {read[:9]}"


def test_table_shows_a_row_whose_cited_lines_a_move_changed_as_touched(root: Path) -> None:
    read = git(root, "rev-parse", "trunk")
    write_saved(
        root,
        read,
        make_row("R1", paths=["a.py:1"], read=read),
        make_row("R2", paths=[".agents/harness.toml"], read=read),
    )
    land(root, "a.py", "one = 2\n")

    lines = table(root)

    assert lines[1] == "Done: 1 of 2. Not done: 0. Needs you: 0. Touched: 1."
    assert lines[2].endswith(". trunk moved since and touched R1: re-audit --rows R1.")
    assert [line for line in lines if line.startswith("| R")] == [
        f"| R1 | R1 | touched | a.py line 1 changed. Read at {read[:9]}: a.py |",
        "| R2 | R2 | done | a.py |",
    ]
    assert lines[-1] == "Status line: in-progress - open: R1"


def test_table_reads_a_move_of_a_file_that_is_no_utf_8(root: Path) -> None:
    (root / "data.csv").write_bytes(b"caf\xe9\nthe\n")
    git(root, "add", "data.csv")
    git(root, "commit", "--quiet", "-m", "latin-1 data")
    read = git(root, "rev-parse", "trunk")
    write_saved(
        root,
        read,
        make_row("R1", paths=["data.csv:1"], read=read),
        make_row("R2", paths=["a.py:1"], read=read),
    )
    (root / "data.csv").write_bytes(b"caf\xe9 au lait\nthe\n")
    git(root, "commit", "--quiet", "-am", "a peer changes data.csv")

    lines = table(root)

    assert lines[2].endswith(". trunk moved since and touched R1: re-audit --rows R1.")
    assert [line for line in lines if line.startswith("| R")] == [
        f"| R1 | R1 | touched | data.csv line 1 changed. Read at {read[:9]}: a.py |",
        "| R2 | R2 | done | a.py |",
    ]


def test_table_asks_for_a_full_audit_when_the_move_changes_the_spec(root: Path) -> None:
    read = git(root, "rev-parse", "trunk")
    write_saved(root, read, make_row("R1", paths=["a.py:1"], read=read))
    land(root, SPEC, (root / SPEC).read_text(encoding="utf-8") + "\nA new line.\n")

    lines = table(root)

    assert lines[2].endswith(". trunk changed the spec since: re-audit.")
    assert "| R1 | R1 | done | a.py |" in lines


def test_table_asks_for_a_full_audit_when_the_move_passes_the_commit_cap(root: Path) -> None:
    read = git(root, "rev-parse", "trunk")
    write_saved(root, read, make_row("R1", paths=["a.py:1"], read=read))
    toml = (root / ".agents" / "harness.toml").read_text(encoding="utf-8")
    land(root, ".agents/harness.toml", toml + "carryMaxCommits = 0\n")

    lines = table(root)

    assert lines[2].endswith(". trunk has moved since: re-audit.")


def test_table_adds_no_carry_words_when_the_base_did_not_move(root: Path) -> None:
    read = git(root, "rev-parse", "trunk")
    write_saved(root, read, make_row("R1", paths=["a.py:1"], read=read))

    lines = table(root)

    assert re.fullmatch(rf"Audited trunk {read[:9]} at [^.]+\.", lines[2])
