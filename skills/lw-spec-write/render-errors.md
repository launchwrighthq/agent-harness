# When a render is refused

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
