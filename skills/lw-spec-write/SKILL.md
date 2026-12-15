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
specifications. With the default config:

| Document | Path |
|---|---|
| Specification | `docs/specs/YYYY-MM-DD-<slug>.md` |
| Implementation plan | `docs/superpowers/plans/YYYY-MM-DD-<slug>.md` |

`ah config get specs.kinds` can give a folder another kind. A folder of kind `qa` holds QA
reports: its statuses are `untested` and `tested`, it has no archive, and the audit skips it. A
QA report needs no Done means table. Delete a report that is done.

Keep a destination and a format the user named. Start a new specification from
[skeleton.md](skeleton.md), and keep its section order. Do not move an existing spec only to give
it the new format.

The source is Markdown and the page is generated. Each spec folder has an `assets/` folder for
images, an `archive/` folder for settled documents (`ah config get specs.archive`) and a page
folder (`ah config get specs.out`, default `dist`). Keep the page folder out of git.

## 2. Procedure

1. State the problem and the proposed behavior first. Cover scope, inputs, outcomes, failure and
   recovery, persistence and user controls where they apply.
2. Keep apart the current implementation, the proposed change, the synthetic checks and the live
   qualification. A mock that passes or a configured driver name does not prove a capability.
3. Give each decision and requirement a stable ID. End with a Done means table:
   `ID | Requirement | How to check it | Level`.
4. Name migrations, env examples, infrastructure, documentation, console and API wiring only
   where they apply. Consider each one and each row of the adapter notes, and add a row for each
   one that applies.
5. Record a scope change from the user as an amendment row (A1, A2) before you build on it. Write
   the date the user asked. Only the user defers a requirement.
6. Quote the words of the user that started the spec in "What the user asked". Put each question
   you cannot answer in the Open questions table, with the default that holds until the user
   answers.
7. Give each decision row its reason and the option it rejects.
8. Date each measurement: "4.2 s on <YYYY-MM-DD>". A number with no date is a claim.
9. Render the page and check it (section 7).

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

A spec folder can sit in a nested git repository inside the project, such as `private/specs`.
Commit such a spec in that repository: `git -C private add <path>`, then `git -C private commit`.
Use the branch of that repository, with no worktree. A worktree reaches the folder through a link
at the same path, so stage named files only. A public clone without that repository has no such
spec folder, and `ah spec check` prints `no spec folder on disk: <folder>`.

## 3. The header block

```
# <Title>

Date: 2026-08-18
Status: draft
```

- `Date:` and `Status:` are required. A missing `Date:` falls back to the `YYYY-MM-DD-` prefix of
  the file name. A file with neither does not render.
- `Status:` takes one value of the vocabulary in `.claude/rules/lw/spec-format.md`. It may carry
  prose after the value, and it may sit above the title. `superseded-by` keeps its path, and the
  path must resolve.
- `Subject:` and `Range:` are optional. An absent field prints no chip.
- An `in-progress` status names the missing part, and a branch or a date:
  `Status: in-progress - R4 and R7 open, branch feature-a`.
- A `Status note:` paragraph under the header records where the code went wider or narrower than
  the text, and the earlier account of the status when a reconcile changed it.

Write the clean four-line form for a new document. The renderer reads the older shapes too, so a
revision does not need a new header first.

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

- The renderer rewrites the path for the depth of the page, so a page in `dist/archive/` gets
  `../../assets/`. A link to `assets/<file>` takes the same walk.
- A `.mp4` or `.webm` file renders as a video player with controls.
- A paragraph that holds only one image renders as a wide figure.
- A `data:` URI refuses to render. An image belongs in `assets/`, where a reader can open, reuse
  and diff it.
- A diagram is an `.svg` or `.png` in `assets/`. A `mermaid` block renders as a labelled code
  block, not as a drawing.
- The image file must exist. A typo in the name refuses the render, or gives a placeholder box
  when the project sets `specs.missingAssets = "placeholder"`.
