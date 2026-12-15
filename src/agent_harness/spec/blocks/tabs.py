"""The tab switch that code groups and locale blocks share.

A container carries `data-lw-group` (`label` or `locale`), a switch from `tabs_html` and one
`pane` per name. Without JavaScript every pane shows with its label. With it, the script shows
the first pane, and a click selects that name in every container of the same group on the page.
The renderer adds `CSS` and `SCRIPT` once when the body holds `data-lw-group`.
"""

from __future__ import annotations

from collections.abc import Sequence

from agent_harness.spec.html import esc

GROUP_ATTR = "data-lw-group"


def tabs_html(names: Sequence[str], labels: Sequence[str] | None = None) -> str:
    """The switch: one button per name, the first one selected."""
    shown = labels if labels is not None else names
    buttons = "".join(
        f'<button type="button" class="lw-tab" role="tab" data-lw-tab="{esc(name, True)}" '
        f'aria-selected="{"true" if n == 0 else "false"}">{esc(label)}</button>'
        for n, (name, label) in enumerate(zip(names, shown, strict=True))
    )
    return f'<div class="lw-tabs" role="tablist">{buttons}</div>'


def pane(name: str, html: str, label: str | None = None, tag: str = "div") -> str:
    """One pane. The label shows only without JavaScript, where every pane is visible."""
    caption = f'<span class="lw-pane-label">{esc(label if label is not None else name)}</span>'
    return f'<{tag} class="lw-pane" data-lw-pane="{esc(name, True)}">{caption}{html}</{tag}>'


CSS = """
.lw-tabs{display:flex;gap:.25rem;flex-wrap:wrap}
html:not(.lw-js) .lw-tabs{display:none}
.lw-tab{border:0;background:none;color:var(--ink-faint);font:inherit;font-size:.72rem;
  letter-spacing:.04em;padding:.25rem .6rem;border-radius:4px;cursor:pointer}
.lw-tab[aria-selected="true"]{background:var(--surface);color:var(--accent);
  box-shadow:inset 0 0 0 1px var(--rule)}
.lw-pane-label{display:block;font-family:var(--mono);font-size:.65rem;letter-spacing:.08em;
  text-transform:uppercase;color:var(--ink-faint);margin:.4rem 0 .2rem}
html.lw-js .lw-pane-label{display:none}
.lw-pane[hidden]{display:none !important}
@media print{
  .lw-tabs{display:none}
  .lw-pane[hidden]{display:block !important}
  html.lw-js .lw-pane-label{display:block}
}
"""

SCRIPT = """
(function(){
  document.documentElement.classList.add('lw-js');
  function boxes(group){ return document.querySelectorAll('[data-lw-group="' + group + '"]'); }
  function select(box, name){
    var own = box.querySelectorAll(':scope > .lw-head .lw-tab, :scope .lw-tabs .lw-tab');
    var has = false;
    own.forEach(function(t){
      if (t.closest('[data-lw-group]') === box && t.dataset.lwTab === name) has = true;
    });
    if (!has) return;
    own.forEach(function(t){
      if (t.closest('[data-lw-group]') !== box) return;
      t.setAttribute('aria-selected', String(t.dataset.lwTab === name));
    });
    box.querySelectorAll('[data-lw-pane]').forEach(function(p){
      if (p.closest('[data-lw-group]') === box) p.hidden = p.dataset.lwPane !== name;
    });
  }
  document.querySelectorAll('[data-lw-group]').forEach(function(box){
    var first = box.querySelector('.lw-tab');
    if (first) select(box, first.dataset.lwTab);
    box.querySelectorAll('.lw-tab').forEach(function(t){
      if (t.closest('[data-lw-group]') !== box) return;
      t.addEventListener('click', function(){
        boxes(box.dataset.lwGroup).forEach(function(other){ select(other, t.dataset.lwTab); });
      });
    });
  });
})();
"""
