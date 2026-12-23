# agent-harness

agent-harness installs agent skills, hooks, rules and git hooks into a git repository. Claude Code
and Codex read them. Every script runs on Python 3.11 or newer with the standard library and the
vendored wheels of `vendor/`. No script needs Node or a pip install.

## Install

Two install modes exist. A per-project install is the default. A global install is optional.

| Command | Writes |
|---|---|
| `python3 <package>/bin/ah install --project [--manifest <harness.toml> ...]` | The engine in `.claude/agent-harness/`, the skills in `.claude/skills/lw-*`, the rules in `.claude/rules/lw/`, the harness entries of the `hooks` key of `.claude/settings.json` and `.codex/hooks.json`, the links in `.agents/skills/`, the marked block in `AGENTS.md`, `.githooks/` and the lockfile `.claude/agent-harness/lock.json`. |
| `python3 <package>/bin/ah install --global` | `~/.claude/agent-harness/` and `~/.claude/skills/lw-*`. No hook and no rule. |

`<package>` is this folder. `--manifest` adds an extra manifest in the format of `harness.toml`,
for example the hooks and skills of one project. `harness.manifests` in the config names the
extra manifests that every install adds. A second install with no change changes
nothing, so Codex keeps its hook trust. A project hook in either hook file stays after the harness
entries. An install over an old project copy of a skill or a rule names each file of the copy and
writes nothing. Move the files you still need, or pass `--replace` (docs/install.md).

A global `ah` that runs inside a repository with a project install hands over to the project
engine. `ah install` never hands over: it installs the package of the engine that you start.
Claude Code prefers a personal skill to a project skill with the same name. Keep the global
install no older than the newest project install.

The project root is the top folder of the git checkout. For a project in a subfolder of a larger
checkout, set `AH_ROOT` to the project folder.

Details: [docs/install.md](docs/install.md).

## Config

Every project fact sits in `.agents/harness.toml`. Every key has a default, so a repository with
no config file works. A project install writes a commented starter file when none exists. It
never rewrites an existing file.

| Section | Holds | Details |
|---|---|---|
| `[harness]` | The base branch, the gate, test, land and env commands, guarded files, workspace rules, the app check skill, prompt directives, resource caps, extra banned words, the comment budget. | [docs/hooks.md](docs/hooks.md) |
| `[specs]` | The spec folders, the archive folder, the page folder, the audit store and the folder of renderer extensions. | [docs/spec.md](docs/spec.md) |
| `[env]` | The master env file, the other env files, the declarations, the layout check and the secret store. | [docs/env.md](docs/env.md) |
| `[deploy]` | The CI workflows and jobs, the environments, the phases and the serving targets. | [docs/deploy.md](docs/deploy.md) |
| `[branches]` | The remote base, the protected refs, the worktree folder, the rebuildable folder names and the age gates of `ah branch-audit`. `[branches.autoApply]` turns the worktree sweep on. | [docs/work.md](docs/work.md) |

`ah config get <key>` prints one value. A string prints as it is. Any other value prints as JSON.
Skill text names this command where it needs a project fact.

```bash
python3 .claude/agent-harness/bin/ah config get harness.baseBranch
python3 .claude/agent-harness/bin/ah config get specs.dirs
```

`harness.baseBranch` defaults to the branch of `refs/remotes/origin/HEAD`, else `main`. An empty
`gateCommand` or `testCommand` means that the repository has none.

## Commands

Run each command as `python3 .claude/agent-harness/bin/ah <command>` in a project install, or as
`python3 ~/.claude/agent-harness/bin/ah <command>` with only a global install.

| Command | Does | Details |
|---|---|---|
| `ah install` | Installs the harness in a project or globally. | [docs/install.md](docs/install.md) |
| `ah check [--global] [--no-git-config]` | Compares the installed files and registries with the lockfile and the manifests. Exits 1 and names each file that differs. `--no-git-config` skips the two git settings, for CI on a fresh clone. Prints the size of the always-loaded rules, and exits 1 when it is over `harness.rules.maxChars`. | [docs/install.md](docs/install.md) |
| `ah rules` | Prints each installed rule and each project rule of `.claude/rules/` with its line count and character count, a subtotal per group, the total, then the size of the rules that load in every session. `[harness.rules.paths]` scopes a rule to globs. A rule adapter in `.claude/adapters/rules/<rule id>.md` adds project notes to a rule or replaces its body. | [docs/install.md](docs/install.md) |
| `ah rules --diff <ref>` | In the agent-harness repository: prints the byte change of each always-loaded package rule between a git ref and the tree, then the total line that a release note carries. | [docs/install.md](docs/install.md) |
| `ah selftest [--no-git-config]` | Runs the fixture of every installed hook for Claude Code and Codex, then the portability checks. `--no-git-config` skips the two git settings and the global-hooks runs, for CI on a fresh clone. | [docs/install.md](docs/install.md) |
| `ah lint <path ...>` | Finds banned words, banned fillers and em dashes in Markdown, code comments and Python docstrings. `--changed` adds the spec references in comments, on the lines new since the base branch. `--refs <path>` lists the spec references of every line. `--words` prints the banned lists. | [docs/install.md](docs/install.md) |
| `ah comments [path ...]` | Checks the comment budget: the longest comment block and the comment share of each source file. Exits 1 on a finding. | [docs/hooks.md](docs/hooks.md) |
| `ah config get <key>` | Prints one config value. | this file |
| `ah spec render\|compat\|audit\|codex\|goal\|restate\|repoint` | Renders a spec page, compares each spec under the v0.8.4 parser and the current renderer, and runs the audit store, the Codex review, the goal and the reconcile steps. | [docs/spec.md](docs/spec.md) |
| `ah env <subcommand>` | Reads and changes `.env*` files. It shows no value unless `get --reveal` is passed. | [docs/env.md](docs/env.md) |
| `ah deploy-status` | Prints the verdict of the last deploy, its phases and what each target serves. It only reads. | [docs/deploy.md](docs/deploy.md) |
| `ah work-status [--repo]` | Reports the work in progress from transcripts, git and saved audits. `--repo` reads git and the store alone. | [docs/work.md](docs/work.md) |
| `ah branch-audit` | Judges what each worktree, branch and stray folder holds that the base lacks, and prints a prune plan. `--apply --only <ids>` runs the rows the user names. | [docs/work.md](docs/work.md) |
| `ah worktree add <name> [--from <ref>]`, `ah worktree remove <name>` and `ah worktree claim <name>` | Adds `.claude/worktrees/<name>` of the main checkout on the new branch `<name>` (from `harness.baseBranch`, or `<ref>`), records the agent session that made it, and prints its path. Removes a worktree of this repository that would lose no tracked change and no commit, and keeps its branch. Claims a worktree that has no owner for this session. None takes a path. | [docs/hooks.md](docs/hooks.md) |
| `ah refusals [--since <days>] [--replay] [--show]` | Counts the Bash calls of the project that a hook refused, per hook, from the transcripts on this machine. `--replay` gives each refused command to the installed guards again and runs none of them. It prints no command text without `--show`. | [docs/work.md](docs/work.md) |
| `ah land-results files\|unaccounted\|steps\|failed\|unfinished <log>` | Prints the attributable failed files, the unaccounted steps, one line per failed step, the failed files of every failed step, or the unfinished files of every failed step, from the `verify: failures <json>` record in a gate log, for `lw-land`. `steps` exits 3 for a log with no valid record. | [docs/hooks.md](docs/hooks.md) |
| `ah land-devbox runner-steps\|flaky <since> <gate command> [<log>]` | Reads the devbox record of the gate that started at `<since>`, for `lw-land`: whether every failed step of the log is a runner step with `retry=1`, or the flaky files of the run. Exits 3 for a gate with no devbox record and for a client with no `flaky` command. | [docs/hooks.md](docs/hooks.md) |

