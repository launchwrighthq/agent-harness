# Hooks, rules and git hooks

The package ships its hooks, rules, git hooks and skills through `harness.toml`. `ah install`
copies them into a project, and `ah selftest` runs every hook fixture. This page gives each hook,
the config keys it reads, the manifest format and the limits of the guards.

## The hooks

| Hook | Events | What it does |
|---|---|---|
| `workspace-guard` | PreToolUse (Bash) | Refuses a git mutation of another session's checkout, `git stash`, whole-tree staging, a ref-only move, a reflog expiry, an `ext::` URL and every git command that is not a simple shape. |
| `deny-foreign-branch-moves` | PreToolUse (Bash) | Refuses a ref-only move of a branch that another worktree has checked out. |
| `worktree-path-guard` | PreToolUse (Bash) | Refuses `git worktree add` at a path other than `.claude/worktrees/<name>`. `ah worktree add <name>` makes a worktree there, so every guard lets it pass. |
| `deny-env-reads` | PreToolUse (Bash and the file tools) | Refuses any tool call that names a guarded credential file, and refuses every env file but a `.example` and a plain env file (`plainEnvFiles`) to the file tools. |
| `bash-read-guard` | PreToolUse (Bash) | Refuses a shell reader (`cat`, `grep`, `sed`, ...) of an env, key or credential file. A plain env file (`plainEnvFiles`) passes. |
| `env-drift` | SessionStart | Says when a local env file holds edits that a secret store has not received. |
| `worktree-sweep` | SessionStart, SessionEnd | Does nothing until `branches.autoApply.staleHours` is above 0. Then it starts the worktree sweep as a process of its own, at most once per `branches.autoApply.everyMinutes`. An error prints one line, and the hook exits 0. See [work.md](work.md). Codex runs it on SessionStart only. |
| `load-memory` | SessionStart, PreToolUse | Injects the memory index once per session, keyed on the session id. |
| `prompt-directives` | UserPromptSubmit | Turns prompt flags (`-u`, `-e`, `-d`) and an embedded `/lw-goal-spec` into added context. A command after a quote mark or a backtick is a quote and adds nothing. |
| `render-spec` | PostToolUse, Stop | Renders a changed spec to its HTML page (see `docs/spec.md`). |
| `goal-spec` | Stop | Holds a turn open until the saved spec audit shows zero open rows. A goal that cannot finish parks and holds no later turn: 8 work holds per set of waiting rows with no progress, a question to the operator, 30 holds, or 48 hours with no progress (see `docs/spec.md`). |
| `reply-row-ids` | Stop | Holds a turn once when its reply names a row ID such as `R4` with no words that say what the row is, or when a table cell points at another row. See "Row IDs in a reply". |
| `local-run-guard` | UserPromptSubmit, PreToolUse | Off by default. Keeps tests, lints and builds on a remote runner unless the user asks for a local run. It refuses only a runner whose folder is in its project: a `cd`, `pushd` or folder option (`--prefix`, `--directory`, `--project`, `--dir`, `--cwd`, `-C`) moves the folder, a linked worktree counts as its main checkout, and a folder it cannot know (`cd "$DIR"`) counts as the project. |
| `scratch-cap` | PreToolUse (Bash) | Off by default. Runs a scratchpad probe in a cgroup with a memory and CPU cap. Needs `systemd-run` and `jq`. |
| `comment-budget` | PreToolUse, PostToolUse (Write, Edit), Stop | Off by default. Refuses a write that makes a comment block longer than its cap, and reports the budget findings of the written file as added context. At the end of a turn, holds the turn once for the findings of the files that changed since the base. |

Every hook is Python 3.11 or a short bash script. `deny-foreign-branch-moves` and `scratch-cap`
need `jq`. No hook needs Node.

## How a hook runs

`ah install --project` copies `bin/`, `src/`, `hooks/`, `tools/`, `codex/`, `rules/`, `skills/`,
`githooks/` and `harness.toml` to `.claude/agent-harness/`. No client loads a file from
`rules/`, `skills/` and `githooks/` of the copy: they are the source of a later install
([install.md](install.md)). The client runs each hook through the launcher:

```bash
bash .claude/agent-harness/hooks/run.sh .claude/agent-harness/hooks/<script> <event>
```

`run.sh` takes the script from the checkout that the shell runs in when that checkout has a copy,
so a session in a worktree runs the worktree's hooks. Otherwise it takes the script from the
project that holds the launcher. It picks `python3` for a `.py` file and `bash` for a `.sh` file.
A missing interpreter or script exits 1 with a message, which the client shows as a hook error.

A Python hook puts the folder above its own `hooks/` folder, plus `src`, on `sys.path` and imports
`agent_harness.hookio`. The project of a hook is the checkout that holds the hook file. An
installed hook sits three levels below the project root. Neither the payload nor
`CLAUDE_PROJECT_DIR` can move it. A shell hook reads a config value with
`python3 ../bin/ah config get <key>`, run from its own folder, and only when it needs the value.

A worktree keeps the harness that its branch held when it was made. When a Python hook starts
from the install of a linked worktree and the main checkout's install records a newer version in
its `lock.json`, the hook runs the main checkout's copy of itself instead (`agent_harness.fresh`).
So a harness update reaches every session at once, and an old branch never runs old guards. The
main checkout comes from the worktree's `.git` file, with no git command. The hand-over sets
`AH_HOOK_FROM_MAIN`, so it happens at most once. A worktree made before 0.2.8 lacks this code:
merge the base branch into it once.

A guard prints a PreToolUse `deny` or `ask`, or prints nothing. An `allow` from a PreToolUse hook
would bypass the permission rules, so no guard prints one. Only an env engine step that can put
a value in the context gets an `ask` (see below). Nothing shows that Codex honors an `ask`, so
the Codex adapter turns it into a `deny` that keeps the reason of the hook.

## Config keys

Every key sits in `[harness]` of `.agents/harness.toml`. `ah config get harness.<key>` prints the
value or its default. A config file that is not TOML gives a message on stderr, and each hook then
guards with the defaults.

