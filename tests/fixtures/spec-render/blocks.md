# Every block kind and mark of the dialect

Date: 2026-01-03
Status: draft

The page holds a coloured block per lexer family, a code group, a chat and device frames.

## 1. Coloured code

```ts
// A comment, a keyword, a string and a number.
export async function load(id: string): Promise<Row> {
  const rows = await db.query(`select * from t where id = ${id}`, [42]);
  return rows[0] as Row;
}
```

```python
def renew_lease(conn, name: str) -> bool:
    """Renews the lease and says if it held."""
    return conn.execute("update lease set at = now() where name = %s", (name,)) == 1  # one row
```

```bash
#!/usr/bin/env bash
set -euo pipefail
for file in "$HOME"/*.md; do echo "${file}" | wc -l; done
```

```console
$ python3 ah spec render a.md --strict
wrote docs/specs/dist/a.html (3 sections)
$ ls -la \
  /tmp
# whoami
root
```

```json
{"name": "harness", "version": 3, "private": true, "tags": null}
```

```toml
# The spec folders.
[specs]
dirs = ["docs/specs"]
retries = 2
```

```yaml
# One step.
steps:
  - name: test
    run: pnpm test
    timeout: 30
```

```hcl
resource "aws_instance" "web" {
  ami   = "ami-123"
  count = 2 # two nodes
}
```

```sql
-- One row per lease.
SELECT name, count(*) FROM lease WHERE at > now() - interval '1 hour' GROUP BY name;
```

```css
/* The card. */
.card:hover { color: #15605a; margin: 0 2px; }
```

```html
<!-- A link. -->
<a href="/board" class="lw">Board</a>
<script>const n = 1;</script>
```

```diff
--- a/one.txt
+++ b/one.txt
@@ -1,2 +1,2 @@
-old line
+new line
 same line
```

```env
# The port.
PORT=8080
NAME="app"
```

```caddyfile
example.com {
  reverse_proxy app:3000
}
```

```ts title="modules/queue/ts/src/index.mts"
export const queue = createQueue({ name: "jobs" });
```

## 2. Code groups

```ts [TypeScript]
const client = connect("db");
```

```python [Python]
client = connect("db")
```

The second group switches with the first one.

```ts [TypeScript]
await client.close();
```

```python [Python]
client.close()
```

A label block alone shows its label as the title.

```sh [Shell]
echo "a label block alone"
```

## 3. Chat

```telegram
bot: Status Bot
time: 12:04
locales: en, ru

> /alerts level critical
< This chat now gets **critical** events only. Press :kbd[Ctrl+C] to copy.
  @ru Этот чат теперь получает только события **critical**. Нажмите :kbd[Ctrl+C].
  Quiet hours stay off.
  @ru Тихие часы выключены.
  [Level: warning] [Level: info]
  @ru [Уровень: warning] [Уровень: info]
  [Open the board](https://status.example.com/board)
  @ru [Открыть доску](https://status.example.com/board)
> press: Level: info
! Level set to info.
  @ru Уровень: info.
~ This chat now gets **info** events and above.
  @ru Этот чат теперь получает события **info** и выше.
```

```telegram
bot: Status Bot
chat: group Night shift
frame: phone

> Who is on call?
< Ana is on call until 08:00.
  [Page Ana]
```

## 4. Devices

```device
url: status.example.com/board
bot: Status Bot
locales: en, ru
caption: The board at every width, with a :badge[beta]{tone="warn"} mark
phone: assets/blocks/board.{locale}.html
tablet: assets/blocks/board.{locale}.html
desktop: assets/blocks/board.{locale}.html#probes
miniapp: assets/blocks/board.{locale}.html
```

```device
phone: assets/blocks/screen.png
```

## 5. Inline marks

Press :kbd[Ctrl+C] to copy. The parser is :badge[new], the chat is :badge[stable]{tone="ok"},
the frame is :badge[beta]{tone="warn"} and the old flag is :badge[gone]{tone="danger"}.

A mark in a code span stays text: `:kbd[Esc]`.
