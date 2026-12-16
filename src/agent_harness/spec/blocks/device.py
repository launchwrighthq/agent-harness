"""The `device` block: assets under `assets/` in phone, tablet, desktop and Mini App frames.

An `.html` asset shows in a sandboxed `iframe` at the real viewport of the frame, with no pointer
input. `SCRIPT` scales each `iframe` to the frame width. With no JavaScript the `iframe` keeps
its real width inside a scroll box. `device_frames` holds the frame table and the line parser.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from agent_harness.spec.blocks import device_frames, locales
from agent_harness.spec.blocks.device_frames import Device, Frame, Shot
from agent_harness.spec.extensions import (
    Block,
    BlockRender,
    ExtensionError,
    InlineRender,
    Lexer,
)
from agent_harness.spec.html import esc


@dataclass
class _Draw:
    """One render of a block. `warned` keeps one warning per missing file."""

    block: Block
    device: Device
    warned: set[str] = field(default_factory=set)


def render(block: Block) -> str:
    info = block.info
    if info.label is not None or info.title is not None or info.extra:
        raise ExtensionError(
            "the device block takes no info string part after 'device'", block.line
        )
    device = device_frames.parse(block.lines, block.line + 1, block.line)
    draw = _Draw(block, device)
    if not device.codes:
        return f'<div class="dv-block">{_head(draw)}{_row(draw, None)}</div>'
    body = locales.panes([(code, _row(draw, code)) for code in device.codes])
    return f'<div class="dv-block" {locales.container_attrs()}>{_head(draw)}{body}</div>'


def _head(draw: _Draw) -> str:
    caption, codes = draw.device.caption, draw.device.codes
    if caption is None and not codes:
        return ""
    cap = "" if caption is None else f'<span class="dv-cap">{draw.block.inline(caption)}</span>'
    switch = locales.switch(codes) if codes else ""
    return f'<div class="dv-head lw-head">{cap}{switch}</div>'


def _row(draw: _Draw, code: str | None) -> str:
    frames = "".join(_figure(draw, shot, code) for shot in draw.device.shots)
    return f'<div class="dv-row">{frames}</div>'


def _figure(draw: _Draw, shot: Shot, code: str | None) -> str:
    frame = shot.frame
    path = device_frames.locale_path(shot.path, code)
    viewport = _viewport(draw, shot, path, code)
    label = f"{frame.name} {frame.width} x {frame.height}"
    if frame.chrome == "miniapp":
        label = f"{draw.device.bot}: {label}"
    return (
        f'<figure class="dv-frame dv-frame-{frame.name}" data-w="{frame.width}" '
        f'data-h="{frame.height}">{_chrome(draw, frame, viewport)}'
        f"<figcaption>{esc(label)}</figcaption></figure>"
    )


def _chrome(draw: _Draw, frame: Frame, viewport: str) -> str:
    if frame.chrome == "browser":
        url = esc(draw.device.url)
        bar = f'<div class="dv-bar"><i></i><i></i><i></i><span class="dv-url">{url}</span></div>'
        return f'<div class="dv-browser">{bar}{viewport}</div>'
    if frame.chrome == "tablet":
        return f'<div class="dv-shell dv-tablet"><div class="dv-screen">{viewport}</div></div>'
    status = '<div class="dv-status"><i class="dv-island"></i></div>'
    if frame.chrome == "miniapp":
        return (
            f'<div class="dv-shell dv-phone dv-miniapp"><div class="dv-screen">{_MINI_STATUS}'
            f"{_MINI_HEAD}{viewport}</div></div>"
        )
    return f'<div class="dv-shell dv-phone"><div class="dv-screen">{status}{viewport}</div></div>'


def _missing(draw: _Draw, shot: Shot, file: str, code: str | None) -> str | None:
    """Why `file` has no file, named with its locale when the path holds `{locale}`."""
    check = draw.block.assets.check
    problem = check(file) if check is not None else None
    if problem is None:
        return None
    if code is not None and device_frames.LOCALE in shot.path:
        problem = f"locale '{code}': {problem}"
    if not draw.block.assets.placeholder:
        raise ExtensionError(problem, shot.line)
    if file not in draw.warned:
        draw.warned.add(file)
        draw.block.warn(problem, shot.line)
    return problem


def _viewport(draw: _Draw, shot: Shot, path: str, code: str | None) -> str:
    frame = shot.frame
    ratio = f"aspect-ratio:{frame.width}/{frame.height}"
    file = path.partition("#")[0]
    if _missing(draw, shot, file, code) is not None:
        box = f'<span class="missing-asset">image missing: {esc(file)}</span>'
        return f'<div class="dv-viewport dv-missing" style="{ratio}">{box}</div>'
    assets = draw.block.assets
    title = esc(f"{frame.name}: {path}", True)
    kind = device_frames.asset_kind(file)
    if kind == "html":
        size = f"width:{frame.width}px;height:{frame.height}px"
        return (
            f'<div class="dv-viewport dv-fit" data-w="{frame.width}" data-h="{frame.height}" '
            f'style="{ratio}"><iframe src="{esc(assets.prefix + path, True)}" '
            f'sandbox="allow-scripts" loading="lazy" tabindex="-1" scrolling="no" title="{title}" '
            f'style="{size}"></iframe></div>'
        )
    own = assets.source(file) if assets.source is not None and kind == "image" else None
    src = esc(own if own is not None else assets.prefix + file, True)
    if kind == "video":
        media = (
            f'<video src="{src}" controls playsinline preload="metadata" title="{title}"></video>'
        )
    else:
        media = f'<img src="{src}" alt="{title}" loading="lazy">'
    return f'<div class="dv-viewport dv-media" style="{ratio}">{media}</div>'


# The Telegram iOS Mini App header: the status bar, a Back pill on the left, and a pill with the
# minimize chevron and the menu dots on the right. No title. The glyphs take the header ink.
_SIGNAL = (
    '<svg viewBox="0 0 17 11"><rect y="7" width="3" height="4" rx=".7"/>'
    '<rect x="4.5" y="5" width="3" height="6" rx=".7"/>'
    '<rect x="9" y="2.5" width="3" height="8.5" rx=".7"/>'
    '<rect x="13.5" width="3" height="11" rx=".7"/></svg>'
)
_WIFI = (
    '<svg viewBox="0 0 15 11"><path d="M7.5 2.2c2.2 0 4.2.8 5.7 2.2l1.1-1.1A9.6 9.6 0 0 0 7.5.6'
    " 9.6 9.6 0 0 0 .7 3.3l1.1 1.1a8 8 0 0 1 5.7-2.2zm0 3.2c1.3 0 2.5.5 3.4 1.3l1.1-1.1a6.4 6.4"
    " 0 0 0-9 0l1.1 1.1c.9-.8 2.1-1.3 3.4-1.3zm0 3.2c.5 0 .9.2 1.2.5l-1.2 1.2-1.2-1.2c.3-.3.7-.5"
    ' 1.2-.5z"/></svg>'
)
_BATTERY = (
    '<svg viewBox="0 0 25 12"><rect x=".5" y=".5" width="21" height="11" rx="3" fill="none"'
    ' stroke="currentColor" opacity=".4"/><rect x="2" y="2" width="18" height="8" rx="1.6"/>'
    '<path d="M23 4v4c.8-.3 1.3-1 1.3-2S23.8 4.3 23 4z" opacity=".4"/></svg>'
)
_STROKE = 'fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"'
_MINI_STATUS = (
    '<div class="dv-status dv-mini-status"><span class="dv-time">9:41</span>'
    f'<i class="dv-island"></i><span class="dv-sys">{_SIGNAL}{_WIFI}{_BATTERY}</span></div>'
)
_MINI_HEAD = (
    '<div class="dv-mini-head"><span class="dv-pill dv-mini-back">'
    f'<svg viewBox="0 0 8 14"><path d="M7 1 1 7l6 6" {_STROKE} stroke-width="2"/></svg>Back</span>'
    '<span class="dv-pill dv-mini-menu">'
    f'<svg viewBox="0 0 14 8"><path d="m1 1 6 6 6-6" {_STROKE} stroke-width="2"/></svg>'
    '<svg viewBox="0 0 16 4"><circle cx="2" cy="2" r="1.8"/><circle cx="8" cy="2" r="1.8"/>'
    '<circle cx="14" cy="2" r="1.8"/></svg></span></div>'
)

BLOCKS: dict[str, BlockRender] = {"device": render}
INLINES: dict[str, InlineRender] = {}
LEXERS: dict[str, Lexer] = {}

_DARK = "--dv-head-bg:#000000;--dv-head-ink:#ffffff;--dv-pill:#262628"

CSS = """
.dv-block,.dv-zoom{--dv-bezel:#111;--dv-head-bg:#ffffff;--dv-head-ink:#000000;
  --dv-pill:#efeff2}
.dv-block{margin:0 0 1.6rem}
.dv-head{display:flex;align-items:center;gap:1rem;margin:0 0 .9rem;
  padding:.35rem .5rem .35rem .9rem;background:var(--sunk);border:1px solid var(--rule-soft);
  border-radius:6px}
.dv-cap{flex:1;font-size:.8rem;color:var(--ink-soft)}
article > .dv-block{max-width:min(100%,58rem)}
.dv-row{display:flex;flex-wrap:wrap;gap:1.5rem;align-items:flex-end}
.dv-frame{margin:0;min-width:0;max-width:100%}
.dv-frame figcaption{font-family:var(--mono);font-size:.7rem;color:var(--ink-faint);
  margin-top:.5rem;text-align:center}
.dv-frame-desktop{flex:1 1 360px}
.dv-shell{max-width:100%;background:var(--dv-bezel);box-shadow:0 0 0 1px var(--rule),var(--shadow)}
.dv-phone{width:234px;padding:10px;border-radius:38px}
.dv-tablet{width:364px;padding:12px;border-radius:24px}
.dv-screen{position:relative;overflow:hidden;border-radius:29px;background:var(--surface)}
.dv-tablet .dv-screen{border-radius:14px}
.dv-status{height:24px;display:flex;align-items:center;justify-content:center;
  background:var(--surface)}
.dv-island{width:74px;height:20px;border-radius:12px;background:var(--dv-bezel)}
.dv-mini-status,.dv-mini-head{display:flex;align-items:center;background:var(--dv-head-bg);
  color:var(--dv-head-ink);font-family:-apple-system,BlinkMacSystemFont,"SF Pro Text",
  system-ui,sans-serif;line-height:1;user-select:none;pointer-events:none}
.dv-mini-status{justify-content:space-between;padding:0 14px 0 22px}
.dv-mini-status svg,.dv-mini-head svg{display:block;fill:currentColor}
.dv-time{flex:1;font-size:9px;font-weight:600}
.dv-sys{flex:1;display:flex;justify-content:flex-end;align-items:center;gap:3px}
.dv-sys svg{height:6px;width:auto}
.dv-sys svg:last-child{height:7px}
.dv-mini-head{height:30px;padding:0 9px;justify-content:space-between}
.dv-pill{display:flex;align-items:center;height:18px;border-radius:9px;background:var(--dv-pill)}
.dv-mini-back{gap:4px;padding:0 8px 0 7px;font-size:8.5px;font-weight:500}
.dv-mini-back svg{height:8px;width:auto}
.dv-mini-menu{gap:9px;padding:0 9px}
.dv-mini-menu svg{width:9px;height:auto}
.dv-browser{border:1px solid var(--rule);border-radius:8px;overflow:hidden;
  box-shadow:var(--shadow);background:var(--surface)}
.dv-bar{display:flex;align-items:center;gap:.4rem;padding:.45rem .7rem;background:var(--sunk);
  border-bottom:1px solid var(--rule-soft)}
.dv-bar i{flex:none;width:10px;height:10px;border-radius:50%;background:var(--rule)}
.dv-url{flex:1;min-width:0;min-height:1.4em;margin-left:.6rem;padding:.15rem .5rem;
  background:var(--surface);border:1px solid var(--rule-soft);border-radius:4px;
  font-family:var(--mono);font-size:.68rem;color:var(--ink-faint);overflow:hidden;
  text-overflow:ellipsis;white-space:nowrap;user-select:none}
.dv-viewport{position:relative;width:100%;overflow:auto;background:#fff}
.dv-viewport iframe{display:block;border:0;background:#fff;pointer-events:none}
.dv-viewport.is-fit{overflow:hidden}
.dv-viewport.is-fit iframe{position:absolute;top:0;left:0;transform-origin:0 0}
.dv-media{overflow-y:auto;overflow-x:hidden}
.dv-media img{display:block;width:100%;height:auto}
.dv-media video{display:block;width:100%;height:100%;object-fit:contain;background:#000}
.dv-missing{display:flex;align-items:center;justify-content:center;padding:.5rem;
  background:var(--sunk)}
.dv-missing .missing-asset{margin:0}
@media print{.dv-viewport{overflow:hidden}}
.dv-frame > :first-child{cursor:zoom-in}
.dv-zoom .stage > *{flex:none;margin:auto;cursor:zoom-in}
.dv-zoom.is-zoomed .stage > *{cursor:zoom-out}
""" + (
    "@media (prefers-color-scheme:dark){"
    + f':root:not([data-theme="light"]) :is(.dv-block,.dv-zoom){{{_DARK}}}}}\n'
    + f':root[data-theme="dark"] :is(.dv-block,.dv-zoom){{{_DARK}}}\n'
)

SCRIPT = """
(function(){
  function fit(v){
    var f = v.querySelector('iframe');
    if (!f) return;
    v.classList.add('is-fit');
    var w = +v.dataset.w, h = +v.dataset.h, s = v.clientWidth / w;
    if (!s) return;
    v.style.height = (h * s) + 'px';
    f.style.transform = 'scale(' + s + ')';
  }
  var views = document.querySelectorAll('.dv-fit');
  if (window.ResizeObserver) {
    var watch = new ResizeObserver(function(rows){ rows.forEach(function(r){ fit(r.target); }); });
    views.forEach(function(v){ watch.observe(v); });
  } else {
    var all = function(){ views.forEach(fit); };
    addEventListener('resize', all);
    all();
  }
  zoom(fit);

function zoom(fit){
  // The page's gallery classes: a click fits the frame to the window, a second click shows the
  // real viewport size. The copy in the gallery keeps the iframe without pointer input.
  var frames = document.querySelectorAll('.dv-frame');
  if (!frames.length) return;
  var box = document.createElement('div');
  box.className = 'gallery dv-zoom';
  box.setAttribute('role', 'dialog');
  box.setAttribute('aria-modal', 'true');
  box.innerHTML = '<div class="stage"></div><div class="bar"><span class="alt"></span></div>' +
    '<button type="button" class="close" aria-label="Close">&#x2715;</button>';
  document.body.appendChild(box);
  var stage = box.querySelector('.stage'), alt = box.querySelector('.alt');
  var from = null, copy = null;
  function size(){
    var w = +from.dataset.w, h = +from.dataset.h;
    var shell = from.firstElementChild, view = shell.querySelector('.dv-viewport');
    var ew = shell.offsetWidth - view.clientWidth, eh = shell.offsetHeight - view.offsetHeight;
    var cs = getComputedStyle(stage);
    var sw = stage.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight);
    var sh = stage.clientHeight - parseFloat(cs.paddingTop) - parseFloat(cs.paddingBottom);
    var k = box.classList.contains('is-zoomed') ? 1 : Math.min(1, (sw - ew) / w, (sh - eh) / h);
    copy.style.width = (ew + w * k) + 'px';
    copy.style.maxWidth = 'none';
    var v = copy.querySelector('.dv-fit');
    if (v) fit(v);
  }
  function open(frame){
    from = frame;
    copy = frame.firstElementChild.cloneNode(true);
    stage.replaceChildren(copy);
    var cap = frame.querySelector('figcaption'), f = frame.querySelector('iframe, img, video');
    alt.textContent = (cap ? cap.textContent : '') + (f ? '  ' + (f.title || f.alt || '') : '');
    box.classList.remove('is-zoomed');
    box.classList.add('is-open');
    document.body.style.overflow = 'hidden';
    size();
  }
  function close(){
    box.classList.remove('is-open');
    stage.replaceChildren();
    document.body.style.overflow = '';
  }
  frames.forEach(function(frame){
    frame.firstElementChild.addEventListener('click', function(e){
      if (e.target.closest('video, img')) return;
      open(frame);
    });
  });
  stage.addEventListener('click', function(e){
    if (e.target === stage) { close(); return; }
    if (e.target.closest('video, img')) return;
    box.classList.toggle('is-zoomed');
    size();
  });
  box.querySelector('.close').addEventListener('click', close);
  addEventListener('resize', function(){ if (box.classList.contains('is-open')) size(); });
  addEventListener('keydown', function(e){
    if (e.key === 'Escape' && box.classList.contains('is-open')) close();
  });
}
})();
"""
