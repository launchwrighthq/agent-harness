from typing import Any

from agent_harness.spec.carry import (
    Carry,
    Change,
    TouchedRow,
    check,
    hold_note,
    parse_diff,
    touch,
    touched_line,
)
from agent_harness.spec.footprint import Cited

HEAD = "h" * 40
READ = "r" * 40
OLDER = "o" * 40
MANIFEST = "modules/ci/package.json"

DIFF = f"""\
:100644 100644 1111111 2222222 M\t{MANIFEST}
:100644 000000 3333333 0000000 D\tdocs/gone.md
:100644 100644 4444444 4444444 R100\tdocs/old.md\tdocs/new.md
:100644 100644 5555555 6666666 M\tassets/logo.png

diff --git a/{MANIFEST} b/{MANIFEST}
index 1111111..2222222 100644
--- a/{MANIFEST}
+++ b/{MANIFEST}
@@ -3 +3 @@
-  "version": "0.0.0",
+  "version": "0.0.1",
@@ -14,0 +15,2 @@ "dependencies": {{
+    "a": "1",
+    "b": "2",
diff --git a/docs/gone.md b/docs/gone.md
deleted file mode 100644
index 3333333..0000000
--- a/docs/gone.md
+++ /dev/null
@@ -1,2 +0,0 @@
--- a/docs/trap.md
-two
diff --git a/docs/old.md b/docs/new.md
similarity index 100%
rename from docs/old.md
rename to docs/new.md
diff --git a/assets/logo.png b/assets/logo.png
index 5555555..6666666 100644
Binary files a/assets/logo.png and b/assets/logo.png differ
"""
CHANGES = parse_diff(DIFF)


class FakeGit:
    """Answers `rev-list --count <read>..<head>` from `counts`, and by read the `--raw` list and
    the patch of a diff from `diffs`, which holds the list, an empty line, then the patch."""

    def __init__(self, counts: dict[str, str], diffs: dict[str, str]) -> None:
        self.counts = counts
        self.diffs = diffs
        self.calls: list[list[str]] = []

    def __call__(self, args: list[str]) -> str | None:
        self.calls.append(args)
        if args[0] == "rev-list":
            return self.counts.get(args[2].split("..")[0])
        diff = self.diffs.get(args[args.index(HEAD) - 1])
        if diff is None:
            return None
        listed, _, patch = diff.partition("\n\n")
        return listed if "--raw" in args else patch

    def lists_run(self) -> int:
        return sum(1 for args in self.calls if "--raw" in args)

    def pathspecs(self) -> list[list[str]]:
        """The paths of each patch run, after its `--`."""
        return [args[args.index("--") + 1 :] for args in self.calls if "--patch" in args]


def cap() -> int:
    return 500


def done(rid: str, *paths: str, read: str = READ, evidence: str = "") -> dict[str, Any]:
    row: dict[str, Any] = {"id": rid, "requirement": f"req {rid}", "state": "done", "read": read}
    if paths:
        row["paths"] = list(paths)
    if evidence:
        row["evidence"] = evidence
    return row


def audit(*rows: dict[str, Any], head: str = READ, **extra: Any) -> dict[str, Any]:
    return {"stem": "a", "base": "trunk", "head": head, "rows": list(rows), **extra}


def test_reads_the_old_side_hunks_and_each_delete_rename_and_binary_change() -> None:
    assert parse_diff(DIFF) == {
        MANIFEST: Change("changed", ((3, 1), (14, 0))),
        "docs/gone.md": Change("deleted", ((1, 2),)),
        "docs/old.md": Change("renamed"),
        "assets/logo.png": Change("changed"),
    }


def test_leaves_a_cited_range_that_a_version_line_change_misses() -> None:
    assert touch(Cited(MANIFEST, (6, 12)), CHANGES[MANIFEST]) is None


def test_names_the_changed_lines_inside_a_cited_range() -> None:
    assert touch(Cited(MANIFEST, (2, 5)), CHANGES[MANIFEST]) == f"{MANIFEST} line 3 changed"


def test_counts_an_addition_just_before_a_cited_range_as_a_change_of_it() -> None:
    assert touch(Cited(MANIFEST, (15, 20)), CHANGES[MANIFEST]) == f"{MANIFEST} line 14 changed"


def test_touches_a_whole_file_citation_on_any_change() -> None:
    assert touch(Cited(MANIFEST), CHANGES[MANIFEST]) == f"{MANIFEST} changed"


def test_touches_a_cited_file_that_was_deleted_or_renamed() -> None:
    assert touch(Cited("docs/gone.md", (9, 9)), CHANGES["docs/gone.md"]) == "docs/gone.md deleted"
    assert touch(Cited("docs/old.md", (1, 1)), CHANGES["docs/old.md"]) == "docs/old.md renamed"


def test_touches_a_cited_range_of_a_file_whose_diff_names_no_line() -> None:
    logo = CHANGES["assets/logo.png"]

    assert touch(Cited("assets/logo.png", (1, 2)), logo) == "assets/logo.png changed"


def test_runs_no_git_when_every_row_was_read_at_the_base_head() -> None:
    git = FakeGit({}, {})

    carried = check(audit(done("R1", MANIFEST, read=HEAD)), HEAD, git, cap)

    assert carried == Carry()
    assert git.calls == []


def test_makes_the_whole_audit_stale_when_a_read_commit_is_unknown() -> None:
    carried = check(audit(done("R1", MANIFEST)), HEAD, FakeGit({}, {}), cap)

    assert carried.stale == "base"


