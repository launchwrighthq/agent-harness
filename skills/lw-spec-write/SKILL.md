---
name: lw-spec-write
description: Use when the user asks to write, draft or revise a specification, a design or an implementation plan, when a spec render is refused, or when an old hand-written HTML spec needs converting to Markdown. Writes the Markdown source with observable acceptance criteria and renders the review page. Not for checking whether a spec is built, which is lw-spec-audit.
---

# Write a spec

`ah` below means `python3 .claude/agent-harness/bin/ah`. With only a global install, it is
`python3 ~/.claude/agent-harness/bin/ah`.

Read `AGENTS.md`, the rules it lists, and `.claude/rules/lw/spec-format.md`. Read the current
implementation before you describe a gap or propose a new subsystem. Read the newest spec of the
same subject, and name the earlier spec that a new design continues or replaces.

The project notes come from the adapter folder (`ah config get harness.adapterDir`). Read
`<adapterDir>/spec-write/` when it exists. It lists the wiring rows of the project, such as
translation files, infrastructure and command versions. When it is missing, use the generic rows
of step 4.

## 1. Where it goes

The spec folders come from the config. Read them first:

```bash
ah config get specs.dirs
```

A folder whose last part is `plans` holds implementation plans. Each other folder holds
specifications. The usual paths are `docs/specs/YYYY-MM-DD-<slug>.md` for a specification and
`docs/superpowers/plans/YYYY-MM-DD-<slug>.md` for an implementation plan.

Keep a destination and a format the user named. Start a new specification from
[skeleton.md](skeleton.md), and keep its section order. Do not move an existing spec only to give
it the new format.

The source is Markdown and the page is generated. Each spec folder has an `assets/` folder for
images, an `archive/` folder for settled documents (`ah config get specs.archive`) and a page
folder (`ah config get specs.out`, default `dist`), which stays out of git.

## 2. Procedure

1. State the problem and the proposed behavior first. Cover scope, inputs, outcomes, failure and
   recovery, persistence and user controls where they apply.
2. Keep apart the current implementation, the proposed change, the synthetic checks and the live
   qualification. A mock that passes or a configured driver name does not prove a capability.
3. Give each decision and requirement a stable ID. End with a Done means table:
   `ID | Requirement | How to check it | Level`.
4. Consider migrations, env examples, infrastructure, documentation, console and API wiring, and
   each row of the adapter notes. Add a row for each one that applies, and name no other.
5. Record a scope change from the user as an amendment row (A1, A2) before you build on it. Write
   the date the user asked. Only the user defers a requirement.
6. Quote the words of the user that started the spec in "What the user asked". Put each question
   you cannot answer in the Open questions table, with the default that holds until the user
   answers.
7. Give each decision row its reason and the option it rejects.
8. Date each measurement: "4.2 s on <YYYY-MM-DD>". A number with no date is a claim.
9. Render the page and check it.

A draft stays `draft` until the user accepts it. An approved design does not allow a commit, a
push, a deploy or a real account action by itself. A request for a spec does not allow you to
build it.

`ah config get specs.commit` decides the commit of a spec:

- `ask` (the default): when the user approves a spec, ask whether to commit it, unless the user
  already allowed the commit.
- `auto`: commit right after you write or revise a spec, with no question. Stage the source,
  each file of its `assets/` folder that the spec names, and each file under `assets/` that a
  board of the spec links with an `<image>` element. Stage by path, and commit only those
  paths: `docs(spec): <summary>`. On the base branch (`ah config get harness.baseBranch`), make a
  branch or a worktree first, as the git workflow rule says. Never push. The spec stays `draft`
  until the user accepts it: the commit is no approval.

The spec-format rule covers a spec folder of kind `qa` and a spec folder in a nested git repository,
such as `private/specs`.

## 3. The header block

```
# <Title>

Date: 2026-08-18
Status: draft
```

- `Date:` and `Status:` are required.
- `Status:` takes one value of the vocabulary in `.claude/rules/lw/spec-format.md`. It may carry
  prose after the value. `superseded-by` keeps its path, and the path must resolve.
