# The verdicts and budgets of the goal-spec Stop hook

`ah` below means the command that [SKILL.md](SKILL.md) names.

The `goal-spec` Stop hook reads the audit, git and the transcript records: the tool calls
since its last hold, and the last reply when a row waits on the operator. It takes no instruction
from the chat.

At each turn end the hook judges the goal against the local base branch:

| Verdict | Turn |
|---|---|
| `no-audit` | Held: no saved audit. Run `/lw-spec-audit`. |
| `stale-audit` | Held: no row waits, and the whole audit needs a fresh pass. The spec has a newer commit, the base branch moved more than `specs.carryMaxCommits` commits since a row was read, or git cannot find a read commit. Run `/lw-spec-audit`. |
| `rows-touched` | Held: a move of the base branch changed a line or a file that a `done` row cites. The hold names each row and the files that touched it. Run the partial pass `/lw-spec-audit <spec> --rows <IDs>`. |
| `unauthored-audit` | Held: no `spec-audit` reviewer file backs the rows. A fresh reviewer audits again. |
| `open` | Held: rows at or below the goal level are `partly`, `missing`, `branch-only` or `uncommitted`. Build, land, audit. A stale audit with such rows gives `open` with the note "the audit read an older base commit". |
| `review-owed`, `review-unverified`, `review-rejected` | Held, with `--codex` only. See section 7 of [SKILL.md](SKILL.md). |
| `review-capped` | Ends: five Codex passes. Report the open findings. |
| `push-owed` | Held, at level `pushed` only: origin lacks the base branch. Push it. |
| `blocked-unasked` | Held: rows are `blocked`, or open at a level above the goal level. Those rows wait on the operator. End the turn with one question that names each of their IDs. |
| `blocked-asked` | Ends: the last message names every waiting ID. The goal parks as `waits-on-operator`. |
| `agents-running` | Ends: agents or background jobs still run, and their notifications wake the session. |
| `met` | Ends: every row is closed. The goal is finished. |

A move of the base branch that changes no line and no file that a `done` row cites keeps the audit
fresh. The hook judges the rows as they are and holds no turn for the move. `ah spec goal status`
prints `audit: carried from <read> to <head>, <n> commits, no row touched`, or the touched rows.

The waiting set of a verdict is its open IDs, its blocked IDs, the touched rows, the open rows above
the goal level and the open Codex findings. Progress is a waiting set that is a strict subset of the smallest set
seen. A `rows-touched` set that is no subset of that set becomes the smallest set, with no refill,
so a partial pass that closes some touched rows is progress. Commits of other sessions and a moved
base branch are no progress. A verdict that names
the next step and no rows (`stale-audit`, `review-owed`, `review-unverified`, `push-owed`) is never
progress and spends a budget of its own.

Each waiting set has a budget of 8 work holds. A hold is a work hold when the session made a tool
call since the last hold. A stop with no tool call since the last hold spends the rest of the
budget. When the budget is spent, the hook holds once for a plain report: name each waiting ID and
what blocks it. The next stop parks the goal as `no-progress`.

A goal also parks as `hold-cap` after 30 holds in total. It parks as `idle` 48 hours after its
start or its last progress. A parked goal holds no turn. The hook still judges it at each stop and
prints nothing. It wakes to `active` with a fresh budget when an audit shows a strict subset of the
waiting set at parking, or of the smallest set seen. A goal file with the old status `stuck`
reads as parked for `no-progress`.

The idle check reads the hold records of a Claude Code transcript. A Codex session has none, so
there each stop counts as work, and only the budget and the cap end the loop.

`ah spec goal status` prints the parked reason, the holds spent on the current waiting set, the
holds in total and the time of the last progress.
