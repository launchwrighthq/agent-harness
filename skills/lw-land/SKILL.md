---
name: lw-land
description: Use when the user asks to land, merge locally, or put a finished branch on the local base branch. Runs the land command from the branch's worktree, which merges the base in, runs the gate and updates the base checkout. Never pushes to origin.
---

# Land on the local base branch

`ah` below means `python3 .claude/agent-harness/bin/ah`. With only a global install, it is
`python3 ~/.claude/agent-harness/bin/ah`.

Read `.claude/rules/lw/git-workflow.md`. A request to land allows the task commits and the local
merge. It does not allow a push to origin, a deploy or an account action.

## Before you land

Landing is the last step, never a test runner. Never land to see whether a test passes, and never
repeat a landing to rerun a failed file. Pick the command by the situation. `<gate>` is the value
of `harness.gateCommand`, and `<test>` is the value of `harness.testCommand`.

| Situation | The gate is `devbox verify` | Any other gate |
|---|---|---|
| See what a change selects, and why | `<gate> --plan` | The plan command of the test runner, when it has one. |
| Rerun the failed files of the newest gate | `<test> --failed` when `<test>` is `lw test`, else `devbox probe --record <files>` | `<test>` on the failed files. |
| Run one step | `<gate> --step <name>` | The command of that step. |
| Prove the task done, once | `<gate>` | `<gate>` |
| Land, once the gate is green | `harness.landCommand` | `harness.landCommand` |

Start `devbox` by the path that `<gate>` names, such as `node_modules/.bin/devbox`. An empty value
means that the project has no such command.

## Steps

1. Read the facts:

   ```bash
   ah config get harness.baseBranch
   ah config get harness.gateCommand
   ah config get harness.testCommand
   ah config get harness.landCommand
   ah config get harness.land
   ```

   An empty gate command stops the land command in the mode `full`. Ask the user for the gate,
   or for a landing without it.
2. Work from the task branch's own worktree. When there is none, make it with
   `ah worktree add <name> [--from <ref>]`: it creates `.claude/worktrees/<name>` of the main
   checkout on the new branch `<name>`, from `harness.baseBranch` by default, and prints the path.
   Read `git status` and the staged diff, then commit only the paths of the task. Never sweep up
   a peer's change.
3. Run the land command (`harness.landCommand`, by default
   `bash .claude/skills/lw-land/land.sh`). It merges the base branch into the branch, runs the
   gate, and pushes HEAD into the checkout of the base branch through the `push-to-checkout` git
   hook. It waits for a peer's dirty file. It does not wait for an untracked or ignored file in
   the way, and it deletes only one that is identical to the committed copy.
   With `removeWorktree = true`, start it from the base checkout in a subshell, so that your
   shell keeps a folder when the landing removes the worktree:
   `cd <base checkout> && (cd <worktree> && bash .claude/skills/lw-land/land.sh)`. A shell that
   sits in the removed worktree fails its next command with `getcwd` and exit 1, after a landing
   that exited 0. The `land: exit 0` line under `continue in` is the exit of the landing.
4. Read the exit code and the `is consistent` line, which proves the checkout took the landing.
   The `gate: mode <name>` line names the gate that ran. Report that mode.
   Each `page:` line links the page of a landed spec in the base checkout. Report that link, not
   the worktree link, because the worktree page goes away with the worktree.
5. When a `(red on the merged base too)` line names files, report them: the gate was red, and
   the landing added none of its failures. When `flaky:` lines name files, report them: each
   file failed, then passed a retry in the gate or the rerun on the same tree, and the landing
   went on. When `gate file changed:` lines name files, report each one: the landing changed what
   decides whether a later change passes. The landing went on.
6. After a landing, the branch and its worktree stay. Run the `lw-branch-audit` skill to see
   whether they are safe to delete. Delete only what the user names. `ah worktree remove <name>`
   keeps the branch, and removes the worktree when no tracked change and no commit would be
   lost. It deletes untracked files with the folder. With `removeWorktree = true`, the land command
   removes the clean worktree and the landed branch itself. Its last line is then
   `continue in <base checkout>`: run each later command from that folder. A `worktree: ... stays`
   line gives the reason when the worktree stays.

| Exit | Meaning | What to do |
|---|---|---|
| 0 | landed | Report level `merged`. |
| 2 | the gate is red | Read the lines of the failed steps, then the output of the explain command, then the log tail. Never run the full gate or a full step again only to read its output: read `devbox result --log <step>`, then run the command of the `land: rerun the failed files:` line. For unfinished files, run the command of the `land: rerun the gate on the same tree` line, which resumes them. Without devbox, reproduce the failing check with `harness.testCommand` on the failed files. Fix it, land again. |
| 3 | a merge conflict, or the after-merge command failed | Resolve it in the worktree, commit, land again. |
| 4 | the push did not land | Report the paths it names and wait for that session. |
| 5 | this checkout cannot land | Do what the message says (commit first, git config, gate command, gate mode, commit address, attribution trailer). |

## Options

Each key sits in `[harness.land]` of `.agents/harness.toml`. An empty value turns it off.

