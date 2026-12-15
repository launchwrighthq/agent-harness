"""Code blocks: coloured tokens, a header row, a copy button and code groups with tabs.

The renderer calls `render_code` for one fenced code block and `render_group` for two or more
adjacent blocks that each carry a `[Label]`. `LEXERS` maps each built-in info word to its lexer.
A word with no lexer renders plain. The text of each `<code>` element equals its source.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from agent_harness.spec.blocks import tabs
from agent_harness.spec.blocks.lexers import (
    css,
    diff,
    hcl,
    ini,
    jsonc,
    markup,
    python,
    script,
    shell,
    sql,
    toml,
    yaml,
)
from agent_harness.spec.extensions import Block, BlockRender, InlineRender, Lexer
from agent_harness.spec.html import esc

_FAMILIES: tuple[tuple[str, Lexer], ...] = (
    ("ts typescript tsx js javascript jsx mjs mts", script.lex),
    ("python py", python.lex),
    ("bash sh shell zsh", shell.bash),
    ("console", shell.console),
    ("json jsonc", jsonc.lex),
    ("toml", toml.lex),
    ("yaml yml", yaml.lex),
    ("hcl terraform tf", hcl.lex),
    ("sql", sql.lex),
    ("css", css.lex),
    ("html xml svg", markup.lex),
    ("diff", diff.lex),
    ("env dotenv ini", ini.lex),
)

LEXERS: dict[str, Lexer] = {word: lex for names, lex in _FAMILIES for word in names.split()}
BLOCKS: dict[str, BlockRender] = {}
INLINES: dict[str, InlineRender] = {}

KIND_RE = re.compile(r"[a-z][a-z0-9-]*\Z")


def colour(source: str, lexer: Lexer | None) -> str:
    """The escaped source with one `tk-<kind>` span per token. A `text` token gets no span."""
    if lexer is None:
        return esc(source)
    out: list[str] = []
    for kind, text in lexer(source):
        if kind == "text" or not KIND_RE.match(kind):
            out.append(esc(text))
        else:
            out.append(f'<span class="tk-{kind}">{esc(text)}</span>')
    return "".join(out)


def _pre(block: Block, lexer: Lexer | None) -> str:
    source = "\n".join(block.lines)
    word = esc(block.info.word, True)
    return f'<pre><code class="language-{word}">{colour(source, lexer)}</code></pre>'


def _head_text(block: Block) -> str:
    info = block.info
    if info.title is not None:
        main = f'<span class="title">{esc(info.title)}</span>'
    elif info.label is not None:
        main = f'<span class="title">{esc(info.label)}</span>'
    else:
        main = f'<span class="lang">{esc(info.word)}</span>'
    if info.extra:
        main += f'<span class="extra">{esc(" ".join(info.extra))}</span>'
    return main


def render_code(block: Block, lexer: Lexer | None) -> str:
    """One code block: the header row, then the coloured source."""
    word = esc(block.info.word, True)
    return (
        f'<div class="code" data-lang="{word}"><div class="code-head">{_head_text(block)}</div>'
        f"{_pre(block, lexer)}</div>"
    )


def _pane_title(block: Block) -> str:
    """The title of one tab of a group, above its code: the tab row holds only the labels."""
    if block.info.title is None:
        return ""
    return f'<div class="code-title">{esc(block.info.title)}</div>'


def render_group(blocks: Sequence[Block], lexers: Sequence[Lexer | None]) -> str:
    """Two or more label blocks as one block with a tab per label. `data-blocks` counts them."""
    labels = [block.info.label or block.info.word for block in blocks]
    panes = "".join(
        tabs.pane(label, _pane_title(block) + _pre(block, lexer))
        for label, block, lexer in zip(labels, blocks, lexers, strict=True)
    )
    return (
        f'<div class="code code-group" data-lang="{esc(blocks[0].info.word, True)}" '
        f'{tabs.GROUP_ATTR}="label" data-blocks="{len(blocks)}">'
        f'<div class="code-head">{tabs.tabs_html(labels)}</div>{panes}</div>'
    )


_LIGHT = """
  --tk-keyword:#8A3B9E;--tk-string:#2C6E2A;--tk-number:#9A5B08;--tk-comment:#7C8B88;
  --tk-function:#15605A;--tk-type:#1F5F99;--tk-property:#8C3B2B;--tk-regex:#A3401F;
  --tk-operator:#546360;--tk-variable:#1F6F80;--tk-prompt:#7C8B88;--tk-out:#546360;"""

_DARK = """
  --tk-keyword:#D19AE6;--tk-string:#9CCB86;--tk-number:#DCA648;--tk-comment:#71837F;
  --tk-function:#63C0B3;--tk-type:#7FB4E8;--tk-property:#E59C8A;--tk-regex:#E8A27F;
  --tk-operator:#94A6A3;--tk-variable:#7CCCDB;--tk-prompt:#71837F;--tk-out:#94A6A3;"""

