"""reply-row-ids holds a turn once when its reply names a row ID with no words."""

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "support"))

import hook_project

HOOK = "reply-row-ids.py"


def stop(project: Path, reply: str, session: str = "s1") -> subprocess.CompletedProcess[str]:
    payload = {
        "cwd": str(project),
        "hook_event_name": "Stop",
        "session_id": session,
        "last_assistant_message": reply,
    }
    return hook_project.run_hook(project, HOOK, "Stop", payload)


def test_holds_the_turn_for_a_reply_with_an_id_that_has_no_words(tmp_path: Path) -> None:
    project = hook_project.make_project(tmp_path / "project")

    done = stop(project, "| Push the library | Needs R4 first |")

    assert done.returncode == 2
    assert 'reply-row-ids: "R4" has no words before it in: Needs R4 first' in done.stderr
    assert "A row ID never stands alone" in done.stderr


def test_lets_the_turn_end_for_a_reply_that_says_what_each_row_is(tmp_path: Path) -> None:
    project = hook_project.make_project(tmp_path / "project")

    done = stop(project, "Needs the app on the new version (R4) first.")

    assert (done.returncode, done.stdout, done.stderr) == (0, "", "")


def test_lets_the_turn_end_on_a_second_stop_with_the_same_findings(tmp_path: Path) -> None:
    project = hook_project.make_project(tmp_path / "project")
    assert stop(project, "Needs R4 first.").returncode == 2

    again = stop(project, "Needs R4 first.")

    assert (again.returncode, again.stdout) == (0, "")


def test_holds_the_turn_again_when_the_findings_change(tmp_path: Path) -> None:
    project = hook_project.make_project(tmp_path / "project")
    assert stop(project, "Needs R4 first.").returncode == 2

    again = stop(project, "Needs D8 first.")

    assert again.returncode == 2


def test_lets_the_turn_end_on_a_second_stop_that_flags_the_same_token_in_other_text(
    tmp_path: Path,
) -> None:
    project = hook_project.make_project(tmp_path / "project")
    assert stop(project, "Needs R4 first.").returncode == 2

    again = stop(project, "The gate waits on R4 today.")

    assert (again.returncode, again.stdout) == (0, "")


def test_holds_the_turn_again_on_a_second_stop_that_flags_another_token(tmp_path: Path) -> None:
    project = hook_project.make_project(tmp_path / "project")
    assert stop(project, "Needs R4 first.").returncode == 2

    again = stop(project, "The gate waits on R4 and D8 today.")

    assert again.returncode == 2
    assert '"D8" has no words before it' in again.stderr


def test_lets_the_turn_end_for_a_row_id_given_as_an_example(tmp_path: Path) -> None:
    project = hook_project.make_project(tmp_path / "project")

    done = stop(project, "A token such as R4 names one row.")

    assert (done.returncode, done.stdout, done.stderr) == (0, "", "")


def test_holds_each_session_once(tmp_path: Path) -> None:
    project = hook_project.make_project(tmp_path / "project")
    assert stop(project, "Needs R4 first.", "s1").returncode == 2

    other = stop(project, "Needs R4 first.", "s2")

    assert other.returncode == 2


def test_holds_the_turn_again_after_a_clean_reply_removed_the_saved_findings(
    tmp_path: Path,
) -> None:
    project = hook_project.make_project(tmp_path / "project")
    assert stop(project, "Needs R4 first.").returncode == 2
    assert stop(project, "The gate is green.").returncode == 0

    again = stop(project, "Needs R4 first.")

    assert again.returncode == 2


def test_stays_silent_on_an_event_that_is_not_stop(tmp_path: Path) -> None:
    project = hook_project.make_project(tmp_path / "project")
    payload = {"cwd": str(project), "last_assistant_message": "Needs R4 first."}

    done = hook_project.run_hook(project, HOOK, "PostToolUse", payload)

    assert (done.returncode, done.stdout, done.stderr) == (0, "", "")


SPEC = (
    "# A spec\n\nDate: 2026-01-01\nStatus: draft\n\n"
    "| ID | Requirement |\n|---|---|\n| R2 | A row. |\n| R4 | A row. |\n"
)


def session(path: Path, tool_inputs: list[dict[str, str]], said: str = "") -> Path:
    """A Claude Code transcript with one Read call per input and one earlier reply."""
    calls = [{"type": "tool_use", "name": "Read", "input": i} for i in tool_inputs]
    records = [{"type": "assistant", "message": {"content": [call]}} for call in calls]
    records.append({"type": "assistant", "message": {"content": [{"type": "text", "text": said}]}})
    path.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
    return path


def stop_in(project: Path, reply: str, transcript: Path) -> subprocess.CompletedProcess[str]:
    payload = {
        "cwd": str(project),
        "hook_event_name": "Stop",
        "session_id": "s1",
        "last_assistant_message": reply,
        "transcript_path": str(transcript),
    }
    return hook_project.run_hook(project, HOOK, "Stop", payload)


def test_holds_a_bare_row_id_of_a_spec_the_session_read(tmp_path: Path) -> None:
    project = hook_project.make_project(tmp_path / "project")
    spec = project / "docs/specs/2026-01-01-a.md"
    spec.parent.mkdir(parents=True)
    spec.write_text(SPEC, encoding="utf-8")
    transcript = session(tmp_path / "t.jsonl", [{"file_path": str(spec)}])

    done = stop_in(project, "Needs R4 first.", transcript)

    assert done.returncode == 2
    assert '"R4" has no words before it' in done.stderr


def test_lets_a_token_that_no_spec_of_the_session_holds_end_the_turn(tmp_path: Path) -> None:
    project = hook_project.make_project(tmp_path / "project")
    spec = project / "docs/specs/2026-01-01-a.md"
    spec.parent.mkdir(parents=True)
    spec.write_text(SPEC, encoding="utf-8")
    transcript = session(tmp_path / "t.jsonl", [{"file_path": str(spec)}])

    done = stop_in(project, "S3 holds the files. Needs the new pin (R4) first.", transcript)

    assert (done.returncode, done.stderr) == (0, "")


def test_lets_every_token_end_the_turn_when_the_session_read_no_spec(tmp_path: Path) -> None:
    project = hook_project.make_project(tmp_path / "project")
    transcript = session(tmp_path / "t.jsonl", [{"file_path": str(project / "README.md")}])

    done = stop_in(project, "R2 can issue one token per person.", transcript)

    assert (done.returncode, done.stderr) == (0, "")


def test_lets_a_row_id_the_session_wrote_as_a_name_end_the_turn(tmp_path: Path) -> None:
    project = hook_project.make_project(tmp_path / "project")
    spec = project / "docs/specs/2026-01-01-a.md"
    spec.parent.mkdir(parents=True)
    spec.write_text(SPEC, encoding="utf-8")
    said = "Each project uses its own private R2 bucket."
    transcript = session(tmp_path / "t.jsonl", [{"file_path": str(spec)}], said)

    done = stop_in(project, "R2 can issue one token per person. Needs R4 first.", transcript)

    assert done.returncode == 2
    assert '"R4"' in done.stderr
    assert '"R2"' not in done.stderr
