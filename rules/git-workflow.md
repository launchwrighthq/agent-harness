# Git workflow

- **Commit and push only when the user asks.** On the default branch, create a branch first.
- **Conventional commits:** `type(scope): summary` (`feat`, `fix`, `refactor`, `chore`, `docs`,
  `test`), imperative mood, present tense.
- **One logical change per commit.** Do not mix a refactor with a fix.
- Do not pass `--no-verify` past the git hooks without a reason you state.

## Several sessions share one checkout

Other sessions work in this repository at the same time, and you cannot see their work.

- **Work and commit in your own worktree:** `<repo>/.claude/worktrees/<name>` and nowhere else.
  `python3 .claude/agent-harness/bin/ah worktree add <name> [--from <ref>]` makes one on the new
  branch `<name>` and records your session as its owner, `ah worktree claim <name>` takes one
  that has no owner, and `ah worktree remove <name>` removes one that would lose no tracked change
  and no commit. Run a removal after `cd <main checkout> &&`: a shell that stands in a removed folder
  ends with exit 1. The `worktree-path-guard` hook refuses a `git worktree add` at another path.
- **Land with the `lw-land` skill** from the worktree that holds the branch. It merges the base
  branch in, runs the gate, and pushes into the checkout of the base branch through the
  `push-to-checkout` git hook. No step is the user's.
- **Landing is the last step, never a test runner.** Before it, run failed tests with
  `harness.testCommand` and prove the task done once with `harness.gateCommand`. The `lw-land`
  skill holds the command for each situation.
- **The base branch** is `harness.baseBranch`. Read it with
  `python3 .claude/agent-harness/bin/ah config get harness.baseBranch`.
- Run `git fetch` before you conclude anything about a remote branch.

## What the hooks refuse

The `workspace-guard` hook holds these stops in every permission mode, bypass included.

Always refused:

- **`git stash`.** Every worktree shares one stash stack.
- **`git add -A`.** Stage named paths, then confirm that every staged path is yours.
- **`git checkout -- .` and `git restore .`,** or either one with a folder. Name the file:
  `git restore src/a.ts`.
- **A move of a ref alone** (`git update-ref`, `git branch -f`). The checkout keeps its old index
  and files, and a peer then commits the reverse of the work.

Refused only when work would be lost:

| Command | Refused when |
|---|---|
| `git reset --hard`, `git checkout -f`, `git switch --discard-changes` | A tracked file has a change that no commit holds. |
| `git worktree remove --force` | A tracked file of that worktree has a change that no commit holds, or its detached HEAD holds a commit that no ref holds. |
| `git branch -D` | The branch holds a commit that no other branch, tag or remote branch holds. |

A staged new file counts as tracked. An untracked or ignored file never blocks a command, so
`git add` a new file that you want to keep. The refusal names what would be lost. Commit it, or drop
it by file name. A session cannot remove the worktree of another live
session, nor one whose submodule holds work that is only there.

`gh repo delete` asks the user first. In `claude -p` and in Codex it is refused. The hooks stop no
other outside action, so the rule on hard-to-undo steps in `core-principles.md` decides there.

## Levels of done

`built` is green on a branch. `merged` is on the local base branch. `pushed` is on origin.
`deployed` is on an environment. `proven` is a reading from production. A request to merge
locally allows the task commits and the landing. It does not allow a push to origin.