| Key | Default | Effect |
|---|---|---|
| `greenToken` | `""` | The gate is green only when it exits 0 and one line of its log equals this text. |
| `greenPattern` | `""` | An extended regular expression (`grep -E`). The gate is green only when it exits 0 and one line of its log matches it. Use it for a green line with a part that changes, such as a duration. With `greenToken` set too, both must hold. A bad pattern stops the landing at exit 5. |
| `probeCommand` | `""` | On a red gate, the land command reads the `verify: failures <json>` record of the log with `ah land-results`. It runs this command on the failed files in a worktree at the merged base. When every file fails there too, the landing goes on. |
| `afterMerge` | `""` | A command that runs after the merge. Its changes to tracked files go into the merge commit. |
| `overlapExclude` | `[]` | Paths that do not count when a base move decides whether a green gate carries over. |
| `gates` | `{}` | A table of gate modes: each key is a mode name, and its value is the gate command of that mode. `harness.gateCommand` is the mode `full`. The names `full` and `none` are not allowed as keys. |
| `defaultGate` | `"full"` | The mode that a landing runs when `LAND_GATE` is unset or 1. |
| `gateFiles` | `[".github/workflows/**", ".agents/harness.toml"]` | Path globs of the files that decide what passes. The land command prints `land: gate file changed: <path>` for each one that the landing changed. The landing goes on. |
| `explainCommand` | `""` | On a red gate that stops the landing, this command runs in the worktree root with `LAND_GATE_LOG` set to the path of the gate log. The land command prints its output before the log tail. Its exit code does not change the exit code of the landing. |
| `removeWorktree` | `false` | With `true`, a landing that succeeded removes its clean branch worktree and deletes the landed branch as its last step, then prints the base checkout to continue in. A worktree with a changed, untracked or unrebuildable ignored file stays, and so does the main checkout. |

The dials are environment variables: `LAND_ATTEMPTS` (3), `LAND_PEER_TRIES` (10),
`LAND_PEER_WAIT` (60 seconds), `LAND_GATE` (1) and `LAND_TARGET` (the base branch).
`LAND_GATE` takes 1 (the mode of `defaultGate`), a mode name, or 0 (the mode `none`).

The gate command gets `LAND_MERGED_BASE` (the commit of the merged base) and `LAND_ROOT` (the
worktree root). A green gate leaves a mark per tree and mode. A `full` mark covers every mode.
Another mark covers its own mode only. An unknown mode stops at exit 5 with the list of modes.

On each red gate, the land command prints one line per failed step of the
`verify: failures <json>` record: the step, its exit code and its failed files. A log with no
valid record gives the line `gate: the log has no result record`.

A red gate whose log holds a valid record runs once more on the same merged tree, with no new
merge. A gate such as `devbox verify` then carries the passed steps and runs only the failed
files. This rerun counts as one attempt of `LAND_ATTEMPTS`. A log with no valid record skips
it. After a red rerun, `probeCommand` reads the record of the rerun.

A devbox gate that is red at retried steps only does not run again on the same tree. A retried
step has `runner=` and `retry=1` in `.devbox/steps`, and devbox retries its failed files inside the
gate. The land command then prints
`land: gate: red at retried steps only, so it does not run again on the same tree`. This needs a
devbox client with the `flaky` command. With an older client, or another gate, each red gate with
a valid record runs again.

After a green devbox gate, the land command prints `land: flaky: <step> <file>` for each flaky
file of that run.

| Rerun | The land command |
|---|---|
| green | Prints `land: flaky: <file>` for each file that failed first, and lands. When the gate has no devbox record, or the client has no `flaky` command, it also appends each file to `<git common dir>/land-gates/flaky.log` with the date and the commit. |
| red, and the base moved | Merges the base again. |
| red, and the base did not move | Stops at exit 2. The line `land: rerun the failed files: devbox probe --record <files>` names the failed files of the last record. The line `land: rerun the gate on the same tree for the unfinished files <files>: <gate command>` names its unfinished files, which `devbox probe` refuses. |

`devbox result --failed-files` prints the failed files of the newest gate, then each unfinished
file with the suffix ` (unfinished)`. Pass only the lines without the suffix to `devbox probe`.

The land command needs `receive.denyCurrentBranch = updateInstead`, `core.bare = false` and an
absolute `core.hooksPath` that holds the `push-to-checkout` hook (the dispatcher, with the
harness hook in `harness/`). `ah install --project` sets the first and the last. The message of the land command names the command for each missing one.
With the `noreply-identity` git hook on, every branch commit must carry the noreply address.
With the `commit-msg-strip` git hook on, the default, no branch commit may carry an agent
attribution trailer. The land command checks each message with `carries` of the hook's
`strip_commit_trailers.py`, prints `land:   <short hash>  <rule id>` for each hit and stops at
exit 5. Amend or rebuild those commits: the hook strips the trailer when git writes the message
again. `harness.disable` with `commit-msg-strip` turns the check off.

Never stash, restore or delete a peer's file, never move the base branch with `update-ref` or
`branch -f`, and never switch the base checkout to another branch. Set `LAND_GATE=0` only when the
user asks for a landing without the gate, and say in the report that the gate did not run.
