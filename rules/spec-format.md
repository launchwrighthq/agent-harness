# Spec format

The spec folders are `specs.dirs` of `.agents/harness.toml`, by default `docs/specs/` only. A
folder whose last part is `plans` holds implementation plans. Read them with
`python3 .claude/agent-harness/bin/ah config get specs.dirs`. Keep an existing document where it is
when you revise it. A new file name starts `YYYY-MM-DD-`. Each document is Markdown with a
descriptive H1, a `Date:` line and a `Status:` line.

Active statuses are `draft`, `approved`, `in-progress`, `analysis` and `blocked`. Settled
statuses are `implemented`, `superseded-by`, `abandoned` and `answered`. A settled status carries
its evidence or its successor path on the status line. The renderer refuses any other status.

`specs.kinds` can give a spec folder the kind `qa`, for example `docs/qa/`. That folder holds
disposable QA reports, rendered by the same renderer with the QA REPORT badge. A QA report takes
`untested` or `tested`, and no other status, and needs no Done means table. It is never archived:
delete a report that is done.
The audit and the reconcile commands leave the folder out. Keep the folder out of git when the
reports are scratch notes.

A spec folder can sit in a nested git repository inside the project, such as `private/specs`.
Commit a spec there in that repository, on its own branch, with no worktree:
`git -C private add <path>`, then `git -C private commit`. A worktree reaches the folder through a
link at the same path, so stage named files only. A public clone without that repository has no
such spec folder, and `ah spec check` prints `no spec folder on disk: <folder>`.

Start a new specification from `.claude/skills/lw-spec-write/skeleton.md` and keep its sections
in order: numbered subsections, an Exclusions list, a Decisions table (`ID | Decision | Why |
Rejected`), Risks, Open questions (`ID | Question | Default until answered`), an Amendments
section after Delivery, then Done means. A subsection details one decision, and
its table row stays short. Name the exact earlier row that a new decision supersedes.

Spec prose follows `.claude/rules/lw/anti-slop.md`:

- One idea per sentence: 20 words or fewer for an instruction, 25 for a description.
- One word per concept. Active voice, present tense. Three or four sentences per paragraph.
- No em dashes, no binary contrast, no puffery, no filler, no summary ending.
- A table for a set of cases, a numbered list for an ordered procedure.
- Code, identifiers, paths, commands and quoted user words stay as they are.

A new specification ends with a Done means table: `ID | Requirement | How to check it | Level`.
Use stable R and D IDs, and A IDs for user amendments. A row describes observable behavior. The
levels come from `.claude/rules/lw/operator-report.md`.

## Render

```bash
python3 .claude/agent-harness/bin/ah spec render <spec folder>/<file>.md
```

The page goes to the page folder of the source's spec folder (`specs.out`, default `dist`), for
example `docs/specs/dist/<name>.html`. Keep the page folder out of git. A page therefore exists
only in the checkout that rendered it.

Link a page by the path that the hook or the land command prints. Never change a worktree path
into the main checkout path by hand. The `render-spec` hook renders a changed source on Write and
Edit and at the end of a turn. At the end of a turn it also checks each page link in the reply. It
renders a missing page whose source is in that checkout, else it holds the turn. The hook renders
with the project extensions of `specs.extensions`, and adds each `note:` and `warning:` line after
the page link.

The source is standard CommonMark with GitHub tables and strikethrough. Raw HTML, indented code
and headings by underline stay off, so they render as text. Every other construct reads as
CommonMark reads it, except that a line `N. text` ends the paragraph above it for any number `N`.

The Launchwright dialect adds two forms. A fence whose first word names a block kind renders that
kind: `telegram` for a bot chat, `device` for a layout from `assets/` in device frames. An inline
mark such as `:kbd[Ctrl+C]` or `:badge[beta]{tone="warn"}` renders inside a sentence. Every code
block gets a copy button, and a known language gets colours too. Adjacent fences with a `[Label]`
form one group with tabs. `.claude/skills/lw-spec-write/dialect.md` gives each form.

`ah spec compat --all` compares each old spec under the v0.8.4 parser and the current engine. A
lost word or a refusal is a finding, and the command exits 1. A changed construct count is a
`note:` line for a person to read, and only notes exit 0.

Images and videos under the spec folder's `assets/` render. A `mermaid` block renders as a
labelled code block. An image with no file refuses the render. With
`specs.missingAssets = "placeholder"` it renders as a box and a warning.