- A spec that adds or changes a screen, a state, a dialog or a flow needs a picture. Load
  `/lw-spec-mockup` and draw the board before the spec goes to review.
- A bot exchange goes in a `telegram` block, and an HTML layout in a `device` block (section 6).
- A visual that Markdown cannot express (a mockup built from nested elements) stays a hand-written
  `.html` page among the sources. Commit that page as it is. It has no Markdown sibling, and the
  renderer never runs over it.

## 6. The dialect: code, chats and device frames

The source is standard CommonMark with GitHub tables and strikethrough, plus a small Launchwright
dialect. Raw HTML, indented code and headings by underline stay off, so they render as text.
Every other construct reads as CommonMark reads it, a table in a list item included. One rule
differs: a line `N. text` ends the paragraph above it for any number `N`.

One engine renders old and new specs. `ah spec compat --all` compares each old spec under the
v0.8.4 parser and the current engine. A lost word or a refusal is a finding, and the command
exits 1. A changed count of headings, tables, code blocks, list items or images is a `note:` line.
Read each note, and compare the page with the source. The last line reads
`compat: <n> findings and <m> notes in <k> of <total> specs`.

### Code

- Give each fence its language word, such as `ts`, `python`, `bash`, `toml` or `console`. A known
  word gets colours. Another word, such as `text` or `caddyfile`, renders plain.
- Each code block gets a copy button. `console` is a shell session: start each command with `$ `,
  and the button copies only the commands.
- `title="<path>"` after the word shows the path in the header row.
- Two or more fences with a `[Label]`, with only blank lines between them, form one block with
  tabs. One click selects that label in every group of the page.

~~~markdown
```ts title="src/orders/evict.ts"
export function evict(cache: Cache): void {}
```

```ts [TypeScript]
const client = connect("db");
```

```python [Python]
client = connect("db")
```
~~~

### Inline marks

`:kbd[Ctrl+C]` is a key cap. `:badge[beta]{tone="warn"}` is a chip, with the `tone` `info`
(the default), `ok`, `warn` or `danger`. The colon starts a line or follows a space or an opening
parenthesis. A mark inside a code span stays text. A known mark with attributes that do not
parse refuses the render. A mark with an unknown name prints a warning and shows its whole
source as text.

### A bot chat

Write a bot exchange as a `telegram` block, so its words stay in the spec text:

~~~markdown
```telegram
bot: Status Bot
time: 12:04
locales: en, ru

> /alerts level critical
< This chat now gets **critical** events only.
  @ru Этот чат теперь получает только события **critical**.
  [Level: warning] [Level: info]
  @ru [Уровень: warning] [Уровень: info]
> press: Level: info
! Level set to info.
  @ru Уровень: info.
```
~~~

- The header fields are `bot`, `chat` (`private` or `group <title>`), `time`, `locales` and
  `frame: phone`.
- `>` is the user, `<` the bot, `~` an edit of the bot message, `> press: <label>` a press of a
  button above, and `!` the notice that a press showed.
- An indented `[A] [B]` line is a keyboard row of the bot message above. `[A](https://...)` is a
  URL button. Other indented text is one more line of the message above.
- The chat is a transcript: a button does nothing when clicked.

### A layout in device frames

Show an HTML layout, an image or a video from `assets/` as a `device` block:

~~~markdown
```device
url: status.example.com/board
bot: Status Bot
locales: en, ru
phone: assets/2026-12-13-status-app/board.{locale}.html
miniapp: assets/2026-12-13-status-app/board.{locale}.html
desktop: assets/2026-12-13-status-app/board.{locale}.html#probes
caption: The board at phone width, inside Telegram, and at desktop width
```
~~~

- The frames are `phone` (390 x 844), `tablet` (820 x 1180), `desktop` (1440 x 900, with the
  `url:` text in its address bar) and `miniapp` (a phone frame with the Telegram Mini App header
  and the `bot:` name).