| Key | Read by | Meaning |
|---|---|---|
| `landCommand` | `workspace-guard`, `deny-foreign-branch-moves` | The command a refusal names for landing. |
| `land.greenToken` | `lw-land` | Default `""`. When set, a gate is green only when it exits 0 and one line of its log equals this text. |
| `land.greenPattern` | `lw-land` | Default `""`. An extended regular expression (`grep -E`). When set, a gate is green only when it exits 0 and one line of its log matches it. Use it when the green line of the gate has a part that changes, for example `^gate: green( in [0-9.]+s\| \(carried [0-9]+ steps\))$`. Anchor it with `^` and `$` to match the full line. When `land.greenToken` is set too, both must hold. A pattern that `grep -E` cannot compile stops the landing at exit 5. |
| `land.probeCommand` | `lw-land` | Default `""`. When set and the gate is red, `ah land-results` reads the last `verify: failures <json>` line of the gate log. A failed step that names no file stops the landing. Otherwise the probe command runs in a detached worktree at the merged base, with the failed files appended as arguments and `LAND_ROOT` and `LAND_CHECKOUT` in its environment. It exits 1 and prints its own record. When every failed file fails there too, the landing goes on. |
| `land.afterMerge` | `lw-land` | Default `""`. A command that runs in the branch worktree after the landing merges the base in, for example one that writes an index of the specs again. Its changes to tracked files are amended into that merge commit. It does not run when the merge made no merge commit. A failure stops the landing at exit 3. |
| `land.overlapExclude` | `lw-land` | Default `[]`. Paths, relative to the repository root, that the check for a carried gate does not count. A base move that touches only these paths and paths the branch did not change carries a green gate over. |
| `land.gates` | `lw-land` | Default `{}`. A table of gate modes: each key is a mode name, and its value is the gate command of that mode. `gateCommand` is the mode `full`. See [The land gate](#the-land-gate). |
| `land.defaultGate` | `lw-land` | Default `"full"`. The mode of a landing when `LAND_GATE` is unset or 1. The value `none` is refused. |
| `land.explainCommand` | `lw-land` | Default `""`. A command that runs when a red gate stops the landing. It runs with `bash -c` in the worktree root, with `LAND_GATE_LOG` (the path of the gate log) and `LAND_ROOT` (the worktree root) in its environment. The land command prints its output before the log tail. Its exit code never changes the exit code of the landing. |
| `land.removeWorktree` | `lw-land` | Default `false`. With `true`, a landing that succeeded removes its branch worktree and deletes the landed branch as its last step, then prints `continue in <base checkout>` and `exit 0`. Start such a landing from the base checkout in a subshell, `cd <base checkout> && (cd <worktree> && bash .claude/skills/lw-land/land.sh)`, or the calling shell loses its folder and fails its next command with exit 1. The worktree stays, with one line that says why, when it holds a changed or untracked file, or an ignored file that is neither under a folder name of `branches.rebuildable` nor a spec page. The main checkout always stays. A value other than `true` and `false` stops the landing at exit 5 before the merge. |
| `workspace.worktreesOnly` | `workspace-guard` | Also refuse a git mutation in the main checkout. |
| `workspace.gitConfigAllow` | `workspace-guard` | The keys `git -c` may set in an agent command. |
| `workspace.repos` | `workspace-guard` | Default `["../*"]`, every sibling repository of the project at any depth. Other repositories where git may run, as paths relative to the main checkout of the project, such as `..`, `../client` or `../../*`. Every worktree reads an entry from the main checkout, so it gets the same answer. A pattern has `*`, `?` or `[` and matches the main checkout of a repository; `*` matches across `/`. A pattern does not match a repository that sits inside another checkout below its fixed part, such as a vendored clone. In a listed repository git may change the main checkout and every worktree, and that repository's own rules govern it. A plain entry can name a nested repository inside the main checkout, such as `"private"` for a nested spec repository. Git there passes from the main checkout and through the link of a worktree, and `stash`, `add -A` and `config` stay refused. `[]` keeps git in the main checkout of the project and its worktrees. An absolute or `~/` entry still works, but it names one machine, so `ah install` and `ah check` print a warning line for it. |
| `guardedFiles` | `deny-env-reads`, `bash-read-guard` | Names no tool call may carry. An entry is a pattern or `{ pattern, hint }`. |
| `secretFiles` | `bash-read-guard` | More credential names. An entry is a pattern or `{ pattern, hint }`. |
| `plainEnvFiles` | `deny-env-reads`, `bash-read-guard`, `ah install` | Default `[]`. Env file names that an agent may read, because the project says that they hold no secret. An entry is one exact file name, a string with no `*` and no `?`. A name that `guardedFiles` or `secretFiles` matches stays refused. See [The credential name guard](#the-credential-name-guard). |
| `githooks.global` | the git hook dispatcher, `ah install`, `ah check` | Default `"run"`. With `"skip"`, the dispatcher runs no hook of the global `core.hooksPath`. See [Git hooks](#git-hooks). |
| `envCommand` | `deny-env-reads`, `bash-read-guard` | One more env engine command form, for example `lw env`. A deny names it. |
| `envDrift.envs`, `envDrift.stores` | `env-drift` | The environments, and one `{ name, push }` per store. `{env}` in `push` is the environment. |
| `memoryIndex` | `load-memory` | The index file, relative to the project root. |
| `directives` | `prompt-directives` | Each prompt flag and the text it adds. |
| `gateCommand`, `localRuns.hint`, `localRuns.dispatch` | `local-run-guard` | `gateCommand` is also the gate of `lw-land` in the mode `full`. The gate command that always passes, the hint in a refusal, and the commands that pick their runner. A dispatch command passes, except with `--local`, `--direct` or `--target local`. One that only prints its plan (`plan` or `--plan`) passes. |
| `scratchCap.memoryMax`, `scratchCap.cpuMax` | `scratch-cap` | The caps of the cgroup. |
| `comments.maxBlock`, `comments.longBlock`, `comments.maxShare`, `comments.shareFloor`, `comments.minLines`, `comments.maxLineLength`, `comments.headBlock`, `comments.include`, `comments.exclude`, `comments.overrides` | `comment-budget`, `ah comments` | The comment budget (below). |

A file pattern matches one whole base name and ignores case. `*` and `?` match inside one name.

## The land gate

The land command (`skills/lw-land/land.sh`) runs one gate per landing. A gate mode names the
command of that gate. The mode `full` is `harness.gateCommand`. Each other mode is a key of
`[harness.land.gates]`:

```toml
[harness]
gateCommand = "ci verify"

[harness.land]
defaultGate = "changed"

[harness.land.gates]
changed = "ci verify --changed"
```

A mode name starts with a letter and holds letters, digits, `-` and `_`. The names `full` and
`none` are not allowed as keys of the table. A config that sets only `gateCommand` needs no
change.

The dial `LAND_GATE` picks the mode of one landing:

| `LAND_GATE` | Mode |
|---|---|
| unset or `1` | The mode of `harness.land.defaultGate`. |
| a mode name, such as `changed` or `full` | That mode. |
| `0` or `none` | The mode `none`. No gate runs, and the report must say so. |

Each gate call prints `land: gate: mode <name>`. The mode `none` then prints
`land: gate: SKIPPED by LAND_GATE=0. The report must say the gate was not run.`, with the value
that the dial holds. Only the dial skips the gate: `defaultGate = "none"` is refused.

The gate command runs with `bash -c` in the worktree root. It gets two variables:

| Variable | Value |
|---|---|
| `LAND_MERGED_BASE` | The full commit id of the base that this landing merged. |
| `LAND_ROOT` | The worktree root. |

A green gate leaves a mark in `<git common dir>/land-gates`, so a retry does not run the gate
again on the same tree:

| Mode | Mark file | Covers |
|---|---|---|
| `full` | `<tree id>` | Every mode. |
| another mode | `<tree id>.<mode>` | That mode only. |

A tree with a mark that covers the mode prints
`land: gate: already green on this tree (<tree id>) in mode <mode of the mark>, not running it again`.
A later landing of the same tree in the mode `full` runs the full gate when only the mark of
another mode exists. When a green gate carries over a base move, the new mark keeps the mode of
that gate. A skipped gate leaves no mark, also when the base moves.

The land command stops at exit 5 before the merge in each of these cases:

| Case | Message, after `land: ` |
|---|---|
| The mode is no key of the table | `the gate mode <mode> (<source>) is unknown. The modes are: full, none, <keys of the table>.` The source is `LAND_GATE=<value>` or `harness.land.defaultGate`. |
| The table has the key `full` or `none` | `harness.land.gates holds the mode <name>. harness.gateCommand is the mode full, and LAND_GATE=0 is the mode none. Remove the key.` |
| A key is no mode name | `harness.land.gates holds the mode <name>. A mode name starts with a letter and holds letters, digits, - and _.` |
| `defaultGate` is `none`, and `LAND_GATE` is unset or 1 | `harness.land.defaultGate is none. Only LAND_GATE=0 skips the gate. Set a mode that runs a command.` |
| The command of the mode is empty | `harness.land.gates.<mode> is empty. Set the command of the mode.` |
| The table is no table, or a value is no string | `cannot read harness.land.gates with <ah>. It is a table of mode names and commands.` |
| `gateCommand` is empty in the mode `full` | `harness.gateCommand is empty. Set it in .agents/harness.toml, or ask the user for LAND_GATE=0.` |

The two checks of the key names run on every landing, also with `LAND_GATE=0`. A landing in
another mode works with an empty `gateCommand`.

A red gate whose log holds a valid result record runs once more on the same merged tree, before
any new merge. A gate that carries its passed steps, such as `devbox verify`, then runs only the
failed steps, narrowed to their failed and unfinished files. A new merge changes the tree, and
such a gate then carries nothing. A devbox gate that is red at retried steps only skips the rerun
(see [The devbox record](#the-devbox-record)).

1. The land command prints `land: attempt <n> of <attempts>: the gate again on the same tree,
   with no new merge`. The rerun counts as one attempt of `LAND_ATTEMPTS`. With no attempt left,
   it prints `land: gate: red, and no attempt is left for a rerun on the same tree` instead.
2. The rerun logs to `<git common dir>/land-gates/<tree id>-<process id>-rerun.log`.
3. Green on the rerun: the land command prints `land: flaky: <file>` for each failed file of the
   first record, in every failed step, and the landing goes on. When `ah land-devbox` cannot read
   the flaky files of the gate, it also appends one line `<UTC time> <commit> <file>` per file to
   `<git common dir>/land-gates/flaky.log`. A first record with no failed file prints
   `land: gate: green on the rerun, and the first run named no failed file`.
4. Red on the rerun: the landing goes on as for any red gate, with the record of the rerun.
   When the base moved, it merges the base again. Else the probe runs, or the landing stops.

A gate log with no valid record skips the rerun. The prune of gate marks older than 7 days
keeps `flaky.log`.

A red gate prints its report on stderr in this order:

1. The failed steps of the result record (see [The gate result record](#the-gate-result-record)).
   These lines print on every red gate, with or without `land.probeCommand`, and before the
   probe.
2. The output of `land.explainCommand`, after the line `land: explain: <command>`. This step
   runs only when the landing stops. A command that fails adds
   `land: explain: the command failed (exit <n>). The gate verdict stays.`
3. The last 30 lines of the gate log, then the rerun lines, then the line that names the whole
   log. The landing stops at exit 2. The rerun lines are these:
   - `land: rerun the failed files: devbox probe --record <files>`, with the files of
     `ah land-results failed`.
   - `land: rerun the gate on the same tree for the unfinished files <files>: <gate command>`,
     with the files of `ah land-results unfinished`. `devbox probe` refuses an unfinished file,
     and a gate on the same tree resumes it.

   A record with no failed file prints no probe line. A record with no unfinished file prints no
   gate line.

The lines of step 1 are one of these:

| Gate log | Lines |
|---|---|
| A valid record with a failed step | `land: gate: red at these steps of the result record:`, then one line per failed step: `land:   <step>: exit <code>, failed files: <a>, <b>` or `land:   <step>: exit <code>, no failed file`. A step with unfinished files adds `, unfinished files: <c>, <d>`. |
| A valid record with no failed step | `land: gate: the result record names no failed step` |
| No valid record | `land: gate: the log has no result record` |
| A log that cannot be read | `land: gate: the result record of <log> could not be read. <error>` |

Use `explainCommand` for a gate that keeps the log of a failed step in its own store, such as a
remote runner. The command prints that log, so the reader of the landing sees the failure
without a second command.

## The gate result record

A gate tool tells the land command which steps failed with one line in its output. This line is
a contract between a gate tool and `ah land-results`. The gate log holds stdout and stderr of
the gate command, so the line can go to either one.

```
verify: failures {"unit": {"code": 1, "attributable": true, "failedFiles": ["tests/a.test.ts"]}, "lint": {"code": 0, "attributable": false, "failedFiles": []}}
```

The line starts with the text `verify: failures `, with one space after the colon and one after
the word. One JSON object follows on the same line. Each key is a step name, and each value is
an object with these fields:

| Field | Type | Meaning |
|---|---|---|
| `code` | integer | The exit code of the step. `0` is a step that passed. A step with no `code` reads as failed, and its line says `exit unknown`. |
| `attributable` | boolean | `true` when `failedFiles` names every failure of the step, so a run of those files alone gives the same verdict. A step with no `attributable` reads as `false`. |
| `failedFiles` | list of strings | The files that failed, as paths that the probe command takes as arguments. The field is required. An empty list is valid. |
| `unfinishedFiles` | list of strings | The files that a stopped run did not finish. The field is optional. The rerun line of exit 2 names them apart from the failed files. |

These rules decide which record counts:

- The last line that starts with `verify: failures ` is the record. A gate that prints one
  record per stage prints the full record last.
- A line that starts with `verify: refused result record:` voids every record of the log,
  wherever the line stands. A gate tool prints it when it does not trust its own record.
- A record is not valid when the text after the prefix is no JSON, when the JSON is no object,
  when a step has no `failedFiles` list of strings, or when its `unfinishedFiles` is no list of
  strings.
- A log with no valid record reads as one failed step named `gate` with the code 1, not
  attributable, with no file.

`ah land-results <mode> <log>` reads the record:

| Mode | Prints | A log with no valid record |
|---|---|---|
| `files` | The failed files of the attributable steps, one per line, sorted, each one once. | Nothing. Exit 0. |
| `unaccounted` | The steps whose code is not 0 and that are not attributable, one per line, sorted. | The one line `gate`. Exit 0. |
| `steps` | One line per step whose code is not 0, sorted by step name: `<step>: exit <code>, failed files: <a>, <b>` or `<step>: exit <code>, no failed file`, then `, unfinished files: <c>, <d>` when the step has some. The files keep the order of the record. | Nothing. Exit 3. |
| `failed` | The failed files of every step whose code is not 0, attributable or not, one per line, sorted, each one once. | Nothing. Exit 0. |
| `unfinished` | The unfinished files of every step whose code is not 0, one per line, sorted, each one once. | Nothing. Exit 0. |

The command exits 2 with its usage for another mode word. It exits 1 with
`ah land-results: cannot read the gate log <log>: <error>` for a file that it cannot read.

The land command uses the record in these places. On every red gate it prints the lines of
`steps`. A valid record starts the rerun on the same tree, and the files of `failed` in the
first record are the flaky files of a green rerun. The files of `failed` and `unfinished` go into
the rerun lines of exit 2. With `land.probeCommand` set, a step of `unaccounted` stops the landing, because no
probe can run that step again on the base. Else the files of `files` go to the probe command
as arguments. The probe command prints its own record in the same format and exits 1 for a
test verdict. The landing goes on only when each failed file of the gate is a failed file of an
attributable step in the record of the probe.

## The devbox record

`ah land-devbox` reads the record that `devbox verify` leaves of its gate. The land command calls
it with the start of the gate in epoch seconds and with the gate command:

| Command | Does |
|---|---|
| `ah land-devbox runner-steps <since> <gate command> <log>` | Exits 0 when every failed step of the `verify: failures` record in the log is a runner step with `retry=1`, else 1. |
| `ah land-devbox flaky <since> <gate command>` | Prints `<step> <file>` for each flaky file of the run of the gate, from `devbox flaky --run <id> --json`. |

The client is the `devbox` path that the gate command names, else `node_modules/.bin/devbox`, else
`.venv/bin/devbox`, else the `devbox` of `PATH`. The record of `devbox result --json` counts only
when its `commit` is `HEAD` and its `at` is not before the start of the gate. So a gate that is not
devbox never reads an old record. A runner step is a step whose line in `.devbox/steps` has
`runner=`. A line with `{name}` in its step name covers each step that fits it.

Both commands exit 3 when the project has no `.devbox/steps`, no client or no record of this gate,
or when the client answers `unknown command` to `devbox flaky`. The land command then runs every
red gate with a valid record again, and writes `flaky.log`.

| Devbox gate | The land command |
|---|---|
| Red, and each failed step is a runner step with `retry=1` | Prints `land: gate: red at retried steps only, so it does not run again on the same tree`. The landing goes on as after a red rerun. |
| Red, and one failed step has no `retry=1` | Runs the gate again on the same tree. |
| Green | Prints `land: flaky: <step> <file>` for each flaky file. |
| `devbox flaky` fails | Prints `land: flaky: the flaky files of this gate could not be read. The gate verdict stays.` |

A runner step without `retry=1` gets no retry from devbox, so the land command runs that gate
again. Set `retry=1` on each runner step to save that second gate.

## The comment budget

`ah comments [path ...]` and the `comment-budget` hook share one measure, `agent_harness.comments`.
It scans lines and does not parse: `//`, `/* */` and a JSDoc block in JS and TS, `#` lines
and a docstring that opens a line in Python and shell, and `#`, `//` and `/* */` in Terraform. A
shebang is code. In a config file, it scans `#` lines only (see Config files below).

A file is new when the base branch (`harness.baseBranch`) does not hold it. A file that git finds
renamed from a path the base branch holds is not new: it keeps the caps of its old path. The
check is `git diff --find-renames=30% -l0 <base>` over the `include` patterns and the `overrides`
patterns, so it sees a rename that is staged or committed. The floor is 30% because a move
rewrites the import lines. `-l0` lifts `diff.renameLimit`, so a branch with many changed files
keeps the renames of its edited files.

| Key | Default | Applies to |
|---|---|---|
| `comments.maxBlock` | `12` | The longest comment block of a new file, and the longest Python module docstring of any file. |
| `comments.longBlock` | `25` | The longest comment block of every file. |
| `comments.maxShare` | `0.35` | The share of comment lines in a new file with `shareFloor` code lines or more. |
| `comments.shareFloor` | `60` | Below this many code lines, the share is not measured. |
| `comments.minLines` | `20` | A file with fewer lines is not measured. |
| `comments.maxLineLength` | `0` | The longest comment line in characters, indent left out. `0` is no cap. |
| `comments.headBlock` | `0` | The longest comment block that opens a file, after blank lines and a shebang. Above `0`, `maxBlock` and `longBlock` cap the other blocks only. `0` gives the opening block the cap of every block. |
| `comments.include`, `comments.exclude` | TS, JS, Python and Terraform files; tests, `docs/`, `.claude/`, `dist/`, declarations and every folder of `specs.dirs` out | The path patterns (`**`, `*`, `?`) of the files that the budget reads. The budget adds `<folder>/**` for each spec folder to `exclude`, and the spec-reference check of `ah lint` adds it to `lint.commentExclude`. |
| `comments.overrides` | `{}` | A path pattern and the caps that replace the ones above for the files it matches. The first pattern that matches wins. |

An override sets only the caps: `maxBlock`, `longBlock`, `maxShare`, `shareFloor`, `minLines`,
`maxLineLength` and `headBlock`. Any other key fails the run. This override gives Terraform one
comment line per value or block, and 100 characters per line:

```toml
[harness.comments.overrides."**/*.tf"]
maxBlock = 1
longBlock = 1
minLines = 0
maxLineLength = 100
```

### Config files

The budget also knows seven kinds of config file, and it scans `#` lines in them:

| Kind | Paths |
|---|---|
| YAML, such as a workflow | `*.yml`, `*.yaml` |
| TOML | `*.toml` |
| Dockerfile | `Dockerfile`, `Dockerfile.<name>`, `<name>.dockerfile` |
| Caddyfile | `Caddyfile`, `Caddyfile.<name>`, `<name>.caddyfile` |
| Ignore file | `.gitignore`, `.dockerignore`, `.prettierignore` and each other `.<letters>ignore` |
| Env template | `.env.example`, `.env.<name>.example` |
| Terraform | `*.tf` (in the default `include` list) |

Each kind but Terraform is opt-in. The budget reads such a file only when a pattern of
`comments.overrides` or of `comments.include` names it. With no such pattern, the budget skips
these files. A file of `comments.exclude` stays out. The budget never reads a live env file,
such as `.env` or `.env.production`, whatever pattern names it. JSON has no comments, so the
budget never reads a JSON file.

This example caps the env templates and the workflows. An env template gets an opening block of
3 lines at most. Each other block gets 2 lines: a block title and one comment line of the first
key, or one comment line of a later key. Each comment line gets 100 characters. `maxShare = 1`
turns the share cap off, because a template with one comment per key is half comments.

```toml
[harness.comments.overrides."**/.env*.example"]
headBlock = 3
maxBlock = 2
longBlock = 2
maxShare = 1
minLines = 0
maxLineLength = 100

[harness.comments.overrides."**/*.yml"]
maxBlock = 3
longBlock = 3
minLines = 0
maxLineLength = 100
```

`ah comments` then prints, for example:

```text
.env.example has a 4-line opening comment block, cap 3
.github/workflows/build.yml:3 has a 103-character comment line, cap 100
```

A Dockerfile takes the same table under `"**/Dockerfile*"`. The scan does not parse YAML, so a
line of a block scalar that starts with `#`, such as a comment in a `run: |` script, counts as a
comment line. A line of a multi-line TOML string that starts with `#` counts as a comment line
too. In an ignore file, the pattern `\#name` is code, and an indented `#` line counts as a
comment line.

`maxBlock = 1` and `longBlock = 1` refuse two comment lines in a row. This override gives each
TOML key one comment line at most:

```toml
[harness.comments.overrides."**/*.toml"]
maxBlock = 1
longBlock = 1
minLines = 0
```

Two comment lines with a key between them pass. Two comment lines in a row give
`pyproject.toml has a 2-line comment block, cap 1`.

A project that moves to the budget with files over a cap names each of them in
`comments.exclude`. That list is the exemption register. It only shrinks: a file leaves the list
when it meets the budget, and no file joins it.

`ah comments` reads the tracked and untracked files of the checkout, or the named files and
folders, and prints one line per finding. The hook denies a Write or an Edit that makes a block
longer than its cap. A block that the file already holds is the floor, so an edit near old prose
passes. After the write, the hook reports each finding as added context, the line length
included. A Codex `apply_patch` gives the hook the path only, so Codex gets the report and not
the deny.

A Write or Edit matcher does not see a file that a shell command wrote, such as a heredoc, a
`sed -i` or a script. At the Stop event, the hook measures each file that changed since the base.
That is each tracked file that differs from the commit where HEAD left `harness.baseBranch`, and
each untracked file that git does not ignore. Without the branch, the commit is HEAD. On a
finding, the hook exits 2 with the findings on stderr, so the turn stays open and the agent
corrects the files.

The hook holds a turn once per set of findings. It saves a hash of the findings for the session
and the checkout in `$XDG_RUNTIME_DIR/comment-budget/`, else `/tmp/claude-<uid>/comment-budget/`.
A Stop with the same findings lets the turn end. A Stop with other findings holds the turn
again, and a Stop with no finding removes the saved hash. A git failure, a file that is not
UTF-8 or a state file that the hook cannot write lets the turn end with the reason on stderr.
The Stop check adds no config key: it runs when the project turns the `comment-budget` hook on.

## Row IDs in a reply

The `operator-report` rule says that a row ID never stands alone in a message to the user. The
`reply-row-ids` hook checks the reply that ends a turn. It reads the reply from
`last_assistant_message` of the Stop payload, else from the end of the transcript.

A row ID is one capital letter and one to three digits, such as `R4`, `D8` or `N135`. The hook
reads each sentence, each list item and each table cell by itself. It leaves out a fenced code
block, and a code span that holds more than one ID.

| The reply holds | Verdict |
|---|---|
| An ID in parentheses, after two words or more in the same sentence or cell: "Needs the app on the new version (R4) first" | Passes. |
| A table cell that is one ID, in a row where another cell has two words or more | Passes. The row says what the ID is. |
| An ID right after "such as", "for example", "e.g." or "like": "a row ID such as R4" | Passes. The ID is an example. Case and a comma after the marker do not matter. |
| An ID in any other place: "Needs R4 first", "R5 to R7", "Needs `R4` first" | A finding. A code span gives no way around the rule. |
| A table cell that starts with "same", "ditto", "see above" or "as above" | A finding. |

On a finding, the hook exits 2 with the findings and the rule on stderr, so the turn stays open
and the agent sends the reply again with the words. The hook lists eight findings at most, and
counts the rest.

The shape alone also fits a product name, such as the storage service `S3`. So with a Claude
Code transcript, an ID-shaped token counts only when it is a row ID of the session's specs:

- A spec of the session is a Markdown file with a `Status:` line that a tool call of the session
  or of its subagents named, as a path or in a shell command. A token counts when a table row of
  such a spec starts with it.
- A token that the session, or the reply, writes as a name does not count in that session: right
  after a capitalized word inside a sentence ("Cloudflare R2"), or right before a word such as
  `bucket`, `driver`, `token`, `API` or `storage` ("R2 bucket"). The words of the user count too.
- A session that named no spec holds no turn for an ID-shaped token.
- A transcript with no Claude Code tool call, such as a Codex one, leaves the shape test alone.

A token can still pass both tests and be no row. For that reason the hook holds a turn once per
hold key, with the state files of the comment budget, in the folder
`reply-row-ids/`. The hold key is the sorted set of the flagged IDs. A pointer cell has no ID, so
its finding line goes in the key. A Stop that flags the same IDs lets the turn end, whatever the
text around them. A Stop that flags another ID holds the turn again. A state file that the hook
cannot write lets the turn end with the reason on stderr. The hook has no config key. A project
whose replies name such tokens often lists the hook in `harness.disable`.

## The credential name guard

`deny-env-reads` replaces `Read(**/.env*)` deny rules of the client. With those rules, the client
resolved every path that a Bash command reads, and prompted when one did not resolve.

The Bash check names no program. A list of readers (`cat`, `grep`, `sed`, ...) misses `source`,
`< file` and `python3 -c open(...)`, so a command that holds a guarded name is refused, whatever
it runs. The cost is that the name cannot appear in shell prose either, a commit message and a
heredoc body included. The one exemption is the words of an env engine step that the guard
clears (see The env engine exemption). In Bash, every other env file is the job of
`bash-read-guard`, which refuses it to a reader. A credential backup in the tree is a copy
outside the secret store that nothing rotates.

`harness.plainEnvFiles` names the env files that an agent may read. The project owns the
judgment that such a file holds no secret, for example a `.env.local` with ports and local
URLs only. The default is `[]`, so every env file stays refused.

```toml
[harness]
plainEnvFiles = [".env.local", ".env.dev"]
```

A path is plain only when all of these are true:

1. Its base name is an env file name: `.env` or `.env.<anything>`. An entry such as `*.pem`
   opens nothing.
2. An entry of `plainEnvFiles` equals the base name, with the case kept. An entry is an exact
   name, so the entry `.env.local` does not open `.env.local~`, `.env.local.swp` or
   `.env.local.bak.1`. An entry with `*` or `?`, and an entry that is no string, opens nothing.
3. No entry of `guardedFiles` and no entry of `secretFiles` matches the base name. The closed
   lists win.
4. It is no credential backup: no suffix `.bak`, `.backup`, `.orig`, `.old` or `.save`, and no
   path under `.local/secrets/`.

| Hook | A plain path |
|---|---|
| `deny-env-reads` | Read, Edit, Write, MultiEdit, NotebookEdit, Grep and Glob pass it with no verdict. |
| `bash-read-guard` | A reader passes it with no verdict, for example `cat .env.local`, `grep -n KEY apps/web/.env.local`, `head -3 < .env.local` and `. ./.env.local`. |

The key changes nothing else:

- `.env.production` stays refused when a project lists it as plain, because the default
  `guardedFiles` holds it. The Bash check of `deny-env-reads` for a guarded name never reads
  `plainEnvFiles`.
- A backup of a plain file, such as `.env.local.bak`, stays refused by both hooks.
- A glob in Bash stays refused, also one that can only match a plain file: `cat .env.loc*` and
  `cat .env*`. Write the name of the plain file in full.
- A listing that a reader reads, such as `cat $(ls -a | grep env)`, stays refused.
- The answers of the env engine steps do not change (see The env engine exemption). A plain
  file is no credential file there, so it can be the value of `--master` or `--declarations`.

`ah install --project`, `ah check` and `ah selftest` fail at exit 1 for each of these entries of
`plainEnvFiles`. The message names the entry:

| Entry | Message |
|---|---|
| It holds `*` or `?`, or it is empty | `harness.plainEnvFiles names '<entry>', which is no exact file name; write each file name in full, with no * and no ?` |
| A pattern of `guardedFiles` or `secretFiles` matches it | `harness.plainEnvFiles names <entry>, which the entry <pattern> of harness.<key> matches, so the guards still refuse it; remove it from one of the two lists` |
| It is no string | `config key harness.plainEnvFiles must be a list of strings` |

The match of the second row is the match of the hooks: one whole base name, with `*` and `?`,
and the case ignored. `plainEnvFiles = [".env.local.dev"]` with
`guardedFiles = [".env.local.*"]` fails. An entry of `guardedFiles` or `secretFiles` is a
pattern or `{ pattern, hint }` here too.

When the list is not empty, the installed `secrets` rule ends with one generated paragraph that
names the entries in config order: "This project lets an agent read these env files:
`.env.local`, `.env.dev`." A change of the list needs `ah install`: until then, `ah check`
reports the rule file as `stale`.

Some fixtures of `deny-env-reads` and `bash-read-guard` in the package expect a deny for
`.env.local`. `ah selftest` does not run such a fixture when its command or file names a plain
env file of the project. It prints `SKIP <hook> <fixture>: names a plain env file of this project`,
and the fixture counts as no run and as no failure.

## The env engine exemption

`deny-env-reads` and `bash-read-guard` read a Bash command as the steps that bash runs:
`agent_harness.shell_steps` splits it, and `agent_harness.env_guard` gives the answer for each
engine step. A step runs the env engine when its first words, after leading `VAR=value`
assignments and a keyword such as `then` or `do`, are one of these forms:

- `python3 .claude/agent-harness/bin/ah env`
- `python3 ~/.claude/agent-harness/bin/ah env`
- `python3 <project root>/.claude/agent-harness/bin/ah env`, with the absolute path of the project
  that holds the hook
- `ah env`
- the value of `harness.envCommand`

A step starts at the start of the line, and after a newline, `;`, `&&`, `||`, `|`, `(` or `{`.
So `cd app && ah env status` runs the engine. Text in single or double quotes is data, and so is
a heredoc body that goes to a program other than a shell. So `grep -n "ah env" docs/env.md` and
a commit message that names `ah env get` run no engine. A heredoc body or a here-string that goes
to `sh`, `bash`, `zsh` or another shell is read as steps, and so is each `$(...)`, backtick and
`<(...)` substitution, also inside double quotes and in an unquoted heredoc body.

Some steps can hide an engine run, so they ask. A step whose command word holds a `$` or a
backtick asks when the line holds the word `env` (`$AH env status`). A plain wrapper (`timeout`,
`nice`, `nohup`, `time`, `setsid`, `stdbuf`, `command`, `exec`, `env`, `npx` and `bunx`) runs
the command after its options, so the guard judges that command as a step:
`timeout 300 npx lw env check` passes like `lw env check`. A plain wrapper word with a `$`, and
`env -S`, `env -C` and `npx -c`, make the step another wrapper. Another wrapper (`eval`, `sudo`,
`xargs` and the like), another package runner (`pnpm`, `uv` and the like) or a shell whose
arguments hold the engine words asks (`bash -c 'ah env status'`). A command that the parser cannot read, such as one with an
unclosed quote, gets no exemption, and it asks when its words hold the engine words anywhere.

An `ah`, `./bin/ah` or `python3 <path>/ah` followed by `env` is an engine step that is no form of
the list. It gets the same asks, but no exemption.

Each engine step gets one of these answers:

| Step | Answer |
|---|---|
| Any expansion in the subcommand, or an unquoted `$`, backtick, glob or brace in a global option before it | Ask: the guard cannot see which subcommand runs. |
| A quiet subcommand: `keys`, `status`, `check`, `where`, `layout`, `diff`, `template`, `init`, `set`, `unset`, `copy`, `move`, `rename`, `merge`, `slice`, `push`, `pull`, `help` | Pass, whatever its later arguments expand to. The store steps of a project with a command store have rows below. |
| `get` with no `--reveal` | Pass. It prints the masked value. |
| `get ... --reveal` of a key that `[env] publicKeys` names, every word literal | Pass, for any file, `.env.production` included. |
| `get ... --reveal` of any other key | Ask, with the key name. |
| `get` with an unquoted expansion, or a double-quoted one with no literal `/` beside it | Ask: the word can turn into `--reveal`. `"$SCRATCH/x.env"` cannot. |
| `run` on a file outside the project | Deny. |
| `run` on a held file (a guarded or `secretFiles` name) or the `.env.<env>` of an environment in `[env] protected` | Ask, with the file name. |
| `run` after a `cd` that the guard cannot follow, inside a substitution, or on a file that an expansion names | Ask. |
| `run` on any other file | Pass, whatever program it starts. The engine redacts the output (docs/env.md). |
| `push <env>`, `pull <env>` or `diff <env> --store [<name>]` that reaches a store of kind `command` | The answer of a `run` on the live file of that store. |
| `push`, `pull` or `diff` in a project with a command store, when the guard cannot tell the store or the file | Ask. |

A store of kind `command` gives the values of its live file to a program that the project config
names, as `run` does (docs/env.md). So `push`, `pull` and `diff --store` are quiet steps only for
the other kinds. The guard reads `[env.store]` and `[[env.stores]]`, and picks the store as the
engine does: the entry that `--store <name>` names, else `[env.store]` when it sets `kind`, else
the one entry of `[[env.stores]]`. The live file is the `file` setting of that store with `{env}`
replaced, `.env.<env>` by default.

For a command store, the step gets the rows of `run` for that file. It is refused for a file
outside the project. It asks for a held file, for the `.env.<env>` of an environment in
`[env] protected`, after a `cd` that the guard cannot follow, and inside a substitution. It
passes on any other file. The step also asks when `<env>` itself is in `[env] protected`, so a
`file` setting with another name pattern hides no protected environment.

In a project whose config holds a command store, the step asks when the guard cannot tell the
store or the file: several entries of `[[env.stores]]` and no `--store <name>`, or an expansion
in an argument or in a global option. A config file that is no valid TOML, or whose store
settings are no tables, makes `push`, `pull` and `diff --store` ask in every project, because
the guard cannot rule a command store out. A project with no command store gets the answers of
the table for every kind, and a `diff` of two files stays a quiet step.

The credential name scan of both hooks skips the words of each step that passes or asks about a
reveal: the engine reads a file that its arguments name, and it is no reader. For `run`, the scan
skips the words up to `--` and reads the command after it as any command. The scan reads every
other step, every redirection and every heredoc body in full. A step skips nothing when the guard
cannot check its global options, when it is no form of the list, and when it sits in a
substitution or a shell body. Each other step of the line
gets the checks of any command.

One heredoc body is no part of that scan: the value of `set --stdin`. The form is a step of the
list with a quoted delimiter and no other redirection:

```bash
python3 .claude/agent-harness/bin/ah env set API_KEY .env.local --stdin <<'EOF'
<value>
EOF
```

The value is not in the arguments of a process, and bash expands nothing in it. Both hooks skip
the body, so a value with a `*`, a `/` or a name such as `x.pem` passes. This is the one way to
give a value on stdin that the hooks clear. A here-string, an unquoted heredoc, a second
redirection, a step that is no form of the list and a step in a shell body keep the full scan
of the value.

The global options `--root`, `--master` and `--declarations` may come before the subcommand. The
guard checks each value: `--root` comes once and resolves to the project root or a folder inside
it, and `--master` and `--declarations` resolve inside the project and name no credential file by
the rules of that guard. A value that holds `$`, a backtick, a quote or a backslash fails. A step
with a value that fails still gets its answer, but the scan reads its words. So
`ah env --root /other/project status` passes, and `ah env --master .env.production status` is
refused.

`[env] publicKeys` lists key name patterns of config: `*_DRIVER`, `*_DRIVERS`, `*_REGION`,
`*_BUCKET`, `*_HOST`, `*_PORT`, `*_MODE`, `*_LEVEL`, `*_ENDPOINT_URL`, `NODE_ENV` and
`APP_ENV` by default. A `*` matches any text, and case counts. The engine is the safety net. When
it reveals a public key whose value looks like a credential (a URL with a password, a PEM block,
or a whole value of 32 or more base64 or hex characters), it prints the value masked and says
why.

A reveal of a key that is not public gets an `ask`, and Claude Code asks the user to confirm it.
The `secrets` rule allows that reveal only when the user asked to see the value. Under Codex, the
adapter turns the `ask` into a `deny`. Its reason says that the user runs the reveal themselves,
or confirms it in Claude Code. A deny of the scan wins over an ask.

A credential backup (`.env.production.bak`, `.local/secrets/`) is refused even to the
engine.

## Worktrees

A worktree goes in `<main checkout>/.claude/worktrees/<name>`, on a branch named `<name>`. The
engine makes and removes one without a path, so no guard needs to read the command:

```bash
python3 .claude/agent-harness/bin/ah worktree add fix-login            # from harness.baseBranch
python3 .claude/agent-harness/bin/ah worktree add fix-login --from main
python3 .claude/agent-harness/bin/ah worktree remove fix-login
```

`add` refuses a name with a `/`, a leading `.` or `-`, or `..`, a folder that exists and a branch
that exists. It prints the path of the new worktree. `remove` refuses a folder that is no
worktree of this repository, a worktree with a changed or untracked file, and the worktree that
the command runs in. It keeps the branch: the `lw-branch-audit` skill decides about the branch.

`add` records the session that made the worktree in `lw-owner` of its private Git folder, from
`CLAUDE_CODE_SESSION_ID` or `CODEX_THREAD_ID`. `claim <name>` records the session for a worktree
that has no owner, such as one that plain `git worktree add` made, and refuses one that another
session owns. `workspace-guard` lets a session change a worktree that it owns from any checkout.
In this repository every other worktree and the main checkout stay refused. In a repository of
`harness.workspace.repos` the main checkout and every worktree are open. A git change in the
scratchpad or another unlisted folder stays refused.

A git command that changes no state runs in every checkout of the project, a peer worktree
included: `status`, `log`, `show`, `diff`, `rev-parse`, `rev-list`, `name-rev`, `count-objects`,
`ls-remote`, `for-each-ref` and the other reads, and a tag listing (`git tag`, `git tag -l`,
`git tag --list`). `git tag <name>` and `git tag -d` are changes.

## Git configuration in an agent command

`workspace-guard` lets `git -c` set only a key that `workspace.gitConfigAllow` names. A `*`
matches any rest of the key, and the test ignores case. The default list is `user.name`,
`user.email`, `color.*`, `core.pager`, `core.quotepath`, `advice.*`, `log.*`,
`merge.conflictstyle`, `pull.rebase`, `init.defaultbranch`, the `diff` keys `algorithm`,
`colormoved`, `colormovedws`, `context`, `indentheuristic`, `interhunkcontext`, `mnemonicprefix`,
`noprefix`, `relative`, `renamelimit`, `renames` and `statgraphwidth`, and the `format` keys
`pretty`, `numbered`, `subjectprefix` and `signoff`. No key on the list names a path, so
`diff.orderFile` and `format.signatureFile` are refused.

The guard refuses every other key, for example `include.*`, `includeIf.*`, `alias.*`,
`core.hooksPath`, `core.sshCommand`, `core.fsmonitor` and `receive.*`. It also refuses a key that
runs a program, even when a pattern matches it: `diff.external`, a key that ends in `.command`,
`.textconv` or `.cmd`, and `core.pager` with a value other than `cat`, `more` or `less`.

`git config` that only reads passes in any directory of the repository: one key alone
(`git config user.name`, a word with a `.`), the subcommands `get` and `list`, `--get`, `--get-all`, `--get-regexp`, `--get-urlmatch`,
`-l` and `--list`. A write option refuses the command, also beside a read option and in an
abbreviated form: `--add`, `--unset`, `--unset-all`, `--replace-all`, `--rename-section`,
`--remove-section`, `-e` and `--edit`. A key with a value and every other subcommand, such as
`set`, `unset`, `edit`, `rename-section` and `remove-section`, are writes too.

Git reads configuration from more places, so the guard also refuses:

- `--config-env`, and any `GIT_CONFIG*` variable in any form, `echo $GIT_CONFIG_COUNT` too.
- In front of git, any variable other than `GIT_AUTHOR_NAME`, `GIT_AUTHOR_EMAIL`,
  `GIT_AUTHOR_DATE`, `GIT_COMMITTER_NAME`, `GIT_COMMITTER_EMAIL`, `GIT_COMMITTER_DATE`, `LANG`,
  `LC_*`, `TZ`, `NO_COLOR`, `TERM` and `GIT_TERMINAL_PROMPT`.
- The git flags `--exec-path`, `--git-dir`, `--work-tree`, `--bare` and `--namespace`.
- Git in a directory outside the repository of the project. The guard follows each `cd` and `-C`
  to the effective directory of each git step. A nested repository or a submodule is refused,
  unless a plain entry of `harness.workspace.repos` names that nested repository.
  One folder that does not exist yet passes: `<main checkout>/.claude/worktrees/<name>` of a
  repository of `harness.workspace.repos`. The guard judges git there as git in the main
  checkout of that repository, so `git -C ../client worktree add -b fix-a
  .claude/worktrees/fix-a && git -C ../client/.claude/worktrees/fix-a status` runs from the
  project. A missing folder anywhere else, and one of an unlisted repository, stay refused.

## Git command shapes

A command that involves git may only be steps joined by `&&`, `;` or a newline:

- `cd <literal path>`, with no option, no `-` and no variable. The path may start with `~` or
  `~/`, never `~user`.
- One `git` command with literal arguments. Allowlisted variables may stand in front of it, and
  `-C <literal path>` is allowed. An argument may start with `~` or `~/`. It may take a heredoc whose body bash does not expand
  (`git commit -F - <<'EOF'`), `2>&1` and output to `/dev/null`.
- That git command piped into one `head`, `tail`, `grep`, `rg`, `wc`, `sort`, `uniq`, `cat`,
  `less`, `jq`, `sed -n` (with a `N,Mp` or `/re/p` script) or `awk` (with a literal program that
  holds no `system`, `|`, `>` or `@load`).
- A reader step such as `echo`, `ls`, `grep`, `diff` or `md5sum`, with literal arguments and `$?`.

Every other form is refused with one message that names these shapes: a runner (`env`, `xargs`,
`timeout`, `sudo`, `eval`, `bash -c`, ...), a compound command, a subshell, a function, a
substitution, a variable, a glob, `||`, a background `&` and redirection to a file.

A command involves git when a word has the name `git`, or when a substitution holds the word
`git`. `github`, `.github`, `repo.git`, `git@host` and a path part such as `git/refs` are other
words. So `for n in $(gh api repos/o/r/git/refs -q '.[].ref'); do echo $n; done` gets no git
check, and `echo $(gh pr view 1; git stash)` is refused.

The guard reads a command as bash reads it. In a `$( )` or `<( )` substitution, a `#` that starts
a word opens a comment to the end of the line, and the `)` after a `case` pattern closes nothing.
A heredoc delimiter is one word of quoted and plain parts: `<<'E'OF` ends at the line `EOF`, and
its body is quoted. A command that the guard cannot parse is refused when it holds `git`. A
command of more than one line is refused also when it holds a `$` or a backtick, because bash runs
each line before the line that it cannot parse.

## Ref moves, history and transports

`workspace-guard` refuses each git command that moves a branch ref without the checkout that
holds the branch:

- `git update-ref`, and `git branch` with `-f`, `-M` or `--force`.
- `git fetch` and `git pull` with a refspec whose destination is not a remote-tracking ref
  (`refs/remotes/...`), such as `git fetch . a:main` or `git fetch origin :main`. `--stdin` and
  `--refmap` bring more refspecs, so the guard refuses them too. The first operand is the
  repository, and the guard skips the value of each option that takes one (`--depth 1`).
- `git push` to a path or a `file://` URL of this repository, such as `.`, `./`, the main
  checkout or its `.git` folder.
- `git remote add` and `git remote set-url` with such a path, because a later push to that
  remote moves a ref.

`git reflog expire` and `git reflog delete` are refused in every repository. A reflog is how lost
work is found again.

`git remote`, `fetch`, `pull`, `push`, `clone`, `ls-remote`, `archive` and `submodule` may not
take an `ext::` URL, in any case: that transport runs a program. Any other remote change stays
allowed in a checkout where git may change state. A remote with a local path runs no program that
`git fetch <path>` does not run already.

`git worktree remove`, `move`, `lock`, `unlock` and `repair` may name only the worktree of the
effective directory, and that worktree must be the session's own. Each path must be the exact
path of that worktree, absolute or from the effective directory, with no `..` and no link in any
part. git also takes a short name such as `own` for `.claude/worktrees/own`, and the guard
refuses it: the refusal names the full path to write. A session may name its own worktree,
`remove` too. git 2.43 removes the worktree that the command runs in, and the removal harms no
other session.

`move` puts the worktree only in a new folder right in `.claude/worktrees` of the shared
checkout, with a name of letters, digits, `.`, `_` and `-`. The target is written with no `..`,
it must not exist, and neither `.claude` nor `.claude/worktrees` may be a link. The move must
come before any step that is not git in its command, because such a step could create the
target first.

`deny-foreign-branch-moves` refuses `git branch` with a flag that moves, renames, copies or
deletes a ref when the command names a branch that another worktree has checked out. It reads
each word after `branch` up to `--` or the end of the step: a short bundle with `f`, `m`, `M`,
`c`, `C`, `d` or `D`, or any prefix of `--force`, `--move`, `--copy` or `--delete`. It reads `-C
<path>` only between `git` and the subcommand of each git step, so `git branch -C a b` is a copy.
More than one `-C` over all git steps is refused, and so is one `-C` on a git step that moves no
ref. git counts as the base name of a word (`/usr/bin/git`, `command git`). The hook removes a
backslash and the newline after it, as bash does. Bash keeps both in a comment and in single
quotes, so the hook also reads the text with each such pair as a newline. A command that joins
lines and also holds a `#` or a single quote can mix both forms, so a git ref command in it is
refused. The hook removes quotes and backslashes from each word before it reads the word as a
flag.

## Heredocs and key names in the read guard

`bash-read-guard` scans the whole command. It exempts a heredoc body in two exact shapes only:

- `cat <<DELIM` or `cat <<'DELIM'`, to the terminal, to `> /dev/null`, or to one `> file` whose
  path is a plain relative path with no segment that starts with `.` and no script extension.
- `git commit -F - <<DELIM` or `git tag <name> -F - <<DELIM`, with the heredoc as stdin, no
  redirection and only the flags `-a`, `--all`, `--amend`, `--allow-empty`, `-q`, `--quiet`, `-s`
  and `--signoff` (commit) or `-a`, `--annotate`, `-s`, `--sign`, `-f` and `--force` (tag).

Anything else on the line cancels the exemption. An unquoted body with a `$` or a backtick is
scanned too, because bash expands it.

Bash expands no glob in the body of a heredoc with a quoted delimiter (`<<'EOF'`, `<<"EOF"`,
`<<\EOF`). The literal name scan still reads every body: a script that names `.env.production`
is refused. The glob scan skips the body of a data heredoc: the first line is `cat <<'D'`,
`cat > file <<'D'` or `tee [file] <<'D'`, with at most one more `> file` and a pipe into `head`,
`tail`, `grep`, `wc` or `cat`. Each command after the closing delimiter must be a bare `echo`,
`printf`, `true`, `pwd` or a reader of the listing list below, with no substitution, heredoc,
group or loop. So `cat <<'EOF' | wc -l` with a `/**` line passes, and so does
`cat >> notes.md <<'EOF'` followed by `ls docs | head`. `cat <<'EOF' > x.sh && ./x.sh`,
`bash x.sh` after the body and `git ls-files --pathspec-from-file=- <<'EOF'` get the body scanned,
because a later step can run the file or read the body as file names.

A program that `python3 -`, `python -` or `node -` reads from a quoted heredoc expands a glob only
through a glob or match function, or through a program or shell that it starts. So the glob
scan skips the body when the first line ends in `<<'D'` and the body holds none of these words:
`glob`, `fnmatch`, `match(`, `system`, `popen`, `exec`, `spawn`, `subprocess`, `shell`, `pty`,
`ctypes` and the dynamic imports for Python, and `glob`, `match`, `exec`, `spawn`,
`child_process`, `shell`, `fork` and a dynamic `require` or `import(` for Node. A `/**` comment or
a regex class in such a body passes. The literal name scan still reads the body, and the lines
after the delimiter are commands like any other. perl, ruby and the other interpreters keep the
full scan, because a backtick or a pipe `open` there runs a shell. A line that opens the heredoc
and holds a `#`, a backtick, `$(` or `((` keeps the whole command scanned.

A star operator of an inline Python program is no glob. The program is that heredoc body, or
the one quoted word after `python3 -c` or `python -c`, in single quotes or in double quotes with
no `\`, `$` or backtick. When the program parses as Python, the scans skip each `*`, `**`, `*=`
and `**=` operator in it, so `python3 -c 'print(2 ** 10)'` and a body with `f(**options)` pass,
also when the body starts a program. A star in a string or a comment of the program stays a
glob: `os.system('cat *.pem')` is refused. A body that does not parse, an unquoted heredoc and
every word outside the program keep the full scan.

The glob scan also skips the quoted body that a text step takes as stdin, because the body is a
message or data and no file argument. A text step is one of these:

- `git commit`, `git tag`, `git merge` or `git notes` with `-F -`, `--file -` or `--file=-`, in
  any place of the command, also after `cd` or with `-C`. A word with `stdin` or `from-file`
  cancels it.
- A program whose step holds no reader, wrapper, shell, interpreter or lister of this guard, no
  `git`, and none of `ssh`, `docker`, `podman`, `kubectl`, `make`, `tsx`, `ts-node`, `psql`,
  `mysql`, `npx`, `npm`, `pnpm`, `yarn`, `bunx`, `uv`, `uvx`, `poetry`, `pipx`, `su`, `runuser`,
  `chroot`, `nsenter`, `flock`, `script`, `expect`, `at`, `batch`, `crontab`, `pwsh` and the
  other programs of `STDIN_RUNNERS` in `hooks/bash-read-guard.py`. Such a program can write the
  body to a file, so each command after this step, on its line and after the body, is one of
  `ls`, `wc`, `cat`, `head`, `tail`, `grep`, `stat`, `du`, a checksum command, `diff`, `cmp`,
  `nl`, `echo`, `printf`, `true` and `pwd`.

The line that opens the heredoc holds one heredoc and no other `<`, no `#`, backtick, `(`, `)`,
`{` or `}`, and no `\` at its end. The command word has no quote and no `$`. The step writes no
file, and a pipe after it feeds only `head`, `tail`, `grep`, `wc` or `cat`. The lines before it
hold no quote, backslash, backtick, bracket or `#`. So `cd repo && git commit -F - <<'EOF'` with a `**bold**` line
or a `text/*` line passes. The literal name scan still reads the body, and each step outside the
body gets every check: `git commit -F - <<'EOF' && cat *.pem` is refused, and so is
`bash <<'EOF'` with a `cat *.pem` line.

Some words name no file that the command reads, so the scans skip them:

- The script of grep, rg and `git grep` (the `-e` value, else the first operand) skips both
  scans: the tool matches it against lines. A script file (`-f`), a path operand and an unknown
  option are still read. So `grep -rn '\.env' src` passes and `grep -f .env.local x` is refused.
- A sed script of only `s`, `y`, `p`, `d`, `q`, `=`, `n` and `N` commands, with plain addresses
  and the `s` flags `g`, `p`, `i`, `I`, `m`, `M` or a number, skips both scans. An `e` or `w`
  command or flag, `r`, a block, a label, `-f` and an unknown option keep the script scanned.
- The operands of `git branch`, `git tag`, `git for-each-ref` and `git show-ref` are ref
  patterns, unless the stage has `-F` or `--file`.
- A name filter of grep or rg (`--include`, `--exclude`, `--exclude-dir`, `-g`, `--glob`,
  `--iglob`) only drops files from a recursive search, which reads every file without it. So
  `--include=*` and `--include=*.ts*` pass. A filter that names a credential family by its
  literal part (`*.pem`, `.env*`) or by the start of a guarded name (`vault*` for `vault.json`),
  or that holds a bracket class, still counts.
- `ls` prints names, and `find` with no `-exec`, `-ok`, `-delete`, `-fprint` or `-fls` prints
  names. Their words skip both scans when their output, and the output of each `head`, `tail`,
  `grep`, `wc` or `cat` that a pipe feeds, reaches only the terminal or `/dev/null`. A pipe into
  any other program, a redirection to a file, `|&`, `&>`, a substitution, a group, a loop,
  `exec`, `eval`, `coproc`, `$_` and `--files0-from` anywhere in the command void this. An
  unquoted glob of `find` keeps the scan. So `ls /srv/x/*/* | head` and
  `find . -path '*ref*' | head` pass, and `ls *.pem | xargs cat` is refused.
- A `$(...)` inside double quotes is a command line of its own, so a grep script in it is a
  script too.

A sentence can end in a `.example` name, so `app/.env.example.` is the committed reference.

The guard reads a command only when it runs a reader, such as `cat`, `hexdump`, `zcat` or `ed`,
or feeds a file with `<`. A `$(<file)` or `$( < file)` counts as a reader, also inside double
quotes. `ln` is no reader: a link prints nothing, and a later read through the link name is a
read that the guard does not follow.

An env name, a `*.secret` name, `.netrc`, `.git-credentials` and each `secretFiles` name count
wherever the command holds them. A plain env file of `plainEnvFiles` does not count. A key or certificate name (`*.pem`, `*.key`, `*.p12`, `*.pfx`,
`id_rsa*`, `id_ed25519*`) counts only when it holds a `/` or names a file in the command's
directory. It counts by name alone when the command can read in another directory: `cd`, `find`,
`xargs`, a `-C` flag, `--git-dir`, `--work-tree` or `chdir`. A glob that can expand to one of the
names is refused, and the reason says that the word could match a credential file. The guard
expands braces first, and a range such as `{j..l}` reads as `*`. A bracket expression stands for
one character. A bracket that the guard cannot read as a set, such as the reversed range `e-a`
of the TOML list `["instance-agnostic"]`, reads as any one character, so such a word passes when
no credential name has its length and its other characters.
Program text puts a comma, a bracket, a brace, a parenthesis or a quote next to a glob word, as in
`subprocess.run(['cat *.pem'], shell=True)`. A shell that the program starts expands the word
alone, so the glob scan also reads each word without that punctuation.

A glob such as `*` can expand to a key name, so the name test alone refuses it. The guard then
lists the folder, as bash does, and lets the glob pass when it matches real files and none of
them is a credential file. A link counts by its own name and by the name of its target. The
guard lists the folder only for an unquoted glob in the last part of the word, with no
variable, substitution, brace or `~`. A relative glob uses the directory of its step: the guard
follows each `cd <literal path>` that stands alone between `;`, `&&` and newlines. Any other
`cd`, `pushd` or `popd`, for example in a subshell, keeps the name test for every relative glob.
With `dotglob` on, the name test stays too.

The guard lists the folder when the hook runs, so the listing counts only when no step can
change the folder or run a program before the glob expands. Every step between `;`, `&&` and
newlines must be `cd <literal path>`, a sed run with a plain script (see above) and no `-i`, or
one of `ls`, `wc`, `cat`, `head`, `tail`, `grep`, `egrep`, `fgrep`, `stat`, `du`, `md5sum`,
`sha1sum`, `sha256sum`, `diff`, `cmp` and `nl`, as a bare name. A pipe may feed only `head`, `tail`, `grep`, `wc` or `cat`. `rg`, `sort`, `uniq`,
`less` and `file` are not in the lists, because an option of each can run a program or write a
file (`rg --pre`, `sort -o`, `uniq IN OUT`, `less`, `file -C`). A `$(`, a backtick, `<(`, `>(`,
a heredoc, a background `&`, `||`, a group, an assignment and any redirection but `>/dev/null`
and `2>/dev/null` anywhere in the command void the listing, quoted patterns included. Otherwise
the name test decides.

A glob that matches no file keeps the name test. Bash then passes the word as written, but a
step before it in the same command can create a file that the glob matches when it runs. So
`cat /srv/empty/*` stays refused, and `wc -l /srv/skills/lw-land/*` passes when the folder
holds only `SKILL.md` and `land.sh`.

A variable in the last part of a path reads as `*`, so `cat ~/.ssh/$F` can read a key. When the
folder part of the word is literal (`~` and `$HOME` count as literal), the guard lists that folder.
It refuses the word when a file there that the base name can match is a credential file, and when
the folder exists but cannot be listed. A relative folder uses the directory of the command, and
a `cd`, `pushd` or `popd` in the command refuses it. So `cat ~/notes/$F.md` passes, and
`cat ./$F` is refused in a folder that holds `.env`. A folder that does not exist passes. A word
with a computed folder (`"$OUT/$F"`) and a variable with no folder (`cat $F`) pass too, because the
guard cannot know the folder.

git matches a quoted pathspec itself. An exclude pathspec (`':!x'`, `':^x'`, `':(exclude)x'`)
drops names, so the glob scan skips it. A long magic list counts as an exclude only when one
entry is exactly `exclude`: `':(top,exclude)x'` drops names, `':(top,exclude-x)x'` picks them.
Any other quoted pathspec picks names, and git matches a name that starts with `.` to it, so
`git grep x -- '?env'` is refused. Without `--`, each word after the subcommand that is no
option is a pathspec, the pattern of `git grep` included. A pattern that is no glob of a
credential name passes. Under the `icase` magic, the name test reads the pathspec in lower case.

A listing hands a reader file names that the line never shows. `ls`, `find`, `fd`, `locate` and
`git ls-files` list names, and a listing that no pattern of its own bounds reads as the glob
`*`. The guard refuses one whose names reach a reader: through a `$(...)` or backtick
substitution, a pipe into `xargs`, `parallel` or a `while read` loop, or a `find -exec` or `-ok`
action that runs a reader. So `cat $(ls -a | grep env)` and `find . -type f | xargs cat` are
refused. A glob operand of `ls`, an operand that is a file, a `find -name` test and a `git
ls-files` pathspec bound the names, and the name test reads them. A substitution whose last
stage is `wc` or a counting `grep` (`-c`, `-q`) keeps no name, so `n=$(ls | wc -l)` passes, and
a pipe into `grep` or `head` reads the names as lines, not as files.

## Limits of the guards

The guards stop accidents by cooperating agents. They are not a sandbox. Each one reads the
command text before it runs, so a script file written earlier, or a program that reads a
credential file itself, still gets through. So does a shell that reads its script from a file or
from stdin, such as `bash script.sh`, `bash < file`, `printf '...' | bash` or `. /dev/stdin`. In `bash-read-guard`, a sed `e` command or `s///e`
flag, or any interpreter, can build a file name at run time that the guard cannot see; the guard
is an accident guard, not a sandbox. Keep real secrets out of the agent's reach with file
permissions, separate users or a container.

## Git hooks

`ah install --project` writes the git hooks to `.githooks/harness/` and sets `core.hooksPath` to
the absolute path of `.githooks/` in the main checkout. Git runs a push hook in the git
directory, where a relative path does not resolve, so `push-to-checkout` needs the absolute path.

With `core.hooksPath` set in the repository, git runs no hook of a global `core.hooksPath` (from
`git config --global`) and no hook of `.git/hooks/`. So `.githooks/<name>` is a dispatcher, one
copy for each client-side hook name: `applypatch-msg`, `pre-applypatch`, `post-applypatch`,
`pre-commit`, `pre-merge-commit`, `prepare-commit-msg`, `commit-msg`, `post-commit`, `pre-rebase`,
`post-checkout`, `post-merge`, `pre-push`, `post-rewrite`, `pre-auto-gc` and `push-to-checkout`.
A harness git hook with another name gets a dispatcher too. The dispatcher is POSIX sh and runs,
in this order:

1. The hook of the same name in the global `core.hooksPath`, when that path is set and is not
   this `.githooks/` folder.
2. The harness hook of the same name in `.githooks/harness/`.
3. `$(git rev-parse --git-common-dir)/hooks/<name>`, only when no global path is set. A global
   dispatcher runs that file itself, so it never runs twice.

Each hook gets the same arguments and the same stdin. The dispatcher keeps stdin in a temporary
file, because `pre-push` and `post-rewrite` read it. A nonzero exit stops the chain with that
code, so a global `pre-push` that exits 1 refuses the push. A missing or not executable hook is
skipped. When no hook of the chain handles `push-to-checkout`, the dispatcher does what git does
without the hook: it refuses a checkout with staged or unstaged changes, else it updates the
checkout with `git read-tree -u -m`.

`harness.githooks.global` is `"run"` or `"skip"`. The default `"run"` gives the order above. With
`"skip"`, the dispatcher runs no hook of the global `core.hooksPath`. It runs the harness hook
and then `$(git rev-parse --git-common-dir)/hooks/<name>`. Use `"skip"` in a repository where a
global hook of the machine must not run, for example a global `pre-commit` of another toolchain.

```toml
[harness.githooks]
global = "skip"
```

The dispatcher is a shell script and reads no TOML. So `ah install --project` writes the value
to the git config key `harness.globalHooks` of the repository and prints
`set harness.globalHooks <run|skip>`. The dispatcher reads the key with
`git config --get harness.globalHooks`. An unset key and each value other than `skip` read as
`run`. `git config --get` reads every scope, so a user can also set the key in the global git
config. `ah check` prints `harness.globalHooks differs` and exits 1 when the stored value is
not the config value. Another value of the config key fails `ah install`, `ah check` and
`ah selftest` at exit 1:
`config key harness.githooks.global must be "run" or "skip", not '<value>'`.

`ah selftest` proves both values with the case `global-hooks`, when the install has a git hook.
It copies the installed dispatcher into a scratch repository with a scratch global git config.
The hooks of the machine never run. Each run makes one commit in a worktree and one push to the
checkout of `main`, and counts the runs of `pre-commit`, `prepare-commit-msg`, `commit-msg`,
`post-commit`, `pre-push` and `push-to-checkout`:

| Result line | Passes when |
|---|---|
| `ok   global-hooks git a plain global hook with run` | Each global hook runs once, and no hook of `.git/hooks/` runs. |
| `ok   global-hooks git a plain global hook with skip` | No global hook runs, and each hook of `.git/hooks/` runs once. |
| `ok   global-hooks git a global hook that runs .git/hooks with run` | Each global hook and each hook of `.git/hooks/` runs once. |
| `ok   global-hooks git a global hook that runs .git/hooks with skip` | No global hook runs, and each hook of `.git/hooks/` runs once. |

A failed line gives the counts, for example
`the global hooks ran: pre-commit 1, pre-push 1; expected none`.

| Git hook | Id | What it does |
|---|---|---|
| `push-to-checkout` | `push-to-checkout` | Lands `git push . HEAD:<branch>` into the checkout that holds the branch. It refuses, and changes nothing, when a file the landing writes is uncommitted there with content that differs from HEAD and from the pushed commit, or when an untracked or ignored path is in the way of a file the landing adds (the same path, a file where a folder comes, or a folder where a file comes). Git alone writes over an ignored path. A file that already holds the content of the pushed commit, in the index or in the working tree, is the landing's own and lands. An index entry staged to the pushed commit over a working tree file that still holds HEAD goes back to HEAD first, so the landing writes the file too. |
| `commit-msg` | `commit-msg-strip` | Runs `strip_commit_trailers.py`, which takes agent attribution trailers and credit lines out of the message. It never blocks a commit. |
| `post-commit` | `noreply-identity` | Off by default. Rewrites the author and committer of a new, unpublished commit to the `users.noreply.github.com` address. With it on, `lw-land` stops at exit 5 on a branch commit without that address, and gives its own merge commit the address. |

`strip_commit_trailers.py` also gives `strip(message)` and `carries(message)` to a test that
checks the history, so the hook and the check apply the same rules.

### The commit-msg rules

The rules of `strip_commit_trailers.py` key on the shape of an attribution, so a new wording of a
client default still matches. An attribution is a trailer whose key or value names Claude, a
credit sentence, a session link or an `@anthropic.com` address.

The `commit-msg` hook runs `strip` over the message file and edits it. It never rejects a commit.
A reject costs the author a retry and removes nothing, and a generator that writes the trailer
from a template fails again on each retry. A project test runs `carries` over the history,
because `git commit --no-verify` skips every hook. Both read `RULES`. A check stricter than the
hook fails a commit that the hook already cleaned. A check looser than the hook lets through what
the hook takes out.

A rule can only be explained with the text that it bans. The module, the rule file, the test and
a commit message about them write `Co-Authored-By:` and `Claude-Session:` in prose, and `strip`
must keep each of them byte for byte. A commit body can also cite a `.claude/...` path. So:

- Every inline rule needs a value after the key. A bare key does not match. An inline rule on
  `Claude-Session[ \t]*:[ \t]*\S+` would take a backtick out of a message whose token after the
  colon is a backtick and a comma, not a URL.
- No line rule reads the subject, so a rule never deletes the summary line.
- A trailer value that only names a path (`.claude/rules`) is no attribution. `IDENTITY` is the
  shape of an attribution: an address, a product link or a model name.
- The rule on the value reads only the trailer block, as git defines it: the last paragraph, with
  every line `Key: value`. Without that limit, a body line such as `Default: claude-opus-5` is
  deleted, and no history check sees the loss, because the line names a model.

To find a rule that takes too much, run the rules over a commit history. Assert that every line
they take holds `claude`, `anthropic`, `co-authored` or the robot emoji. This check is coarser
than the rules on purpose, so a regex that takes prose fails it.

## Rules

| Rule | File | Covers |
|---|---|---|
| `anti-slop` | `rules/anti-slop.md` | Every file |
| `git-workflow` | `rules/git-workflow.md` | Every file |
| `secrets` | `rules/secrets.md` | Every file |
| `spec-format` | `rules/spec-format.md` | `docs/specs/**`, `docs/superpowers/plans/**` |
| `operator-report` | `rules/operator-report.md` | Every file |
| `codex` | `rules/codex.md` | `AGENTS.md`, `.codex/**` |
| `core-principles` | `rules/core-principles.md` | Every file |
| `instance-agnostic` | `rules/instance-agnostic.md` | Every file |
| `code-limits` | `rules/code-limits.md` | Every file |

The rules install to `.claude/rules/lw/`. They hold no project fact: a rule names the config key
and the `ah config get` command instead, for example `harness.baseBranch`. A rule with paths
loads in Claude Code only for a file that matches. `[harness.rules.paths]` gives a rule other
paths, and `ah rules` prints the size of the rules that load in every session (see "Rule sizes
and scopes" in `docs/install.md`).

## Manifest format

`harness.toml` keeps one table per item. Paths are relative to the folder of the manifest.

```toml
[[hook]]
id = "bash-read-guard"
summary = "Refuse a shell reader of a credential file"
events = ["PreToolUse"]          # SessionStart, UserPromptSubmit, PreToolUse, PostToolUse, Stop
matcher = "Bash"                 # tool events only
script = "hooks/bash-read-guard.py"   # .py or .sh; the event name is argument 1
files = ["hooks/inject-memory.py"]    # more files the hook loads from beside itself
timeout = 60
codex = true                     # false: Claude Code only
default = "on"                   # or "off"

[[hook.fixture]]                 # read by ah selftest
tool = "Bash"                    # or Read, Edit, Write; or prompt = "..." for UserPromptSubmit
command = "cat .env.local"
expect = "deny"                  # deny, ask, block, context or silent
contains = "credential file"
decoy = true                     # the payload names a foreign checkout; its hook copy must not run

[[rule]]
id = "spec-format"
summary = "Spec format and rendering"
file = "rules/spec-format.md"
paths = ["docs/specs/**"]        # empty means every file
# agentsCovers = "every file"    # optional: the Covers cell of the AGENTS.md block

[[skill]]
id = "lw-spec-write"
dir = "skills/lw-spec-write"

[[githook]]
id = "commit-msg-strip"
summary = "Take agent attribution trailers out of a commit message"
name = "commit-msg"
script = "githooks/commit-msg"
files = ["githooks/strip_commit_trailers.py"]
```

A fixture runs on UserPromptSubmit when it holds `prompt`. A tool fixture runs on PreToolUse, or
on PostToolUse for a hook that has no PreToolUse event. A `deny` fixture passes on a PreToolUse
deny or on exit 2 with the reason on stderr.