_BLOCK = """
.code::before{content:none;display:none}
.code-head{display:flex;align-items:center;gap:.6rem;min-height:2.1rem;
  padding:.3rem .5rem .3rem .9rem;background:var(--sunk);border-bottom:1px solid var(--rule-soft);
  font-family:var(--mono);font-size:.68rem;letter-spacing:.06em;color:var(--ink-faint)}
.code-head .lang{text-transform:uppercase;letter-spacing:.1em}
.code-head .title{color:var(--ink-soft);letter-spacing:0;font-size:.74rem}
.code-title{padding:.45rem 1.25rem 0;font-family:var(--mono);font-size:.74rem;
  color:var(--ink-soft)}
.code-head .extra{color:var(--ink-faint);letter-spacing:0}
.code pre{margin:0;overflow-x:auto;padding:1rem 1.25rem}
.code pre code{background:none;border:0;padding:0;font-size:.815rem;line-height:1.68;
  color:var(--ink);overflow-wrap:normal;white-space:pre}
.code-group .lw-pane-label{margin:0;padding:.6rem 1.25rem 0}
html:not(.lw-js) .code-group > .code-head{display:none}
.code-copy{display:inline-flex;align-items:center;gap:.35rem;margin-left:auto;
  border:1px solid var(--rule);background:var(--surface);color:var(--ink-soft);border-radius:4px;
  padding:.2rem .55rem;font:inherit;font-size:.68rem;letter-spacing:.04em;cursor:pointer;
  user-select:none;white-space:nowrap}
.code-copy:hover,.code-copy.is-copied{color:var(--accent);border-color:var(--accent)}
.code-copy.is-failed{color:var(--danger);border-color:var(--danger)}
.code-copy svg{width:13px;height:13px;flex:none}
.code-copy .tick{display:none}
.code-copy.is-copied .sheet{display:none}
.code-copy.is-copied .tick{display:block}
.tk-k{color:var(--tk-keyword)}.tk-s{color:var(--tk-string)}.tk-n{color:var(--tk-number)}
.tk-c{color:var(--tk-comment);font-style:italic}.tk-f{color:var(--tk-function)}
.tk-t{color:var(--tk-type)}.tk-p{color:var(--tk-property)}.tk-r{color:var(--tk-regex)}
.tk-o{color:var(--tk-operator)}.tk-v{color:var(--tk-variable)}
.tk-prompt{color:var(--tk-prompt);user-select:none;-webkit-user-select:none}
.tk-out{color:var(--tk-out)}
@media print{.code-copy{display:none}.code pre{overflow:visible;white-space:pre-wrap}
  .code pre code{white-space:pre-wrap}}
"""

CSS = (
    f":root{{{_LIGHT}\n}}\n"
    f'@media (prefers-color-scheme:dark){{\n  :root:not([data-theme="light"]){{{_DARK}\n  }}\n}}\n'
    f':root[data-theme="dark"]{{{_DARK}\n}}\n'
    f"{_BLOCK}"
)

SCRIPT = r"""
(function(){
  var SVG = '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" aria-hidden="true" ';
  var SHEET = SVG + 'class="sheet" stroke-width="1.5">' +
    '<rect x="5.5" y="5.5" width="8" height="8" rx="1.5"/>' +
    '<path d="M10.5 5.5v-2a1 1 0 0 0-1-1h-6a1 1 0 0 0-1 1v6a1 1 0 0 0 1 1h2"/></svg>';
  var TICK = SVG + 'class="tick" stroke-width="1.8" stroke-linecap="round">' +
    '<path d="M3 8.5l3.2 3L13 4.5"/></svg>';
  function visibleCode(box){
    var codes = box.querySelectorAll('pre > code');
    for (var i = 0; i < codes.length; i++) {
      var pane = codes[i].closest('[data-lw-pane]');
      if (!pane || !pane.hidden) return codes[i];
    }
    return null;
  }
  function commands(text){
    var out = [], open = null;
    text.split('\n').forEach(function(line){
      if (open !== null) {
        open.push(line);
        if (!/\\$/.test(line)) { out.push(open.join('\n')); open = null; }
        return;
      }
      if (line.slice(0, 2) !== '$ ' && line.slice(0, 2) !== '# ') return;
      var command = line.slice(2);
      if (/\\$/.test(command)) open = [command]; else out.push(command);
    });
    if (open !== null) out.push(open.join('\n'));
    return out;
  }
  function show(b, label, state, title){
    b.querySelector('.label').textContent = label;
    b.classList.remove('is-copied', 'is-failed');
    if (state) b.classList.add(state);
    b.title = title;
  }
  document.querySelectorAll('.code > .code-head').forEach(function(head){
    var box = head.parentElement;
    var b = document.createElement('button');
    b.type = 'button';
    b.className = 'code-copy';
    b.title = 'Copy the code';
    b.innerHTML = SHEET + TICK + '<span class="label">Copy</span>';
    b.addEventListener('click', function(){
      var code = visibleCode(box);
      if (!code) return;
      var text = code.textContent, done = 'Copied';
      if (code.classList.contains('language-console')) {
        var list = commands(text);
        text = list.join('\n');
        done = 'Copied ' + list.length + (list.length === 1 ? ' command' : ' commands');
      }
      var write = navigator.clipboard
        ? navigator.clipboard.writeText(text)
        : Promise.reject(new Error('no clipboard API on this origin'));
      write.then(function(){
        show(b, done, 'is-copied', 'Copy the code');
        setTimeout(function(){ show(b, 'Copy', '', 'Copy the code'); }, 1400);
      }, function(err){
        var reason = err && err.message ? err.message : String(err);
        show(b, 'Copy failed', 'is-failed', 'Copy failed: ' + reason);
      });
    });
    head.appendChild(b);
  });
})();
"""