- `ios` and `android` are reserved for native app frames, and refuse today.
- A `#fragment` after an `.html` path shows the layout at that anchor.
- An asset is a path under `assets/`. A URL refuses: a spec page loads no URL.
- A layout shows at the real viewport, scaled to the frame, and takes no input.

### Layouts in several languages

`locales: en, ru` on a `telegram` or `device` block adds an `EN` and a `RU` switch. The first code
is the default. In a chat, each `<`, `~` and `!` line, each line indented under it and each
keyboard row needs one `@ru` line under it. In a `device` block, `{locale}` in a path names one
file per locale, such as `board.en.html` and `board.ru.html`. A click on a locale selects it in
every block of the page.

### Project extensions

`ah config get specs.extensions` names a folder of project Python modules that add block kinds,
inline marks and code lexers. A project name equal to a built-in name replaces the built-in, and
each render prints a `note:` line for it. The `render-spec` hook renders with the project parts
too, and adds each `note:` and `warning:` line after the page link. An exception of a project
part refuses the render. `docs/spec.md` of agent-harness gives the interface.

On a code block, an info string part other than `[Label]` and `title="..."` prints a `warning:`
line and stays in the header row. A built-in block kind refuses any part after its name. A
project block kind reads the other parts from `Info.extra`. Run `ah spec render --strict` before
a spec lands, so no warning reaches the base branch.

## 7. Render and hand back the page

The `render-spec` hook renders a spec on Write and Edit, and at the end of the turn for a file that
a shell command wrote. It gives you the `file://` link. To render by hand:

```bash
ah spec render <spec folder>/<file>.md
```

End the turn with the `file://` link on a line of its own, again after every revision. Never type
the link. A spec written in a worktree has its page in that worktree only. After a landing, give
the link that the land command prints.

`ah spec render --all` renders every source of every spec folder and exits 1 when one is refused.
`ah spec check` checks the folder layout: settled documents only in the archive, every
`superseded-by` path and spec pointer resolves, and no asset that no document names.

The page costs about 1.6 to 3.4 times the tokens of its source. To read or search a spec, read the
Markdown.

## 8. When a render is refused

