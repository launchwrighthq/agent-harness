"""The render-spec hook renders a changed spec and holds a turn that links a missing page."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[3] / "hooks" / "render-spec.py"
SPEC = "# A spec\n\nDate: 2026-01-01\nStatus: draft\n\n## 1. Scope\n\nOne line.\n"


@pytest.fixture
def root(tmp_path: Path) -> Path:
    project = Path(os.path.realpath(tmp_path / "project"))
    project.mkdir()
    subprocess.run(["git", "init", "--quiet", str(project)], check=True)
    return project


@pytest.fixture
def tree(root: Path) -> Path:
    worktree = root / ".claude" / "worktrees" / "wt"
    worktree.mkdir(parents=True)
    # A worktree has `.git` as a file, which is all `repo_root_for` reads.
    (worktree / ".git").write_text("gitdir: /nowhere\n", encoding="utf-8")
    return worktree


def write(base: Path, relative: str, text: str) -> Path:
    path = base / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def hook(root: Path, payload: dict[str, object]) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(root)}
    return subprocess.run(
        [sys.executable, str(HOOK)],
        cwd=root,
        input=json.dumps({"cwd": str(root), **payload}),
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


def stop(root: Path, reply: str) -> subprocess.CompletedProcess[str]:
    return hook(root, {"hook_event_name": "Stop", "last_assistant_message": reply})


def test_lets_a_reply_with_a_working_link_or_no_link_end_the_turn(root: Path) -> None:
    write(root, "docs/specs/dist/live.html", "<html></html>")

    assert stop(root, f"See file://{root}/docs/specs/dist/live.html").returncode == 0
    assert stop(root, "No link here.").returncode == 0


def test_names_the_worktree_page_when_the_reply_links_the_main_checkout(
    root: Path, tree: Path
) -> None:
    write(tree, "docs/specs/2026-01-01-moved.md", SPEC)
    write(tree, "docs/specs/dist/2026-01-01-moved.html", "<html></html>")

    done = stop(root, f"The spec:\nfile://{root}/docs/specs/dist/2026-01-01-moved.html\n")

    assert done.returncode == 2
    assert f"file://{root}/docs/specs/dist/2026-01-01-moved.html does not exist" in done.stderr
    assert f"The page exists at file://{tree}/docs/specs/dist/2026-01-01-moved.html" in done.stderr


def test_renders_the_missing_page_of_a_landed_spec_and_ends_the_turn(root: Path) -> None:
    write(root, "docs/specs/2026-01-01-landed.md", SPEC)
    page = root / "docs/specs/dist/2026-01-01-landed.html"

    done = stop(root, f"[spec]({page})")

    assert done.stderr == ""
    assert done.returncode == 0
    assert page.is_file()


def test_holds_a_link_that_no_checkout_holds(root: Path) -> None:
    done = stop(root, f"file://{root}/docs/specs/dist/2026-01-01-ghost.html")

    assert done.returncode == 2
    assert "No checkout of this project holds that page or its source" in done.stderr


def test_reads_the_reply_from_the_transcript_when_the_payload_has_none(root: Path) -> None:
    reply = {
        "type": "assistant",
        "message": {"content": [{"type": "text", "text": f"{root}/docs/specs/dist/gone.html"}]},
    }
    asked = {"type": "user", "message": {"content": "go"}}
    transcript = write(root, "transcript.jsonl", f"{json.dumps(asked)}\n{json.dumps(reply)}\n")

    done = hook(root, {"hook_event_name": "Stop", "transcript_path": str(transcript)})

    assert done.returncode == 2
    assert f"file://{root}/docs/specs/dist/gone.html does not exist" in done.stderr


def test_adds_the_land_note_for_a_worktree_render_only(root: Path, tree: Path) -> None:
    in_tree = hook(
        root,
        {
            "hook_event_name": "PostToolUse",
            "tool_input": {"file_path": str(write(tree, "docs/specs/2026-01-01-wt.md", SPEC))},
        },
    )
    in_main = hook(
        root,
        {
            "hook_event_name": "PostToolUse",
            "tool_input": {"file_path": str(write(root, "docs/specs/2026-01-01-main.md", SPEC))},
        },
    )

    context = json.loads(in_tree.stdout)["hookSpecificOutput"]["additionalContext"]
    assert "exists in this worktree only" in context
    assert (tree / "docs/specs/dist/2026-01-01-wt.html").is_file()
    assert "Rendered the spec" in in_main.stdout
    assert "worktree only" not in in_main.stdout


def test_reports_a_refused_render_with_the_renderer_message(root: Path) -> None:
    source = write(root, "docs/specs/2026-01-01-bad.md", "# Bad\n\nDate: 2026-01-01\n")

    done = hook(root, {"hook_event_name": "PostToolUse", "tool_input": {"file_path": str(source)}})

    context = json.loads(done.stdout)["hookSpecificOutput"]["additionalContext"]
    assert context == (
        "The spec did not render, so there is no page yet: "
        f"{source}: missing 'Status:' below the H1"
    )


def test_renders_a_missing_image_as_a_box_and_warns_in_placeholder_mode(root: Path) -> None:
    write(root, ".agents/harness.toml", '[specs]\nmissingAssets = "placeholder"\n')
    source = write(root, "docs/specs/2026-01-01-a.md", SPEC + "\n![Board](assets/board.svg)\n")

    done = hook(root, {"hook_event_name": "PostToolUse", "tool_input": {"file_path": str(source)}})

    context = json.loads(done.stdout)["hookSpecificOutput"]["additionalContext"]
    assert context.startswith("Rendered the spec.")
    assert (
        f"\nwarning: {source}:10: the image assets/board.svg has no file at "
        f"{root}/docs/specs/assets/board.svg; the page shows a placeholder"
    ) in context
    page = (root / "docs/specs/dist/2026-01-01-a.html").read_text(encoding="utf-8")
    assert "image missing: assets/board.svg" in page


def test_renders_a_spec_in_a_folder_that_the_config_names(root: Path) -> None:
    write(root, ".agents/harness.toml", '[specs]\ndirs = ["design"]\n')
    source = write(root, "design/a.md", SPEC)

    done = hook(root, {"hook_event_name": "PostToolUse", "tool_input": {"file_path": str(source)}})

    assert f"file://{root}/design/dist/a.html" in done.stdout
    assert (root / "design/dist/a.html").is_file()


def test_renders_a_spec_that_a_shell_command_wrote_at_the_end_of_the_turn(root: Path) -> None:
    write(root, "docs/specs/2026-01-01-heredoc.md", SPEC)

    done = hook(root, {"hook_event_name": "Stop", "last_assistant_message": "done"})

    assert done.returncode == 0
    assert "Rendered the spec" in json.loads(done.stdout)["hookSpecificOutput"]["additionalContext"]
    assert (root / "docs/specs/dist/2026-01-01-heredoc.html").is_file()


QA_CONFIG = '[specs]\ndirs = ["docs/specs", "docs/qa"]\n\n[specs.kinds."docs/qa"]\nkind = "qa"\n'
REPORT = "# A pass\n\nDate: 2026-01-01\nStatus: untested\n\n## 1. Steps\n\nOne line.\n"


@pytest.mark.parametrize("pattern", ["docs/qa/", "docs/qa/*"])
def test_renders_a_qa_report_in_a_gitignored_folder_at_the_end_of_the_turn(
    root: Path, pattern: str
) -> None:
    write(root, ".agents/harness.toml", QA_CONFIG)
    write(root, ".gitignore", f"{pattern}\n")
    write(root, "docs/qa/2026-01-01-pass.md", REPORT)

    done = hook(root, {"hook_event_name": "Stop", "last_assistant_message": "done"})

    assert done.returncode == 0
    assert (root / "docs/qa/dist/2026-01-01-pass.html").is_file()


def test_leaves_a_gitignored_file_of_a_spec_folder_unrendered(root: Path) -> None:
    write(root, ".agents/harness.toml", QA_CONFIG)
    write(root, ".gitignore", "docs/specs/scratch.md\n")
    write(root, "docs/specs/scratch.md", SPEC)

    done = hook(root, {"hook_event_name": "Stop", "last_assistant_message": "done"})

    assert done.returncode == 0
    assert not (root / "docs/specs/dist/scratch.html").exists()


def test_skips_every_render_without_a_trusted_project_root(root: Path) -> None:
    source = write(root, "docs/specs/2026-01-01-x.md", SPEC)
    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}

    done = subprocess.run(
        [sys.executable, str(HOOK)],
        input=json.dumps(
            {"hook_event_name": "PostToolUse", "tool_input": {"file_path": str(source)}}
        ),
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )

    assert done.returncode == 0
    assert done.stdout == ""
    assert not (root / "docs/specs/dist/2026-01-01-x.html").exists()


NOTES_CONFIG = '[specs]\ndirs = ["docs/specs", "private/specs"]\n'


def git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        check=True,
        capture_output=True,
    )


@pytest.fixture
def notes(root: Path) -> Path:
    """A nested notes repository at `private/` that holds a spec folder of the project."""
    write(root, ".agents/harness.toml", NOTES_CONFIG)
    write(root, ".gitignore", "/private\n/.claude/worktrees/\n")
    git(root, "add", ".agents", ".gitignore")
    git(root, "commit", "--quiet", "-m", "init")
    private = root / "private"
    private.mkdir()
    git(private, "init", "--quiet")
    return private


def post(root: Path, source: Path) -> subprocess.CompletedProcess[str]:
    return hook(root, {"hook_event_name": "PostToolUse", "tool_input": {"file_path": str(source)}})


def test_renders_a_spec_of_a_nested_repository_with_the_project_config(
    root: Path, notes: Path
) -> None:
    source = write(notes, "specs/2026-01-01-n.md", SPEC)

    done = post(root, source)

    assert f"file://{root}/private/specs/dist/2026-01-01-n.html" in done.stdout
    assert (notes / "specs/dist/2026-01-01-n.html").is_file()


def test_renders_a_nested_spec_that_a_worktree_reaches_through_its_link(
    root: Path, notes: Path
) -> None:
    tree = root / ".claude" / "worktrees" / "wt"
    git(root, "worktree", "add", "--quiet", "-b", "wt", str(tree))
    (tree / "private").symlink_to(notes, target_is_directory=True)
    source = write(tree, "private/specs/2026-01-01-w.md", SPEC)

    done = post(root, source)

    assert "Rendered the spec" in done.stdout
    assert "worktree only" not in done.stdout
    assert (notes / "specs/dist/2026-01-01-w.html").is_file()


def test_renders_a_changed_spec_of_a_nested_repository_at_the_end_of_the_turn(
    root: Path, notes: Path
) -> None:
    write(notes, "specs/2026-01-01-s.md", SPEC)

    done = stop(root, "done")

    assert done.returncode == 0, done.stderr
    assert "Rendered the spec" in done.stdout
    assert (notes / "specs/dist/2026-01-01-s.html").is_file()


def test_leaves_a_file_of_an_unconfigured_nested_repository_unrendered(root: Path) -> None:
    other = root / "vendor" / "lib"
    other.mkdir(parents=True)
    git(other, "init", "--quiet")
    source = write(other, "docs/specs/a.md", SPEC)

    done = post(root, source)

    assert done.stdout == ""
    assert not (other / "docs/specs/dist/a.html").exists()


BROKEN = "# No header block\n\n## 1. Scope\n\nOne line.\n"


def transcript(path: Path, *calls: tuple[str, dict[str, str]]) -> Path:
    """A Claude Code transcript that starts before every test file and holds these tool calls."""
    records = [{"type": "user", "timestamp": "2000-01-01T00:00:00Z", "message": {"content": "go"}}]
    records += [
        {
            "type": "assistant",
            "timestamp": "2000-01-01T00:00:01Z",
            "message": {
                "content": [{"type": "tool_use", "id": f"t{n}", "name": name, "input": args}]
            },
        }
        for n, (name, args) in enumerate(calls)
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
    return path


def stop_in(root: Path, session: Path) -> subprocess.CompletedProcess[str]:
    payload = {"hook_event_name": "Stop", "last_assistant_message": "done"}
    return hook(root, {**payload, "transcript_path": str(session)})


def test_leaves_the_broken_spec_of_another_session_out_of_the_end_of_the_turn(
    root: Path, tmp_path: Path
) -> None:
    mine = write(root, "docs/specs/2026-01-01-mine.md", SPEC)
    write(root, "docs/specs/2026-01-01-theirs.md", BROKEN)
    command = f"cat > docs/specs/{mine.name} <<'EOF'"
    session = transcript(tmp_path / "s.jsonl", ("Bash", {"command": command}))

    done = stop_in(root, session)

    assert done.returncode == 0, done.stderr
    assert "theirs" not in done.stdout
    assert "Rendered the spec" in done.stdout
    assert (root / "docs/specs/dist/2026-01-01-mine.html").is_file()
    assert not (root / "docs/specs/dist/2026-01-01-theirs.html").exists()


def test_counts_a_spec_that_a_subagent_of_the_session_wrote(root: Path, tmp_path: Path) -> None:
    spec = write(root, "docs/specs/2026-01-01-agent.md", SPEC)
    session = transcript(tmp_path / "s.jsonl")
    transcript(tmp_path / "s/subagents/agent-a1.jsonl", ("Write", {"file_path": str(spec)}))

    done = stop_in(root, session)

    assert "Rendered the spec" in done.stdout
    assert (root / "docs/specs/dist/2026-01-01-agent.html").is_file()


def test_counts_no_spec_that_the_session_only_read(root: Path, tmp_path: Path) -> None:
    spec = write(root, "docs/specs/2026-01-01-read.md", SPEC)
    session = transcript(tmp_path / "s.jsonl", ("Read", {"file_path": str(spec)}))

    done = stop_in(root, session)

    assert done.stdout == ""
    assert not (root / "docs/specs/dist/2026-01-01-read.html").exists()


def test_renders_every_changed_spec_when_the_transcript_holds_no_tool_call(
    root: Path, tmp_path: Path
) -> None:
    write(root, "docs/specs/2026-01-01-any.md", SPEC)
    session = transcript(tmp_path / "s.jsonl")

    done = stop_in(root, session)

    assert "Rendered the spec" in done.stdout
    assert (root / "docs/specs/dist/2026-01-01-any.html").is_file()


FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "spec-extensions"
EXTENSIONS = '[specs]\nextensions = "spec-extensions"\n'
CHAT = 'BLOCKS = {"telegram": lambda block: "<div class=\'chat\'></div>"}\n'
MARKS = "\n```card\nOrders\nOne row.\n```\n\nPress :tag[new] and :nope[x].\n"


def extensions(root: Path) -> None:
    for module in FIXTURES.glob("*.py"):
        write(root, f"spec-extensions/{module.name}", module.read_text(encoding="utf-8"))
    write(root, "spec-extensions/chat.py", CHAT)
    write(root, ".agents/harness.toml", EXTENSIONS)


def test_renders_with_the_project_extensions_and_reports_each_note_and_warning(
    root: Path,
) -> None:
    extensions(root)
    source = write(root, "docs/specs/2026-01-01-ext.md", SPEC + MARKS)

    done = post(root, source)

    context = json.loads(done.stdout)["hookSpecificOutput"]["additionalContext"]
    link = f"file://{root}/docs/specs/dist/2026-01-01-ext.html"
    note = "note: spec-extensions/chat.py replaces the built-in block kind 'telegram'"
    assert context.startswith(f"Rendered the spec. Hand this back on a line of its own:\n{link}\n")
    assert f"\n{note}\n" in context
    assert f"\nwarning: {source}:15: no inline mark 'nope'" in context
    page = (root / "docs/specs/dist/2026-01-01-ext.html").read_text(encoding="utf-8")
    assert '<div class="fx-card"><b>Orders</b><p>One row.</p></div>' in page
    assert '<span class="fx-tag">new</span>' in page


def test_reports_a_project_extension_that_fails_to_import_as_a_refusal(root: Path) -> None:
    write(root, ".agents/harness.toml", EXTENSIONS)
    write(root, "spec-extensions/bad.py", "BLOCKS = {}\nraise ValueError('broken')\n")
    source = write(root, "docs/specs/2026-01-01-bad-ext.md", SPEC)

    done = post(root, source)

    context = json.loads(done.stdout)["hookSpecificOutput"]["additionalContext"]
    assert context == (
        "The spec did not render, so there is no page yet: "
        f"{source}: spec-extensions/bad.py fails to import: ValueError: broken"
    )
    assert not (root / "docs/specs/dist/2026-01-01-bad-ext.html").exists()