The hooks, the rules and the git hooks are in [docs/hooks.md](docs/hooks.md).

## Layout

| Path | Holds |
|---|---|
| `bin/ah` | The launcher. It puts `src/` on the import path. |
| `src/agent_harness/` | The engine: `cli.py`, `config.py` and one package per area. |
| `vendor/<name>/<version>/` | The vendored wheels and their `SHA256SUMS`. `bin/ah` puts each wheel on the import path. |
| `harness.toml` | The manifest of the hooks, rules, skills, git hooks and tools. |
| `hooks/`, `skills/`, `rules/`, `githooks/`, `codex/` | The installed content and the Codex hook adapter. |
| `docs/` | One document per area. |
| `tests/unit/`, `tests/integration/` | The tests. |

## Vendored packages

The spec renderer parses Markdown with markdown-it-py. The package carries the wheels, so a
project install needs no pip step and runs on any system Python 3.11 or newer.

| Wheel | Holds | Licence |
|---|---|---|
| `vendor/markdown-it-py/4.3.0/markdown_it_py-4.3.0-py3-none-any.whl` | markdown-it-py, the Python port of the markdown-it parser (https://github.com/executablebooks/markdown-it-py). | MIT. The wheel holds its `LICENSE` and the `LICENSE.markdown-it` of the original parser. |
| `vendor/mdurl/0.1.2/mdurl-0.1.2-py3-none-any.whl` | mdurl, the URL utilities that markdown-it-py imports (https://github.com/executablebooks/mdurl). | MIT. The wheel holds its `LICENSE`. |

- Each version folder holds a `SHA256SUMS` file in `sha256sum` format.
- `bin/ah` puts each wheel on the import path, and Python imports from a wheel as from a zip.
- `ah install` copies `vendor/` with the engine, in a project install and in a global install.
- `ah selftest` checks each wheel of the installed `vendor/` against its `SHA256SUMS`, in the case
  `vendor`. A changed byte fails it.
- A release of the harness moves a wheel version with its `SHA256SUMS`. The wheels get no update
  by themselves.

## Continuous integration

`.github/workflows/checks.yml` runs on each pull request and on each push to `main`. Its token only
reads the repository, and each action and tool version is a pin.

| Job | Runs |
|---|---|
| `tests` | The unit and integration tests, on Python 3.11. The browser tests stay out. |
| `static` | `ruff check`, `mypy --strict` on `src/` and `hooks/`, `ah lint` on the docs, rules, skills and comments, then `ah selftest --no-git-config` in an empty repository with a fresh install. |

## Browser tests

`tests/integration/spec/browser/` opens a rendered spec page in Chromium over `file://` with
Python Playwright. The tests click the copy buttons, the code group tabs and the locale switches,
read the clipboard and the device `iframe` elements, and check the page without JavaScript, in
print and on the network. Playwright is a test-only dependency: without it the import fails.
The `norecursedirs` list of `pyproject.toml` names `browser`, so a plain `pytest tests` run
collects none of these tests. They run only by their path, with Playwright and its Chromium.
Run them on devbox from the repository root:

```bash
devbox run -- sh -c 'uvx --python 3.11 --from playwright playwright install chromium >/dev/null && env PYTHONPATH=src uvx --python 3.11 --with pytest-xdist --with playwright pytest -q -p no:cacheprovider --import-mode=importlib tests/integration/spec/browser'
```

## Changes in 0.10.1

A landing that removes its worktree no longer ends with a false exit 1, and it refuses a commit with
an attribution trailer.

| Change | Keys and commands | Details |
|---|---|---|
| The folder of a landing | `LAND_FOLDER_WAIT` (600 seconds). With `removeWorktree = true`, a landing that starts from inside its worktree deletes the branch at once and the folder 10 minutes later. The shell keeps its folder, so it does not fail with `getcwd` and exit 1. A folder with a new commit, a branch or a change by then stays. The line `land: exit 0` is gone. | [docs/hooks.md](docs/hooks.md) |
| Attribution trailers | No key. While the `commit-msg-strip` hook is on, a landing stops at exit 5 when a commit of the branch carries an attribution trailer, and names the commit. A project that disables the hook skips the check. | [docs/hooks.md](docs/hooks.md) |

always-loaded rules: +103 bytes against v0.10.0

## Changes in 0.10.0

The guards refuse only a real risk. A read passes, and a command that would lose work is refused.

| Change | Keys and commands | Details |
|---|---|---|
| Git reads | No key. `workspace-guard` passes a git command that only reads, in any shell form and in any folder. It judges each git call by itself, so another step no longer refuses the command. A git change behind `timeout`, `time`, `nice`, `nohup` or `command` follows the rules of the plain change. | [docs/hooks.md](docs/hooks.md) |
| File patterns | No key. `bash-read-guard` expands a general pattern such as `*` on disk and refuses it only when it matches a credential file. The message names that file. A pattern in program text counts only when it names a credential family, and a property such as `field.key` there is no key file. | [docs/hooks.md](docs/hooks.md) |
| Worktree removal | `ah worktree remove` removes a worktree that holds only untracked or ignored files. It refused one with untracked files before. | [docs/work.md](docs/work.md) |
| Refusal counts | `ah refusals [--since <days>] [--replay] [--show]` counts the refused Bash calls per hook, and tries the refused commands on the installed guards again. | [docs/work.md](docs/work.md) |
| Gate files | `harness.land.gateFiles`. A landing prints `land: gate file changed: <path>` for each file that decides what passes, and goes on. | [docs/hooks.md](docs/hooks.md) |
| The app check | `harness.verifySkill` names the skill that checks the running app, by default none. `lw-goal-spec` runs it for a row that a user sees, and `lw-spec-audit` asks for its report. | [docs/hooks.md](docs/hooks.md) |
| Prompt flags | `-u` asks for the most reasoning. Hook text does not raise the effort level, so the agent tells the user to type `ultrathink` when the prompt lacks it. `-d` adds "Keep it simple. Answer in short." `-e` has no capital letters. A project that sets `harness.directives` keeps its own text. | [docs/hooks.md](docs/hooks.md) |
| The memory index | The `load-memory` hook runs at the session start only, not before each tool call. | [docs/hooks.md](docs/hooks.md) |
| Shorter rules and skills | `ah lint --words` prints the banned words, which left the `anti-slop` rule. `lw-spec-write` and `lw-goal-spec` keep their tables in files beside `SKILL.md`. | [docs/install.md](docs/install.md) |
| CI | A workflow runs the tests and the checks of this repository. | this file |
| The landing | The land command reads the devbox record. It does not run a gate again that already retried its failed files, and it names the flaky files of a green gate. | [docs/hooks.md](docs/hooks.md) |
| Local runs | `local-run-guard` refuses a dispatch command with `--local` or `--direct`, because both run the tests on this machine. A command that only prints its plan passes. | [docs/hooks.md](docs/hooks.md) |

Each new stop, for every consumer after its next sync:

| Command | Now |
|---|---|
| `git reset --hard`, `git checkout -f`, `git switch --discard-changes` | Refused when a tracked file has a change that no commit holds. |
| `git worktree remove --force`, `ah worktree remove` | Refused when a tracked file of the worktree has a change that no commit holds, or its detached HEAD holds a commit that no ref holds. A submodule of the worktree counts too: a changed tracked file, or a commit that none of its remote-tracking refs holds. |
| `ah worktree remove` | Refused when another live session owns the worktree. |
| `git branch -D` | Refused when the branch holds a commit that no other branch, tag or remote branch holds. A ref that an earlier step of the command deletes does not count. |
| `gh repo delete` | Asks the user first. In `claude -p` and in Codex it is refused. |
| A read of `~/.config/gh/hosts.yml`, `~/.aws/credentials` or `~/.npmrc` | Refused, as a read of any credential file. |
| `cat *.txt`, `cat sessions/*.json` | Refused when a match is a credential file, or a link to one. |
| `while read f; do cat "$f"; done < <(find . -type f)`, `sh -c 'find . -type f \| xargs cat'` | Refused when the listing gives a credential file. So is a listing behind `timeout`, `nice`, `time`, `sudo`, `env` or `command`, in a group or a loop, into `parallel`, and with `fd -x`. |
| A listing of more than 20,000 entries that feeds a reader | Refused, with a request for a narrower path. |
| `cat > x.sh <<'EOF'` with a body such as `cat *.pem` | Refused. A pattern in a heredoc body counts when it names a credential family. |
| `git grep -h . -- '*'` and a general pathspec of `git diff`, `show`, `log` and `archive` | Refused when it picks a tracked credential file. |

always-loaded rules: -145 bytes against v0.9.4

## Changes in 0.9.4

An env master can name a numbered key family once.

| Change | Keys and commands | Details |
|---|---|---|
| Key families | A master line such as `CLOUDFLARE_API_TOKEN_<n>=` names the members `CLOUDFLARE_API_TOKEN_1`, `CLOUDFLARE_API_TOKEN_2` and up. `ah env layout` takes a member as a key of the family's block, sorted by number and then by family order. A live file that holds the family line is an L3 finding. `layout --fix`, `set`, `copy` and `move` place a member in its family block. `status` and `check` count it as a master key. | [docs/env.md](docs/env.md) |

always-loaded rules: +0 bytes against v0.9.3

## Changes in 0.9.3

The deploy status reads its sources at the same time.

| Change | Keys and commands | Details |
|---|---|---|
| Parallel reads | `ah deploy-status` reads the CI runs of each workflow, the `runsCommand` output and the serving targets at once, and keeps the order of its report. An error of the repository check still comes first. | [docs/deploy.md](docs/deploy.md) |

always-loaded rules: +0 bytes against v0.9.2

## Changes in 0.9.2

The header of a spec page keeps its lists and images out of the standfirst, and fits the width.

| Change | Keys and commands | Details |
|---|---|---|
| Header blocks | `ah spec render` starts the body at the first list item, image, table, quote or fence above the first `##`. A deliverables list renders as a list, and a board above the first section takes the body width, so the page has no horizontal scroll. An image inline in the standfirst gets `max-width:100%`. | [docs/spec.md](docs/spec.md) |
| Long status chip | A long `superseded-by` status wraps inside its chip. It pushed the page into a horizontal scroll before. | [docs/spec.md](docs/spec.md) |

always-loaded rules: +0 bytes against v0.9.1

## Changes in 0.9.1

The deploy status names how far a deploy step got, and a landing that removes its worktree names
its own exit.

| Change | Keys and commands | Details |
|---|---|---|
| Deploy milestones | A run record step can hold a `title` and its latest milestone (`progress`). `ah deploy-status` prints "running at <step> (<title>): <milestone>", a lost run names its milestone before the heartbeat, and a failed run prints "failed at <step> after \"<milestone>\": <error>". A record without these fields prints as before. | [docs/deploy.md](docs/deploy.md) |
| Landing exit | With `removeWorktree = true`, the land command prints `land: exit 0` under `continue in <checkout>`. A shell that sat in the removed worktree fails its next command with exit 1 after a landing that exited 0; the skill starts the landing in a subshell from the base checkout. | [docs/hooks.md](docs/hooks.md) |

always-loaded rules: +0 bytes against v0.9.0

## Changes in 0.9.0

The spec renderer reads standard CommonMark with a dialect of blocks and marks, and the deploy
status reads the run store of a project, so a workstation deploy prints while it runs.

| Change | Keys and commands | Details |
|---|---|---|
| CommonMark specs | `ah spec render` parses a spec as CommonMark with the vendored `markdown-it-py` and `mdurl` wheels. A dialect adds blocks (`telegram`, `device`, grouped code tabs), inline marks and lexers, and a project can add its own extensions. An older spec renders through the frozen parser of 0.8.4, which 0.11.0 removes. | [docs/spec.md](docs/spec.md) |
| Deploy run store | `[deploy] runsCommand` names a command that prints the run records of the project as JSON (`lw deploy runs --json`). A record merges into the GitHub run of its CI run id, and a record with no CI run prints as a workstation deploy with its host. A running record prints "running at <step>", and a record with an old heartbeat prints "lost at <step>". | [docs/deploy.md](docs/deploy.md) |

always-loaded rules: +0 bytes against v0.8.4

## Changes in 0.8.4

A goal no longer loops on a stale audit when another session lands. Two Stop hooks no longer act on
the work of another session, or on a product name that looks like a row ID.

| Change | Keys and commands | Details |
|---|---|---|
| Audit carry | Each done audit row records `paths` (files and line ranges) at its `read` commit. A base move that touches no cited line keeps the audit fresh. A move that touches rows gives the verdict `rows-touched` for those rows only. A spec commit, a move above `specs.carryMaxCommits` (default 500) or an unknown read commit still gives `stale-audit`. | [docs/spec.md](docs/spec.md) |
| Partial audit pass | `ah spec audit record --read <commit>` stores the commit the reviewer read, and `--update <ids>` replaces only those rows. `ah spec audit digest --rows <ids>` prints those rows and what touched each one. `ah spec audit table` and `ah spec goal status` show the carry. | [skills/lw-spec-audit/SKILL.md](skills/lw-spec-audit/SKILL.md) |
| Spec render at Stop | `render-spec` renders at Stop only the changed specs that a tool call of the session or of its subagents named. A half-written spec of another session wakes no session. | [docs/spec.md](docs/spec.md) |
| Row IDs in a reply | With a Claude Code transcript, `reply-row-ids` flags only the row IDs of the specs the session named, less the tokens the session writes as product names. | [docs/hooks.md](docs/hooks.md) |

always-loaded rules: +0 bytes against v0.8.3

## Changes in 0.8.3

A red landing reruns the gate on the same merged tree before it merges a moved base, so a gate
that carries its passed steps runs only the failed ones. A failure that passes that rerun lands
and goes to a flaky log.

| Change | Keys and commands | Details |
|---|---|---|
| Same-tree rerun | A red gate whose log holds a `verify: failures` record runs once more on the same tree, with no new merge. The rerun counts as one attempt of `LAND_ATTEMPTS`. Red again: the landing merges a moved base, or exits 2. | [skills/lw-land/SKILL.md](skills/lw-land/SKILL.md) |
| Flaky log | Green on the rerun: the landing prints `flaky: <file>` for each failed file of the first record and appends it with the time and the commit to `land-gates/flaky.log` in the common git dir. | [docs/hooks.md](docs/hooks.md) |
| Rerun line | On exit 2 the landing prints `devbox probe --record <files>` for the failed files, and the gate command for unfinished files. `ah land-results` accepts the `unfinishedFiles` key and gains the `failed` and `unfinished` modes. | [docs/hooks.md](docs/hooks.md) |

always-loaded rules: +0 bytes against v0.8.2

## Changes in 0.8.2

The env layout check accepts key comments in the example file of a pair, such as
`.env.ci.example`, as the master accepts them. A plain file still holds no comment line.

| Change | Keys and commands | Details |
|---|---|---|
| Key comments in a pair example | `ah env layout` passes one comment line directly above a key in the `.example` of a pair. A comment line anywhere else in that file is L6. A comment line in a plain file, such as `.env.ci`, is still L3. | [docs/env.md](docs/env.md) |

always-loaded rules: +0 bytes against v0.8.1

## Changes in 0.8.1

The `goal-spec` Stop hook loops while a goal makes progress, and parks a goal that cannot finish.
A goal that could not finish, such as one with a deploy row, held every later turn of its session.
A project that sets no key sees the new budget at its next goal.

| Change | Keys and commands | Details |
|---|---|---|
| Progress means fewer waiting rows | The waiting set is the open rows, the blocked rows, the open rows above the goal level and the open Codex findings. Commits of other sessions and a moved base branch are no progress. | [skills/lw-goal-spec/SKILL.md](skills/lw-goal-spec/SKILL.md) |
| A budget per waiting set | 8 work holds per set. A stop with no tool call since the last hold ends the budget with one report hold. A verdict that names only the next step, such as `stale-audit`, spends a budget of its own. | [skills/lw-goal-spec/SKILL.md](skills/lw-goal-spec/SKILL.md) |
| Parked goals | A goal parks as `no-progress`, `waits-on-operator`, `hold-cap` (30 holds) or `idle` (48 hours with no progress). A parked goal holds no turn, and wakes on fewer waiting rows or a new `ah spec goal start`. An old `stuck` goal reads as parked. | [docs/spec.md](docs/spec.md) |
| Rows above the goal level | An open row whose Done means level ranks above the goal level waits on the operator, as a blocked row does. | [skills/lw-goal-spec/SKILL.md](skills/lw-goal-spec/SKILL.md) |
| Stale audits | A stale audit with waiting rows is judged by its rows. `stale-audit` holds only when no row waits. | [docs/hooks.md](docs/hooks.md) |
| Status | `ah spec goal status` prints the parked reason, the holds on the current waiting set, the holds in total and the last progress. `ah work-status` shows parked goals with their reason. | [docs/spec.md](docs/spec.md) |

always-loaded rules: +0 bytes against v0.8.0

## Changes in 0.8.0

Six requests from a consumer project. A project that sets none of the new keys sees one change:
the size line of the always-loaded rules after an install also prints the change since the last
install.

| Change | Keys and commands | Details |
|---|---|---|
| CI on a fresh clone | `ah selftest --no-git-config` skips the two git settings and the global-hooks runs, as `ah check --no-git-config` does. | [docs/install.md](docs/install.md) |
| An `http` deploy target with env keys and a health field | `url` may hold `${KEY}`, filled from the process env, else from `envFile`. `healthField` must read `true`. `value = "commit"` prints the version of a commit sha. Output shows the `url` template only. | [docs/deploy.md](docs/deploy.md) |
| Board pictures | `image`, `crop` and `blurred` take picture bytes, embedded or linked as `<sha256>.<ext>`. `align="top"` keeps the top of a cropped picture. `blurred()` draws a blurred picture in a box. | [skills/lw-spec-mockup/SKILL.md](skills/lw-spec-mockup/SKILL.md) |
| Row IDs in a reply | `reply-row-ids` passes an ID right after "such as", "for example", "e.g." or "like", and holds a turn only once for the same flagged tokens. With a Claude Code transcript it flags only the row IDs of the specs the session named, less the tokens the session writes as product names. | [docs/hooks.md](docs/hooks.md) |
| Rule size change | `ah rules --diff <ref>` prints the byte change of each always-loaded rule against a git ref, and the total line of a release note. The lockfile keeps `alwaysLoaded`, and the install size line adds `(+N since the last install)`. | [docs/install.md](docs/install.md) |
| Legacy hook paths | `[harness.legacyHooks]` writes a shim at each old project hook path that runs a harness hook or nothing. `ah check` names a path that no settings file uses. | [docs/install.md](docs/install.md) |

always-loaded rules: +0 bytes against v0.7.0

## Changes in 0.7.0

A spec folder can sit in a nested git repository inside the project checkout, such as private
notes at `private/specs`. A project whose spec folders are plain folders of its repository sees
no change, except one new finding of `spec check`.

| Change | Keys and commands | Details |
|---|---|---|
| Spec commands in a nested repository | `specs.dirs`. `spec check`, `census`, `restate` and `repoint` run git in the repository that holds the spec file. Spec commits go to that repository, on its own branch, with no worktree. | [docs/spec.md](docs/spec.md) |
| A spec folder with no folder on disk | `spec check` and `spec census` print `no spec folder on disk: <folder>` and do not fail. A public clone without the notes repository gets this line. | [docs/spec.md](docs/spec.md) |
| An empty spec folder | `spec check` reports a spec folder on disk that holds no document. | [docs/spec.md](docs/spec.md) |
| A refused archive move | `spec restate --archive` runs a dry run of `git mv` first. A refused move leaves the file as it was. | [docs/spec.md](docs/spec.md) |
| A link in each new worktree | `ah worktree add` links the top folder of a nested spec repository into the worktree at the same path. | [docs/spec.md](docs/spec.md) |
| Git in a listed nested repository | `harness.workspace.repos` can list a nested repository, such as `"private"`. `workspace-guard` then lets git run there, also through the link of a worktree. | [docs/hooks.md](docs/hooks.md) |
| Renders and audits | `render-spec` renders a nested spec with the project config. `spec audit record` saves the commit of the nested repository, and a newer commit of the spec makes the audit stale. | [docs/spec.md](docs/spec.md) |
| The comment budget | The comment budget and the spec-reference check of `ah lint` skip every spec folder. | [docs/hooks.md](docs/hooks.md) |

## Changes in 0.6.1

This release adds one hook, on by default. No command or key differs from 0.6.0.

| Change | Keys and commands | Details |
|---|---|---|
| Row IDs in a reply, checked | No key. The `reply-row-ids` hook reads the reply that ends a turn. It holds the turn once when a row ID such as `R4` has no words before it, or when a table cell says "same" or "see above". The agent then sends the reply again with the words. List the hook in `harness.disable` to turn it off. | [docs/hooks.md](docs/hooks.md) |

## Changes in 0.6.0

This release has eight changes. Each default keeps the behavior of 0.5.3, except the two below
the table.

| Change | Keys and commands | Details |
|---|---|---|
| The word git in a substitution | No key. A substitution that holds `github` or `.github` is no git command for `workspace-guard`. Since 0.10.0, the guard judges each git call in a substitution by itself. | [docs/hooks.md](docs/hooks.md) |
| Git reads in a peer worktree | No key. `workspace-guard` lets `git rev-list`, `name-rev`, `count-objects`, `ls-remote` and a tag listing (`git tag`, `-l`, `--list`) run against a checkout of another session. A tag write stays refused. Since 0.10.0, each git read runs in any folder. | [docs/hooks.md](docs/hooks.md) |
| Star operators of inline Python | No key. `bash-read-guard` reads `*` and `**` of a `python3 -c` program and of a heredoc body of `python3 -` as operators and not as a glob. 0.10.0 does so for each program text. | [docs/hooks.md](docs/hooks.md) |
| A retired hook script | No key. `ah install` keeps a no-op at the path of a hook script that it no longer holds and that a hook file still named. The lockfile table `retired` records it, and the release line after the next removes it. | [docs/install.md](docs/install.md) |
| The check on a fresh clone | `ah check --no-git-config` skips the tests of `core.hooksPath` and `harness.globalHooks`, for CI. | [docs/install.md](docs/install.md) |
| More config files in the comment budget | A pattern of `comments.overrides` or `comments.include` puts a TOML file, a Caddyfile or an ignore file such as `.gitignore` in the budget. | [docs/hooks.md](docs/hooks.md) |
| History in a comment | `lint.historyPatterns`. `ah lint --changed` and `ah lint --refs` report a phrase such as "this used to be a map" or "added in 0.4.1" in a code comment as `history`. | [docs/install.md](docs/install.md) |
| Board pictures and gradients | No key. `image`, `crop` and `screenshot` of `boards.py` take `link=True`, which writes a link to the file in place of its data. `gradient` takes the start corner `x1` and `y1`. | [docs/spec.md](docs/spec.md) |

Two behaviors differ from 0.5.3:

- `ah install` no longer removes a retired hook script at once. It leaves a no-op there.
- `ah lint --changed` exits 1 on a history phrase in a new comment line. Set a name of
  `lint.historyPatterns` to `""` to turn that pattern off.

## Changes in 0.5.3

This release has one fix, and no config changes.

| Change | Keys and commands | Details |
|---|---|---|
| PEM key in a declared file | No key. `ah env set` writes a PEM key into a file with declared keys. It takes the key as lines or already folded, and folds it onto one line. Before, it refused every multi-line value there. | [docs/env.md](docs/env.md) |

## Changes in 0.5.2

This release changes one rule, and no command or key differs from 0.5.1.

| Change | Keys and commands | Details |
|---|---|---|
| Row IDs in a reply | No key. The report rule says that a row ID such as `R4` never stands alone in a message to the user: the same sentence or table cell says what the row is. A table cell never says "same" and never points at another row by its ID alone. | [rules/operator-report.md](rules/operator-report.md) |

## Changes in 0.5.1

This release has one fix, and no config changes.

| Change | Keys and commands | Details |
|---|---|---|
| Renames on a large branch | No key. `ah comments` and the `comment-budget` hook pass `-l0` to the rename search. Over `diff.renameLimit`, git found exact renames only, and each moved file with an edit got the caps of a new file. | [docs/hooks.md](docs/hooks.md) |

## Changes in 0.5.0

This release adds one store kind. A config with one of the eight other kinds needs no change.

| Change | Keys and commands | Details |
|---|---|---|
| The command store | `[env.store] kind = "command"` with `push`, `pull` and `whole`. `ah env push`, `pull` and `diff --store` run the two commands of the project, with the values as one JSON object on standard input and standard output. A store with no `pull` is push only. | [docs/env.md](docs/env.md) |
| The read guards and the command store | No key. `deny-env-reads` and `bash-read-guard` answer a push, a pull and a store diff of a command store as they answer `ah env run` on the live file of the store. The answers for the other kinds do not change. | [docs/hooks.md](docs/hooks.md) |

## Changes in 0.4.3

This release has one change, and no behavior differs from 0.4.2.

| Change | Keys and commands | Details |
|---|---|---|
| Lab experiment links | No key. A test proves that `ah spec repoint --apply` rewrites the `spec` field of a `lab/<slug>/meta.json`, and the `lw-spec-reconcile` skill says so. | [skills/lw-spec-reconcile/SKILL.md](skills/lw-spec-reconcile/SKILL.md) |

## Changes in 0.4.2

This release has one change, and no behavior differs from 0.4.1.

| Change | Keys and commands | Details |
|---|---|---|
| A shorter module docstring | No key. The module docstring of `hooks/local-run-guard.py` has 12 lines at most, so `ah comments` passes on the package itself. | [docs/hooks.md](docs/hooks.md) |

## Changes in 0.4.1

This release has thirteen changes. Each default keeps the behavior of 0.4.0.

| Change | Keys and commands | Details |
|---|---|---|
| A value on standard input | No key. The env guards clear the value of `ah env set <KEY> <file> --stdin <<'EOF'`, a quoted heredoc on the env command. The `secrets` rule and the `lw-env` skill name this form. | [docs/hooks.md](docs/hooks.md) |
| A heredoc body that is text | No key. The glob scan of `bash-read-guard` skips the quoted body of `git commit -F -` anywhere in a command. From 0.10.0, only a pattern that names a credential family counts in any other body that no shell runs. The literal name scan still reads each body. | [docs/hooks.md](docs/hooks.md) |
| A new worktree of a listed repository | No key. `workspace-guard` reads the missing folder `<main checkout>/.claude/worktrees/<name>` of a repository of `harness.workspace.repos` as that repository, so one command can add a worktree and run git in it. | [docs/hooks.md](docs/hooks.md) |
| The skills of the `AGENTS.md` block | `harness.agentsSkills = "harness"` lists only the skills of the manifests. The default `all` also lists the project skills. | [docs/install.md](docs/install.md) |
| A removed hook script | No key. `ah install` prints one warning line when it removes a hook script that a running agent session still calls. | [docs/install.md](docs/install.md) |
| The texts of a spec page | `specs.wordmark` and `specs.footer` replace the mark above the contents list and the footer note. | [docs/spec.md](docs/spec.md) |
| More board pieces | No key. `boards.py` of `lw-spec-mockup` has `tabbar`, `link` and `tokens(sets=)`, and `embed_font` reads `.woff`, `.ttf` and `.otf` files too. | [docs/spec.md](docs/spec.md) |
| A project board library | `specs.mockupLibrary` names a project folder that a board script imports from. | [docs/spec.md](docs/spec.md) |
| The worktree sweep | `[branches.autoApply] staleHours` above 0 turns it on, and `everyMinutes` spaces the sweeps. The new `worktree-sweep` hook starts it. It removes a merged and clean worktree that no live session owns, and the branch of that worktree. | [docs/work.md](docs/work.md) |
| A landing that removes its worktree | `harness.land.removeWorktree = true` removes the clean branch worktree and the landed branch as the last step of a landing. | [docs/hooks.md](docs/hooks.md) |
| The certificate bundle of a package | No key. `ah branch-audit` reads an ignored `cacert.pem` as `cache`. Every other `.pem` file stays a `credential`. | [docs/work.md](docs/work.md) |
| Env keys from a command | `env.declarationsCommand` is a shell command that prints one key name per line. `ah env check` and `ah env where` take each name as a declared key. | [docs/env.md](docs/env.md) |
| The comment budget of config files | A pattern of `comments.overrides` or `comments.include` puts a YAML file, a Dockerfile or an env template in the budget. `comments.headBlock` caps the block that opens a file. | [docs/hooks.md](docs/hooks.md) |

Six behaviors differ from 0.4.0:

- The two env guards and `bash-read-guard` pass the three command forms of the first two rows,
  and `workspace-guard` passes git in the new worktree folder of the third row. Each one was
  refused before.
- An upgrade adds the `worktree-sweep` hook to `.claude/settings.json` and `.codex/hooks.json`.
  The hook does nothing while `branches.autoApply.staleHours` is 0.
- `ah install` can print the warning line for a removed hook script.
- `ah branch-audit` gives a worktree whose only ignored credential file is a `cacert.pem` the
  verdict of its other files. Before, that file was a `credential` row.
- `tokens()` of `boards.py` raises `ValueError` for a `theme` other than `light`, `dark` or a
  name of `sets`. Before, it gave the light values. `embed_font` raises for a file that is no
  `.woff2`, `.woff`, `.ttf` or `.otf`.
- The `lw-env` skill tells an agent to give a value in the quoted heredoc, not with `--value`.

## Changes in 0.4.0

Code comments stop pointing at specs. The spec points at the code.

| Change | Keys | Details |
|---|---|---|
| `ah lint --changed` reports each spec reference in a comment or a Python docstring on the lines new since the base branch: row and decision IDs, spec sections, dates and "ported from". `ah lint --refs <path>` sweeps every line. A comment `lw-gap <ID>: <removal condition>` passes. | `lint.commentPatterns`, `lint.commentExclude` | [docs/install.md](docs/install.md) |
| `ah lint` reads Python docstrings, through `ast`, and Python comments through `tokenize`. | none | [docs/install.md](docs/install.md) |
| The comment budget caps a Python module docstring at `maxBlock` (12) lines, in a new file and an old one. | `comments.maxBlock` | [docs/hooks.md](docs/hooks.md) |
| The rule `code-limits` no longer allows a spec row in a comment. The skills `lw-spec-write` and `lw-goal-spec` never ask for an ID in a code comment. | none | [rules/code-limits.md](rules/code-limits.md) |

Two defaults differ from 0.3.3. Set the keys to keep the old behavior:

- `specs.dirs` is `["docs/specs"]`. A project with plans in `docs/superpowers/plans` adds that folder.
- `ah comments` and the `comment-budget` hook report a module docstring over 12 lines in an old file.
  Shorten it, or raise `comments.maxBlock` for that path in `comments.overrides`.

## Changes in 0.3.3

Two env lists move into the config. The examples and fixtures use an invented app.

| Change | Keys | Details |
|---|---|---|
| The files that always take their own `.example` as master | `env.paired`, default `[".env.ci"]` | [docs/env.md](docs/env.md) |
| The values that `ah env push` reads as no value for a declared secret | `env.placeholders`, default `["changeme", "xxx"]` | [docs/env.md](docs/env.md) |

Two defaults differ from 0.3.2. Set the keys to keep the old behavior:

- `.env.seed` and `.env.exp` no longer pair by default. Add them to `env.paired`.
- `tobemodified` is no longer a placeholder by default. Add it to `env.placeholders`.

## Changes in 0.3.2

`local-run-guard` refuses only a runner whose folder is in its own project. No key changes.

| Command, from a session in the project | 0.3.1 | 0.3.2 |
|---|---|---|
| `cd ../other-repo && pytest` | refused | passes |
| `npm --prefix ../other-repo test` | refused | passes |
| `uv --directory . run pytest` | passes | refused |
| `npx --prefix . vitest` | passes | refused |

A `cd` or `pushd` moves the folder for the commands after it. So does a folder option:
`--prefix`, `--directory`, `--project`, `--dir`, `--cwd` or `-C`. A linked worktree counts as
its main checkout. A folder that the hook cannot know, such as `cd "$DIR"`, counts as the
project, so the hook still refuses there. Details: [docs/hooks.md](docs/hooks.md).

## Changes in 0.3.1

This release has five changes. Each default keeps the behavior of 0.3.0.

| Change | Keys and commands | Details |
|---|---|---|
| The comment budget at the end of a turn | No key. With the `comment-budget` hook on, the Stop event measures each file that changed since the base, also a file that a shell command wrote. A finding holds the turn once. | [docs/hooks.md](docs/hooks.md) |
| Pictures that a board links | No key. `ah spec render` writes each file that a board links into the board of the page as a `data:` URI. A link that it cannot write prints a warning, and `ah spec render --strict` refuses it. | [docs/spec.md](docs/spec.md) |
| The commit of a spec | `specs.commit = "auto"` lets the `lw-spec-write` skill commit a spec with no question. The default `ask` asks first. | [docs/spec.md](docs/spec.md) |
| An install from the installed copy | `python3 .claude/agent-harness/bin/ah install --project` installs again with no source package. The project copy now also holds `rules/`, `skills/` and `githooks/`. | [docs/install.md](docs/install.md) |
| A green gate line with a part that changes | `harness.land.greenPattern` is an extended regular expression that one line of the gate log must match. | [docs/hooks.md](docs/hooks.md) |

Two behaviors differ from 0.3.0:

- A project with the `comment-budget` hook on can get one hold at the end of a turn, for the
  findings of the files that changed since the base.
- `.claude/agent-harness/` and its `lock.json` hold three more folders: `rules/`, `skills/` and
  `githooks/`. An upgrade writes them once.

## Changes in 0.3.0

This release closes six gaps. Each one has a config key, and
each default keeps the behavior of 0.2.11.

| Gap | Keys and commands | Details |
|---|---|---|
| The cost of the land gate | `[harness.land.gates]` names more gate modes, `harness.land.defaultGate` picks the mode of a landing, and `LAND_GATE=<mode>` picks it for one landing. | [docs/hooks.md](docs/hooks.md) |
| The report of a red gate | The land command prints the failed steps of the `verify: failures` record, then the output of `harness.land.explainCommand`. | [docs/hooks.md](docs/hooks.md) |
| A spec image with no file | `specs.missingAssets = "placeholder"` renders a box and a warning. `ah spec render --strict` refuses the page. | [docs/spec.md](docs/spec.md) |
| An env file with no secret | `harness.plainEnvFiles` lists exact file names that an agent may read. | [docs/hooks.md](docs/hooks.md) |
| Global git hooks | `harness.githooks.global = "skip"` stops the dispatcher from running them. The selftest case `global-hooks` checks both values. | [docs/hooks.md](docs/hooks.md) |
| The size of the rules | `ah rules`, `ah check` and `ah install` print the always-loaded size. `harness.rules.maxChars` caps it, and `[harness.rules.paths]` scopes a rule. | [docs/install.md](docs/install.md) |

An entry of `harness.plainEnvFiles` is one exact file name. `ah install --project` and
`ah check` fail for an entry with `*` or `?`, and for an entry that a pattern of `guardedFiles`
or `secretFiles` matches. `ah selftest` skips a deny fixture that names a plain env file of the
project, and prints one `SKIP` line for it.

A manifest rule has the new optional key `agentsCovers`: the text of the Covers column of the
`AGENTS.md` block, in place of the `paths` of the rule.

After a landing, the land command prints each warning of the page render as
`land: page: warning: ...`, so a placeholder image shows in the landing.

Three behaviors differ from 0.2.11:

- A landing with `LAND_GATE=0` leaves no green gate mark, also when the base moves during the
  landing.
- The `codex` rule has `paths`, so Claude Code loads it only for `AGENTS.md` and `.codex/**`.
  The `AGENTS.md` block still says `every file` for it. An upgrade writes
  `.claude/rules/lw/codex.md` and the `AGENTS.md` block again once.
- The line for a tree with a green gate names the mode:
  `land: gate: already green on this tree (<tree id>) in mode <mode>, not running it again`.

## Changes in 0.2.11

An entry of `harness.workspace.repos` is relative to the main checkout of the project, such as
`../client` or `../*`. Every worktree reads it from the main checkout, so every worktree gets the
same answer. The new default is `../*`: every sibling repository of the project, at any depth. A
repository inside another checkout below the fixed part still does not match. An absolute or
`~/` entry still works. `ah install` and `ah check` print a warning line for it, because it names
a folder of one machine. Details: [docs/hooks.md](docs/hooks.md) and
[docs/install.md](docs/install.md).

The `push-to-checkout` git hook lands on a base checkout whose index already holds the pushed
commit. Before, it read that staged content as the work of a peer and refused every landing. Now
a file is the work of a peer only when it differs from HEAD and from the pushed commit. An index
entry staged to the pushed commit over a file that still holds HEAD goes back to HEAD first, so
the landing writes the file too. Details: [docs/hooks.md](docs/hooks.md).

## Changes in 0.2.10

`workspace-guard` lets git run in every repository that a pattern of `harness.workspace.repos`
matches. 0.2.11 changes the default of the key. An entry with `*`, `?` or `[` matches
the main checkout of a repository, but never a vendored clone or a submodule inside another
checkout. In a listed repository git may change the main checkout too. A `cd` or `-C` path may
start with `~/`.

`workspace-guard` also refuses a git change that a comment, a `case` pattern or a quoted heredoc
delimiter hides (since 0.10.0, a git read there passes), a fetch or pull into a local ref, a push or remote that names this repository,
`git reflog expire` and `delete`, and `ext::` URLs. `bash-read-guard` refuses a file name built
from a variable in a folder that holds a guarded file.

The project files of the harness stay in `.claude/`: the default of `harness.adapterDir` is
`.claude/adapters`, and `harness.manifests` defaults to `.claude/githooks/harness.toml` when that
file exists. Move a `harness/` folder there and drop the two keys. Details:
[docs/hooks.md](docs/hooks.md) and [docs/install.md](docs/install.md).

## Changes in 0.2.9

The env engine reads three more key types: `float`, `decimal` and `path`. Before, `ah env get`
refused an `env.toml` that declared one of them. Details:
[docs/env.md](docs/env.md).

The env guard judges the env command inside a plain wrapper, such as
`timeout 300 npx lw env check`, like the same command alone. Before, every wrapped env command
asked. Details: [docs/hooks.md](docs/hooks.md).

## Changes in 0.2.8

`ah worktree add` records the agent session that made a worktree, and `ah worktree claim <name>`
records it for a worktree that has no owner. `workspace-guard` lets that session change its own
worktree from any checkout. A peer worktree and the main checkout of the project stay refused. In
a repository of `harness.workspace.repos` the main checkout is open too. A hook of a
worktree install runs the main checkout's copy when
that install is newer, so an old branch never keeps old guards. `ah env` may write into the
folders of `[env] writeRoots`, by default the agent scratch folders. Details:
[docs/hooks.md](docs/hooks.md) and [docs/env.md](docs/env.md).

## Changes in 0.2.7

`workspace-guard` takes the main checkout of the repository as the project, so a session that
starts in a worktree can run git in every sibling worktree, where its agents work.
`harness.workspace.repos` lists other repositories where git may run, such as a client library
beside the project. Details: [docs/hooks.md](docs/hooks.md).

## Changes in 0.2.6

The env guards ask only when a value can reach the agent context. They read a command line step
by step, so the words of the env command in a quote, a commit message or a heredoc body are data.
A quiet env command passes in any line. `[env] publicKeys` lists config keys that `get --reveal`
shows without an ask, and the engine masks a public value that has a credential shape. `ah env
run` redacts the file values from the output of the command, so a run of an interpreter on a file
that is not held asks no more. `[env] runCommands` is no longer read. Details:
[docs/hooks.md](docs/hooks.md) and [docs/env.md](docs/env.md).

## Changes in 0.2.5

`ah work-status` reads the transcript records of the current Claude Code. A finish notification
in a queued attachment or a queue record now ends its agent, an agent whose own file ends its turn
counts as finished, and a peer message filed as a meta user record reaches the Peers section. A
peer message no longer takes the reply from the request before it, an interrupted request takes
the answer of the next message, and the body of an Edit or Write call names no spec. Details:
[docs/work.md](docs/work.md).

## Changes in 0.2.4

`[specs] keep` lists settled documents that stay in their active folder as a living reference.
`ah spec check` does not ask to archive them, and `lw-spec-reconcile` never moves them. The
spec-audit skill reports unknown amendments when no session history exists, and gives a missed
requirement the row ID M1, M2. The work-status skill lists a request that got an answer but no
action. The core principles add two rules: fix the failures your change causes, and start a new
subsystem or a contract change with a spec.

## Changes in 0.2.3

A bare `/lw-goal-spec` builds in a git worktree, and in Claude Code with an agent workflow. The
user does not need to ask for either. The `prompt-directives` hook takes a `/lw-goal-spec` or a
`/goal` after a quote mark or a backtick as a quote, and asks for nothing.

## Changes in 0.2.2

A skill folder in `.claude/skills/` that git ignores is no project skill. `ah install` gives it no
link in `.agents/skills/` and no line in `AGENTS.md`, so a local skill, such as a symlink that a
session hook writes, never reaches a tracked file. Details: [docs/install.md](docs/install.md).

## Changes in 0.2.1

0.2.1 merges the changes of 0.2.0 with the changes of 0.1.4 and 0.1.5. It adds no behavior of
its own.

| Release | Change | Details |
|---|---|---|
| 0.1.4 | A fenced code block or a blockquote indented under a list item renders inside that item. The long module docstrings of the hooks and the engine moved to the docs. | [docs/spec.md](docs/spec.md), [docs/hooks.md](docs/hooks.md) |
| 0.1.5 | Each deploy target has `timeout`, the seconds that one read may take. The default is 20. | [docs/deploy.md](docs/deploy.md) |
| 0.2.0 | The six changes below. | |

## Changes in 0.2.0

| Gap | Change | Details |
|---|---|---|
| G1 | A spec folder of kind `qa` holds QA reports with the statuses `untested` and `tested`. A QA report renders with its own badge and never moves to an archive. | [docs/spec.md](docs/spec.md) |
| G2 | `ah deploy-status` reads a workstation deploy with Kamal nodes from the existing `[deploy]` keys. The deploy document has a worked example. | [docs/deploy.md](docs/deploy.md) |
| G3 | The read guard checks a file listing whose names reach a reader. From 0.10.0, it refuses one only when it gives a credential file or holds more than 20,000 entries. The names reach a reader through a substitution, a pipe into `xargs`, `parallel` or a `while read` loop, or a `find -exec` action. Tests pin the harmless patterns that the guard passes: `jq` paths, parameter expansions, `--include` globs and bracket classes. | [docs/hooks.md](docs/hooks.md) |
| G4 | 0.1.2 keeps the project hook entries of `.claude/settings.json` and `.codex/hooks.json` after the harness entries, and runs git hooks through a dispatcher. 0.2.0 adds no second mechanism. The install builds both hook files before its first write, and a project git hook comes from a `[[githook]]` of a manifest that `harness.manifests` names. | [docs/install.md](docs/install.md) |
| G5 | The comment budget keeps the caps of the old path for a renamed file, measures Terraform files, and takes per-pattern caps in `comments.overrides` and a line length cap in `comments.maxLineLength`. | [docs/hooks.md](docs/hooks.md) |
| G6 | The new rule `core-principles` holds truth over optimism and asking before an uncertain change. `code-limits` adds error handling. | [docs/hooks.md](docs/hooks.md) |