- An `in-progress` status names the missing part, and a branch or a date:
  `Status: in-progress - R4 and R7 open, branch feature-a`.
- A `Status note:` paragraph under the header records where the code went wider or narrower than
  the text, and the earlier account of the status when a reconcile changed it.

Write this four-line form for a new document. [dialect.md](dialect.md) gives the optional fields
and the older shapes.

## 4. Done means

The last numbered section is `## N. Done means`, with one table:

```
| ID | Requirement | How to check it | Level |
|---|---|---|---|
| R1 | A full cache evicts its least recently used entry. | A test fills it and adds one. | merged |
```

- One row per requirement. Reuse the decision IDs (`D1`) where they exist. Number other rows
  `R1`, `R2`.
- A row states what must be true, never where the code sits. "`seed --reset` is gone from the
  parser" is a code shape. "`seed` refuses `--reset`" is the behavior, and the behavior is the
  row. A reviewer who holds a shape holds it exactly, and that costs review passes.
- The level is one rung of `.claude/rules/lw/operator-report.md`: `built`, `merged`, `pushed`,
  `deployed` or `proven`.
- A row never asks the code to name it. Do not write "a code comment names this row". A gap
  that the spec keeps open gets one marker line, `lw-gap <ID>: <removal condition>`, and the row
  names that condition. `ah lint --changed` reports every other spec reference in a comment.

`/lw-spec-audit` reads this table and checks each row against the base branch. `/lw-goal-spec`
holds the turn until that audit has no open row. A requirement that lives only in the chat
reaches neither.

## 5. Images and diagrams

Put the file in the `assets/` folder of the spec folder, and reference it relatively:

```markdown
![Entity diagram of the order model](assets/order-model.svg)
```

- The image file must exist. A `data:` URI refuses to render.
- A diagram is an `.svg` or `.png`. A `mermaid` block renders as code, not as a drawing.
- A spec that adds or changes a screen, a state, a dialog or a flow needs a picture. Load
  `/lw-spec-mockup` and draw the board before the spec goes to review.
- A bot exchange goes in a `telegram` block, and an HTML layout in a `device` block (section 6).
- [dialect.md](dialect.md) covers videos, wide figures and a hand-written `.html` page.

## 6. The dialect: code, chats and device frames

The source is standard CommonMark with GitHub tables and strikethrough, plus a small Launchwright
dialect. Raw HTML renders as text. Give each code fence its language word, such as `ts` or
`console`.

Read [dialect.md](dialect.md) before you write a code block with a title or tabs, a key cap or a
badge, a `telegram` or `device` block, or text in several languages. It also covers project
extensions and `ah spec compat`. Run `ah spec render --strict` before a spec lands, so no warning
reaches the base branch.

## 7. Render and hand back the page

The `render-spec` hook renders a spec on Write and Edit, and at the end of the turn for a file that
a shell command wrote. To render by hand:

```bash
ah spec render <spec folder>/<file>.md
```

End the turn with the `file://` link on a line of its own, again after every revision. Never type
the link. After a landing, give the link that the land command prints.

`ah spec render --all` renders every source of every spec folder and exits 1 when one is refused.
`ah spec check` checks the folder layout: settled documents only in the archive, every
`superseded-by` path and spec pointer resolves, and no asset that no document names.

The page costs about 1.6 to 3.4 times the tokens of its source, so read and search the Markdown.

## 8. When a render is refused

[render-errors.md](render-errors.md) gives the cause and the fix of each refusal and each
`warning:` line.

## 9. Convert an old hand-written HTML spec

Follow [convert-html.md](convert-html.md). Convert only a page with no mockup.

## 10. Settle a document

A settled status names its evidence on the same line:

```
Status: implemented - `src/orders/evict.py` holds the cache, landed as `feat(orders): evict`.
```

A document with one unbuilt part is not settled: it stays `in-progress`. Settle, archive and
repoint in one change with `/lw-spec-reconcile`.

## 11. Report

Give the source path and the `file://` link of the rendered page. Writing a spec does not mark a
requirement done: `/lw-spec-audit` checks the build later.