def test_makes_the_whole_audit_stale_past_the_commit_cap() -> None:
    at_cap = FakeGit({READ: "500"}, {READ: DIFF})
    past_cap = FakeGit({READ: "501"}, {READ: DIFF})

    assert check(audit(done("R1", "docs/other.md")), HEAD, at_cap, cap).stale is None
    assert check(audit(done("R1", "docs/other.md")), HEAD, past_cap, cap).stale == "base"


def test_makes_the_whole_audit_stale_when_the_move_changes_the_spec_file() -> None:
    saved = audit(done("R1", "docs/other.md"), spec="docs/old.md")

    carried = check(saved, HEAD, FakeGit({READ: "2"}, {READ: DIFF}), cap)

    assert carried.stale == "spec"


def test_runs_one_diff_per_distinct_read_commit() -> None:
    git = FakeGit({READ: "2", OLDER: "5"}, {READ: DIFF, OLDER: ""})
    rows = [
        done("R1", f"{MANIFEST}:3"),
        done("R2", "docs/gone.md"),
        done("R3", MANIFEST, read=OLDER),
    ]

    carried = check(audit(*rows), HEAD, git, cap)

    assert git.lists_run() == 2
    assert git.pathspecs() == [[MANIFEST]]
    assert carried.counts == {READ: 2, OLDER: 5}
    assert carried.rows == (
        TouchedRow("R1", "req R1", READ, (f"{MANIFEST} line 3 changed",), (MANIFEST,)),
        TouchedRow("R2", "req R2", READ, ("docs/gone.md deleted",), ("docs/gone.md",)),
    )


def test_asks_the_patch_only_for_the_changed_files_that_a_row_cites_with_lines() -> None:
    rows = [
        done("R1", f"{MANIFEST}:40", "docs/other.md:1"),
        done("R2", "docs/gone.md:1", "assets/logo.png"),
        done("R3", f"{MANIFEST}:2-5"),
    ]
    git = FakeGit({READ: "2"}, {READ: DIFF})

    carried = check(audit(*rows, spec="docs/specs/a.md"), HEAD, git, cap)

    assert git.pathspecs() == [[MANIFEST]]
    assert [(row.id, row.reasons) for row in carried.rows] == [
        ("R2", ("docs/gone.md deleted", "assets/logo.png changed")),
        ("R3", (f"{MANIFEST} line 3 changed",)),
    ]


def test_runs_no_patch_when_no_changed_file_is_cited_with_lines() -> None:
    git = FakeGit({READ: "2"}, {READ: DIFF})

    carried = check(audit(done("R1", MANIFEST, "docs/other.md:1")), HEAD, git, cap)

    assert git.pathspecs() == []
    assert [row.reasons for row in carried.rows] == [(f"{MANIFEST} changed",)]


def test_makes_the_whole_audit_stale_with_the_error_when_git_output_fails() -> None:
    def broken(args: list[str]) -> str | None:
        if args[0] == "rev-list":
            return "1"
        raise UnicodeDecodeError("utf-8", b"\xe9", 0, 1, "invalid continuation byte")

    carried = check(audit(done("R1", MANIFEST)), HEAD, broken, cap)

    assert carried == Carry(
        stale="base",
        reason="the carry check failed: 'utf-8' codec can't decode byte 0xe9 in position 0: "
        "invalid continuation byte",
    )


def test_never_touches_an_open_blocked_or_deferred_row() -> None:
    rows = [
        {"id": "R1", "requirement": "r", "state": "missing", "paths": [MANIFEST], "read": READ},
        {"id": "R2", "requirement": "r", "state": "blocked", "question": "q?", "read": READ},
        {"id": "R3", "requirement": "r", "state": "deferred-by-operator", "quote": "later"},
    ]
    git = FakeGit({}, {})

    assert check(audit(*rows), HEAD, git, cap) == Carry()
    assert git.calls == []


def test_reads_an_old_audit_by_the_paths_its_evidence_names() -> None:
    rows = [
        {"id": "R1", "requirement": "r", "state": "done", "evidence": f"{MANIFEST}:40 pins it"},
        {"id": "R2", "requirement": "r", "state": "done", "evidence": "docs/other.md says so"},
        {"id": "R3", "requirement": "r", "state": "done", "evidence": "the tests pass"},
    ]

    carried = check(audit(*rows), HEAD, FakeGit({READ: "1"}, {READ: DIFF}), cap)

    assert [(row.id, row.reasons) for row in carried.rows] == [
        ("R1", (f"{MANIFEST} changed",)),
        ("R3", ("the evidence cites no file",)),
    ]


def test_touches_a_row_whose_cited_path_does_not_parse() -> None:
    carried = check(audit(done("R1", "/abs/file.py")), HEAD, FakeGit({READ: "1"}, {READ: ""}), cap)

    assert [row.reasons for row in carried.rows] == [
        ("the path '/abs/file.py' is no relative file path with an optional :line range",)
    ]


def test_writes_the_hold_lines_of_the_touched_rows() -> None:
    long = "the budget kill skips a devbox target and every other step that runs on a remote host"
    carried = Carry(
        counts={READ: 6},
        rows=(
            TouchedRow("R3", long, READ, (f"{MANIFEST} lines 95-101 changed",), (MANIFEST,)),
            TouchedRow("R7", "the docs describe it", READ, ("README.md changed",), ("README.md",)),
        ),
    )

    assert hold_note(carried, "main") == (
        "main moved 6 commits since R3 and R7 were read\n"
        "  R3 (the budget kill skips a devbox target and every other...): "
        f"{MANIFEST} lines 95-101 changed\n"
        "  R7 (the docs describe it): README.md changed"
    )
    assert touched_line(carried) == "R3, R7 touched by 2 files"