| Message | Cause and fix |
|---|---|
| `not under <folders>, so it has no document kind` | The file is outside every spec folder. Move it, or add its folder to `specs.dirs`. |
| `Status '<x>' is not one of ...` | The status is outside the vocabulary. Use a value of the spec-format rule. |
| `missing 'Date:' below the H1, and ... has no YYYY-MM-DD- prefix` | Add a `Date:` line. |
| `missing a '# H1' at the top of the file` | Add the `# Title` line above the first `##`. |
| `missing 'Status:' below the H1` | Add a `Status:` line. |
| `an inline data: image belongs in the domain's assets/` | Save the image under `assets/` and link it there. |
| `an image must be referenced as assets/<file>` | Move the image under `assets/`. |
| `the image assets/<file> has no file at <folder>/assets/<file>` | Fix the name, or add the file. With `specs.missingAssets = "placeholder"` this is a `warning:` line and the page shows a box `image missing: assets/<file>`. `--strict` refuses it again. |
| `a fenced code block in a list item has a line at or left of the item marker` | Indent every line of the block, the closing fence too, under the item text. Or end the list with a blank line and start the fence at the left margin below it. |
| `warning: ... the info string part '<part>' is no [Label] and no title="..."; it stays in the label` | A fence has another part after its word. Remove it, or write it as `[Label]` or `title="..."`. `--strict` refuses it. |
| `warning: ... no inline mark '<name>'; it renders as text` | A `:name[...]` form with an unknown name. The whole form shows as text, attributes included. Use `kbd` or `badge`, or escape the colon as `\:`. `--strict` refuses it. |
| `the inline mark '<name>' has malformed attributes '<attrs>'; write each one as key="value"` | A known mark has attributes that do not parse. Write them as `{key="value"}`. |
| `the badge tone '<tone>' is none of info, ok, warn, danger` | Use one of the four tones. |
| `the inline mark '<name>' takes no attribute, not '<key>'` or `takes only tone` | Remove the attribute. |
| `the telegram block takes nothing after its name` or `the device block takes no info string part after 'device'` | Remove the label or title from the fence. |
| `a chat line starts with '> ', '< ', '~ ', '! ' or an indent, not '<line>'` | Start the line with a mark, or indent it under its message. |
| `the telegram header has no field '<key>'; use bot, chat, time, locales or frame` | Fix the field name, or start the chat with a message line. |
| `no keyboard above holds the button '<label>'` | Make the `> press:` label equal to a button label above. |
| `the keyboard row has no message line above it` or `a keyboard row belongs to a bot message` | Put the row under a `<` or `~` line, indented. |
| `the <line kind> has no '<code>' text; add '  @<code> <text>' under it` | Add the translated line under it, or remove the locale from `locales:`. |
| `the locale '<code>' is not in locales: ...` | Add the code to `locales:`, or fix the `@<code>` line. |
| `the '<code>' row has <n> buttons and the row above has <m>` | Give the translated keyboard row the same buttons. |
| `the ios frame is reserved for native app frames and has no renderer yet` | Use `phone` or `miniapp`. `android` gets the same message. |
| `a device asset must be an assets/ path, not the URL '<value>'` | Save the layout under `assets/`. A spec page loads no URL. |
| `the device asset '<path>' is no .html, .png, ... file` | Use an `.html`, image or video file. |
| `a #fragment works only after an .html asset` | Remove the fragment from the image or video path. |
| `the path '<path>' holds {locale}, but the block has no locales: line` | Add `locales:`, or name one file. |
| `locale '<code>': the image assets/<file> has no file at ...` | Add the file of that locale. With `specs.missingAssets = "placeholder"` this is a `warning:` line. |
| `<file> fails to import: ...` | A module of `specs.extensions` is broken. Fix it in the project. |
| `<file> and <file> both define the <noun> '<name>'` | Two project modules use one name. Rename one. |
| `the lexer of <file> changed the code text` | A project lexer lost or added characters. Fix the lexer. |
| `the <noun> '<name>' of <file> failed: <error type>: <error>` | A project block kind, mark or lexer raised an exception. Fix it in the project. |
| `a rendered page belongs under its domain's dist/` | The destination is wrong. Pass no destination. |
| `already tracked by git` | A hand-written page has that path. Find out which kind it is. Never remove it only to make the render pass. |

## 9. Convert an old hand-written HTML spec

Convert only a page with no mockup. A page with a mockup stays HTML.

1. Write the Markdown source beside the page, from the page text. Keep every heading, table, list
   and decision ID.
2. Save each inline image and each inline `<svg>` as a file in `assets/`, and link it.
3. Render the Markdown. The page goes to the page folder, so it never overwrites the original.
4. Compare the words: `ah spec verify <old.html> <new.md>`. It renders the Markdown, lists each
   word of the old page that the new page lost, and exits 1 on a loss. A word that only the
   Markdown has is listed and does not fail.
5. Delete the old page only when the user allows it, in a separate change. The old page can come
   back from history: `git show <rev>:<path>`.

A word-for-word match proves the text and nothing else. A lost callout or a diagram that lost its
line breaks still keeps every word, so check the shape on the rendered page.

## 10. Settle a document

A settled status names its evidence on the same line:

```
Status: implemented - `src/orders/evict.py` holds the cache, landed as `feat(orders): evict`.
```

A document with one unbuilt part is not settled. It stays `in-progress` and names the missing part,
and a branch or a date. Settle, archive and repoint in one change with `/lw-spec-reconcile`.

## 11. Report

Give the source path and the `file://` link of the rendered page. Writing a spec does not mark a
requirement done: `/lw-spec-audit` checks the build later.
