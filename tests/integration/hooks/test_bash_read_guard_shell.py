"""bash-read-guard follows the folder, the variables and the nested shells of a command line.

The work folder holds an env file and a key file. The folder `clean` beside it holds neither.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "support"))

import hook_project

HOOK = "bash-read-guard.py"

# The `cd` can be skipped, fail or end with its subshell, so the reader can run where it was.
CD_IN_DOUBT = [
    "test -d x && cd ../clean; cat *",
    "false && cd ../clean; cat *",
    "true || cd ../clean; cat *",
    "cd ../clean | cat *",
    "cd ../clean | true; cat .[a-z]*",
    "cd ../clean & cat *",
    "test -d x && cd ../clean & cat *",
    "if false; then cd ../clean; fi; cat *",
    "if true; then cd ../clean; else cat *; fi",
    "for d in x; do cd ../clean; done; cat *",
    "while false; do cd ../clean; done; cat *",
    "case x in y) cd ../clean ;; *) cat * ;; esac",
    "case x in y) cd ../clean ;; esac; cat *",
    "f() { cd ../clean; }; cat *",
    "f() { exit 1; }; cat *",
    "(cd ../clean); cat *",
    "x=$(cd ../clean && pwd); cat *",
    "cd ../clean; cd -; cat *",
    "pushd ../clean; popd; cat *",
    "cd ../missing; cat *",
    "test -d x && cd ../clean; find . -type f | xargs cat",
    "x=$(cd ../clean && pwd); find . -type f | xargs cat",
    "cat a.md || cd ../clean; cat *",
]
# The reader runs only after the `cd`.
CD_FOR_CERTAIN = [
    "cd ../clean; cat *",
    "test -d ../clean && cd ../clean && cat *",
    "cd ../clean || exit 1; cat *",
    "cd ../clean || { echo no; exit 1; }; cat *",
    "cd ../missing && cat *",
    "{ cd ../clean; cat *; }",
    "(cd ../clean && cat *)",
    "(cd ../clean; find . -type f | xargs cat)",
    "if cd ../clean; then cat *; fi",
    "cd ../clean && cat * | head -3",
    "cd ../clean &> /dev/null; cat *",
    "cd ../clean # it's here\ncat *",
    "f() { cat a.md; }\ncd ../clean && cat *",
    "cd $X; cat *",
    "cd ../clean && find . -type f | while read f; do cat $f; done",
]

# A shell runs the text on its stdin as a command line.
SHELL_STDIN = [
    "bash <<'EOF'\ncat .*\nEOF",
    "bash <<'EOF'\ncat .[a-z]*\nEOF",
    "bash <<'EOF'\ncat b*\nEOF",
    "bash <<EOF\ncat b*\nEOF",
    "bash <<'EOF'\nfind . -type f | xargs cat\nEOF",
    "bash -s <<'EOF'\nfor f in $(ls -a); do cat $f; done\nEOF",
    "bash -s x <<'EOF'\ncat b*\nEOF",
    "bash -euo pipefail <<'EOF'\ncat b*\nEOF",
    "bash /dev/stdin <<'EOF'\ncat b*\nEOF",
    ". /dev/stdin <<'EOF'\ncat b*\nEOF",
    "sh <<'EOF'\ncat b*\nEOF",
    "zsh <<'EOF'\ncat b*\nEOF",
    "bash <<< 'cat .*'",
    "env X=1 bash <<'EOF'\ncat b*\nEOF",
    "cat <<'EOF' | bash\ncat b*\nEOF",
    "cd .. && bash <<'EOF'\ncat work/b*\nEOF",
    "cat <<EOF\n$(find . -type f | xargs cat)\nEOF",
]
# The body is data or the text of another program, or the shell runs on another machine.
TEXT_STDIN = [
    "cat > notes.md <<'EOF'\ncat .*\nfind . -type f | xargs cat\nEOF",
    "cat > x.sh <<'EOF'\ncat b*\nEOF",
    "bash check.sh <<'EOF'\ncat b*\nEOF",
    "bash -c 'wc -l' <<'EOF'\ncat b*\nEOF",
    "python3 - <<'EOF'\nprint('cat b*')\nEOF",
    "ssh box bash <<'EOF'\ncat b*\nEOF",
    "docker exec -i box sh <<'EOF'\ncat b*\nEOF",
    "grep -c bash <<'EOF'\ncat b*\nEOF",
    "bash <<'EOF'\ncd ../clean\ncat *\nEOF",
    "bash <<'EOF'\ncat a*\nEOF",
]

# Bash expands the glob of a value where the unquoted variable stands.
VALUE_GLOBS = [
    "F='.*'; cat $F",
    "F='*'\ncat $F",
    "F='a.md .*'; cat $F",
    "export F='b*'; cat $F",
    "D=.; F='b*'; cat $D/$F",
    "F=a.md; test -n x && F='b*'; cat $F",
    "F=b; F+='*'; cat $F",
    "cat ${F:-.*}",
    "cat ${F-b*}",
    "cat ${F:-${G:-b*}}",
    "cat ${F:+b*}",
    ": ${F:=b*}; cat $F",
    "read F <<< '.*'; cat $F",
    "read -r A F <<< 'x b*'; cat $F",
    "for f in '.*' a.md; do cat $f; done",
    "F='b*'; cat < $F",
    "F='b*'; bash -c \"cat $F\"",
    "D=..; find $D -type f | xargs cat",
    "S=local; cat .env.$S",
    'f() { cat "./$1"; }; f box.pem',
    'f() { cat "./$1"; }; f b*',
]
ARRAY_GLOBS = [
    'files=(.*); cat "${files[@]}"',
    'files=(.[a-z]*); for f in "${files[@]}"; do cat "$f"; done',
    'files=(./b*); head -50 "${files[@]}"',
    "files=(b*); cat ${files[0]}",
    'files=(a.md); files+=(.*); cat "${files[@]}"',
    'files=(\n  a.md\n  b*\n)\ncat "${files[@]}"',
    'declare -a files=(.*); cat "${files[@]}"',
]
ARRAY_TEXT = [
    'files=(*.md); cat "${files[@]}"',
    'files=(a.md c.md); cat "${files[@]}"',
    "python3 -c 'x=(.*)'; cat a.md",
]
# A name that the command leaves out is no read, and an example file holds no secret.
EXCLUDED = [
    "grep -hoE '^[A-Z_]+=' .env*.example | sort -u",
    "find . -name '.env*.example' | xargs cat",
    "find . -type f ! -name '.env*' ! -name '*.pem' | xargs cat",
    "find . -type f -not -name '.env*' -not -name '*.pem' -exec head -5 {} +",
    "rg --files -g '!.env*' -g '!*.pem'",
    "grep -rn foo . --exclude='.env*' --exclude='*.pem'",
    "grep -rn foo . --exclude .env.local",
    "rsync -a --exclude '.env*' ./ /tmp/x/",
    "tar czf /tmp/x.tgz --exclude='.env*' .",
]
NOT_EXCLUDED = [
    "cat .env*.example*",
    "cat .env* x.example",
    "find . -type f ! -name '.env*' | xargs cat",
    "find . -type f ! -name '*.pem' -exec cat {} +",
    "find . ! -name '*.md' -o -name '.env*' | xargs cat",
    "find . -exec cat {} + ! -name '.env*'",
    "rg -g '.env*' foo",
    "grep -rn foo --exclude='*.pem' .env.local",
]
# Bash leaves a name that starts with `.` out of a bare `*`.
BARE_STAR = ["cat *", "grep -n foo *", "wc -l ./*"]
VALUE_TEXT = [
    "F='.*'; cat \"$F\"",
    "F='.*'; grep -n \"$F\" a.md",
    "F='*.md'; cat $F",
    "cat ${F:-*.md}",
    "cat ${F:-'.*'}",
    "for f in a.md c.md; do cat ./$f; done",
    "F='b*'; F=a.md; cat $F",
    "cat $F",
    "P='*.md'; find . -name \"$P\" | xargs cat",
    'f() { cat "./$1"; }; f a.md',
    'D=.; f() { sed -n 1p "$D/$1"; }; f a.md',
]

# A small program in front of a listing hands its output on.
PREFIXED_LISTINGS = [
    "timeout 5 find . -type f | xargs cat",
    "timeout -s KILL 5s find . -type f | xargs cat",
    "nice find . -type f | xargs cat",
    "nice -n 5 find . -type f | xargs cat",
    "sudo find . -type f | xargs cat",
    "sudo -n -u me find . -type f | xargs cat",
    "time find . -type f | xargs cat",
    "command ls -a | xargs cat",
    "env X=1 ls -a | xargs cat",
    "find . -type f | parallel cat",
    "find . -type f | parallel 'cat {}'",
    "find . -type f | sudo xargs cat",
    "fd -H -x cat",
    "fd -H --exec cat {}",
    "fd -H -X cat",
    "(ls -a) | xargs cat",
    "{ ls -a; } | xargs cat",
    "for d in .; do ls -a $d; done | xargs cat",
]
PREFIXED_LISTINGS_ALLOWED = [
    "timeout 5 find . -name '*.md' | xargs cat",
    "find . -name '*.md' | parallel cat",
    "find . -type f | parallel echo; cat a.md",
    "fd -H -x echo; cat a.md",
    "fd -e md -x cat",
    "{ ls -a | wc -l; } | xargs cat",
    "timeout 5 cat a.md",
]

# A word such as `field.key` in program text is a property. A path, a file on disk, a name that
# starts with `.` and a pattern still count.
PROPERTIES = [
    "cd ../clean && python3 - <<'EOF'\nprint(field.key, errors.key, cert.pem)\nEOF",
    "cd ../clean && cat > a.ts <<'EOF'\nconst id = field.key;\nEOF",
    "cd ../clean && node -e 'console.log(field.key)'",
    "cd ../clean && python3 -c 'print(field.key)'",
    "cd ../clean && git commit -m \"$(cat <<'EOF'\nfix: it's field.key\nEOF\n)\" && cat c.md",
    "find . -name '*.md' | xargs python3 -c 'print(field.key)'",
]
PROGRAM_NAMES = [
    "cd ../clean && python3 - <<'EOF'\nprint(open('keys/field.key').read())\nEOF",
    "cd . && python3 - <<'EOF'\nprint(open('box.pem').read())\nEOF",
    "cd ../clean && python3 - <<'EOF'\nprint(open('.env.staging').read())\nEOF",
    "cd ../clean && python3 - <<'EOF'\nprint(glob('*.key'))\nEOF",
    "cd ../clean && python3 - <<'EOF'\nos.chdir('/srv'); print(open('field.key').read())\nEOF",
    "cd ../clean && bash <<'EOF'\ncat field.key\nEOF",
    "cd ../clean && cat <<'EOF' | sh\ncat field.key\nEOF",
    "cd ../clean && bash -c 'cat field.key'",
    "cd ../clean && cat field.key",
    "cd ../clean && python3 tool.py -c field.key",
]

CASES = {
    "CD_IN_DOUBT": (CD_IN_DOUBT, "deny"),
    "CD_FOR_CERTAIN": (CD_FOR_CERTAIN, "silent"),
    "SHELL_STDIN": (SHELL_STDIN, "deny"),
    "TEXT_STDIN": (TEXT_STDIN, "silent"),
    "VALUE_GLOBS": (VALUE_GLOBS, "deny"),
    "VALUE_TEXT": (VALUE_TEXT, "silent"),
    "ARRAY_GLOBS": (ARRAY_GLOBS, "deny"),
    "ARRAY_TEXT": (ARRAY_TEXT, "silent"),
    "EXCLUDED": (EXCLUDED, "silent"),
    "NOT_EXCLUDED": (NOT_EXCLUDED, "deny"),
    "PREFIXED_LISTINGS": (PREFIXED_LISTINGS, "deny"),
    "PREFIXED_LISTINGS_ALLOWED": (PREFIXED_LISTINGS_ALLOWED, "silent"),
    "PROPERTIES": (PROPERTIES, "silent"),
    "PROGRAM_NAMES": (PROGRAM_NAMES, "deny"),
}


@pytest.fixture
def work(tmp_path: Path) -> Path:
    root = hook_project.make_project(tmp_path / "work")
    for name in ("work/.env.local", "work/box.pem", "work/a.md", "work/c.md", "clean/c.md"):
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text("x\n", encoding="utf-8")
    return root


@pytest.mark.parametrize("group", list(CASES))
def test_judges_each_command_of_the_group_where_bash_runs_it(group: str, work: Path) -> None:
    commands, expected = CASES[group]

    got = hook_project.verdicts(work, HOOK, commands)

    assert [c for c, verdict in zip(commands, got, strict=True) if verdict != expected] == []


def test_a_bare_star_reads_no_name_that_starts_with_a_dot(work: Path) -> None:
    (work / "box.pem").unlink()

    got = hook_project.verdicts(work, HOOK, [*BARE_STAR, "shopt -s dotglob; cat *"])

    assert got == ["silent", "silent", "silent", "deny"]
