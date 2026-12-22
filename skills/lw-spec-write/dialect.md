# The spec dialect: code, chats and device frames

`ah` below means the command that [SKILL.md](SKILL.md) names.

The source is standard CommonMark with GitHub tables and strikethrough, plus a small Launchwright
dialect. Raw HTML, indented code and headings by underline stay off, so they render as text.
Every other construct reads as CommonMark reads it, a table in a list item included. One rule
differs: a line `N. text` ends the paragraph above it for any number `N`.

One engine renders old and new specs. `ah spec compat --all` compares each old spec under the
v0.8.4 parser and the current engine. A lost word or a refusal is a finding, and the command
exits 1. A changed count of headings, tables, code blocks, list items or images is a `note:` line.
Read each note, and compare the page with the source. The last line reads
`compat: <n> findings and <m> notes in <k> of <total> specs`.

## The header fields

- A missing `Date:` falls back to the `YYYY-MM-DD-` prefix of the file name. A file with neither
  does not render.
- `Status:` may sit above the title.
- `Subject:` and `Range:` are optional. An absent field prints no chip.
- The renderer reads the older shapes too, so a revision does not need a new header first.

## Images and videos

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
- A visual that Markdown cannot express (a mockup built from nested elements) stays a hand-written
  `.html` page among the sources. Commit that page as it is. It has no Markdown sibling, and the
  renderer never runs over it.

## Code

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

## Inline marks

`:kbd[Ctrl+C]` is a key cap. `:badge[beta]{tone="warn"}` is a chip, with the `tone` `info`
(the default), `ok`, `warn` or `danger`. The colon starts a line or follows a space or an opening
parenthesis. A mark inside a code span stays text. A known mark with attributes that do not
parse refuses the render. A mark with an unknown name prints a warning and shows its whole
source as text.

## A bot chat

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

## A layout in device frames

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

## Layouts in several languages

`locales: en, ru` on a `telegram` or `device` block adds an `EN` and a `RU` switch. The first code
is the default. In a chat, each `<`, `~` and `!` line, each line indented under it and each
keyboard row needs one `@ru` line under it. In a `device` block, `{locale}` in a path names one
file per locale, such as `board.en.html` and `board.ru.html`. A click on a locale selects it in
every block of the page.

## Project extensions

`ah config get specs.extensions` names a folder of project Python modules that add block kinds,
inline marks and code lexers. A project name equal to a built-in name replaces the built-in, and
each render prints a `note:` line for it. The `render-spec` hook renders with the project parts
too, and adds each `note:` and `warning:` line after the page link. An exception of a project
part refuses the render. `docs/spec.md` of agent-harness gives the interface.

On a code block, an info string part other than `[Label]` and `title="..."` prints a `warning:`
line and stays in the header row. A built-in block kind refuses any part after its name. A
project block kind reads the other parts from `Info.extra`. Run `ah spec render --strict` before
a spec lands, so no warning reaches the base branch.
