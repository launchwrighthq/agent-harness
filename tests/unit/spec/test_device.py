import re
from collections.abc import Callable

import pytest

from agent_harness.spec.blocks import device
from agent_harness.spec.blocks.device_frames import FRAMES
from agent_harness.spec.extensions import Assets, Block, ExtensionError, Info
from agent_harness.spec.html import esc

FENCE = 10
ASSET = "assets/2026-12-13-status-app/board.{locale}.html"


class Run:
    def __init__(self) -> None:
        self.warnings: list[tuple[str, int]] = []

    def warn(self, message: str, line: int) -> None:
        self.warnings.append((message, line))


def render(
    body: str,
    *,
    run: Run | None = None,
    check: Callable[[str], str | None] | None = None,
    source: Callable[[str], str | None] | None = None,
    placeholder: bool = False,
    info: Info | None = None,
) -> str:
    sink = run if run is not None else Run()
    block = Block(
        lines=tuple(body.split("\n")),
        line=FENCE,
        info=info if info is not None else Info("device"),
        assets=Assets("../../", check, source, placeholder),
        inline=lambda text: f"<em>{esc(text)}</em>",
        warn=sink.warn,
    )
    return device.render(block)


def refusal(body: str, **kwargs: object) -> ExtensionError:
    with pytest.raises(ExtensionError) as caught:
        render(body, **kwargs)  # type: ignore[arg-type]
    return caught.value


def iframes(html: str) -> list[str]:
    return re.findall(r"<iframe [^>]*>", html)


def test_an_html_asset_shows_in_a_sandboxed_iframe_at_the_phone_viewport() -> None:
    html = render("phone: assets/a/board.html")
    [frame] = iframes(html)
    assert 'src="../../assets/a/board.html"' in frame
    assert 'sandbox="allow-scripts"' in frame
    assert 'scrolling="no"' in frame
    assert 'loading="lazy"' in frame
    assert 'tabindex="-1"' in frame
    assert 'title="phone: assets/a/board.html"' in frame
    assert "width:390px;height:844px" in frame
    assert 'data-w="390" data-h="844"' in html
    assert "<figcaption>phone 390 x 844</figcaption>" in html
    assert "allow-same-origin" not in html


@pytest.mark.parametrize(
    ("name", "width", "height"),
    [("tablet", 820, 1180), ("desktop", 1440, 900), ("miniapp", 390, 788)],
)
def test_each_frame_takes_the_viewport_of_its_row(name: str, width: int, height: int) -> None:
    html = render(f"{name}: assets/a/board.html")
    assert f"width:{width}px;height:{height}px" in iframes(html)[0]
    assert f"{name} {width} x {height}</figcaption>" in html


def test_the_css_takes_pointer_input_away_from_every_iframe() -> None:
    assert re.search(r"\.dv-viewport iframe\{[^}]*pointer-events:none", device.CSS)


def test_a_fragment_after_an_html_path_stays_on_the_iframe_source() -> None:
    html = render("desktop: assets/a/board.html#probes")
    assert 'src="../../assets/a/board.html#probes"' in iframes(html)[0]


def test_the_desktop_frame_shows_the_url_as_text_in_its_address_bar() -> None:
    html = render("url: status.example.com/<b>\ndesktop: assets/a/board.html")
    assert '<span class="dv-url">status.example.com/&lt;b&gt;</span>' in html
    assert "<a " not in html


def test_the_miniapp_frame_draws_the_ios_header_and_no_other_control() -> None:
    html = render("bot: Status Bot\nminiapp: assets/a/board.html")
    head = re.search(r'<div class="dv-mini-head">(.*?)</div>', html)
    assert head is not None
    back = re.search(r'<span class="dv-pill dv-mini-back">(.*?)</span>', head.group(1))
    assert back is not None
    assert back.group(1).endswith("</svg>Back")
    menu = re.search(r'<span class="dv-pill dv-mini-menu">(.*?)</span>', head.group(1))
    assert menu is not None
    assert menu.group(1).count("<svg") == 2
    assert menu.group(1).count("<circle") == 3
    assert "Status Bot" not in head.group(1)
    assert "<button" not in html
    assert "<a " not in html


def test_the_miniapp_status_bar_shows_the_time_and_the_system_icons() -> None:
    html = render("miniapp: assets/a/board.html")
    status = re.search(r'<div class="dv-status dv-mini-status">(.*?)</div>', html)
    assert status is not None
    assert '<span class="dv-time">9:41</span><i class="dv-island"></i>' in status.group(1)
    sys_icons = re.search(r'<span class="dv-sys">(.*?)</span>', status.group(1))
    assert sys_icons is not None
    assert sys_icons.group(1).count("<svg") == 3


def test_the_miniapp_caption_names_the_bot() -> None:
    assert "<figcaption>Status Bot: miniapp 390 x 788</figcaption>" in render(
        "bot: Status Bot\nminiapp: assets/a/board.html"
    )
    assert "<figcaption>Bot: miniapp 390 x 788</figcaption>" in render(
        "miniapp: assets/a/board.html"
    )


def test_the_miniapp_header_follows_the_page_theme() -> None:
    dark = (
        '@media (prefers-color-scheme:dark){:root:not([data-theme="light"]) '
        ":is(.dv-block,.dv-zoom){"
    )
    assert dark in device.CSS
    assert ':root[data-theme="dark"] :is(.dv-block,.dv-zoom){--dv-head-bg:#000000' in device.CSS
    assert "background:var(--dv-head-bg)" in device.CSS


def test_frames_keep_the_order_of_the_lines_in_one_wrapping_row() -> None:
    html = render("desktop: assets/a.html\nphone: assets/b.png\nminiapp: assets/c.html")
    order = re.findall(r'class="dv-frame dv-frame-(\w+)"', html)
    assert order == ["desktop", "phone", "miniapp"]
    assert html.count('<div class="dv-row">') == 1
    assert re.search(r"\.dv-row\{[^}]*flex-wrap:wrap", device.CSS)


def test_the_caption_sits_above_the_row_and_takes_the_inline_marks() -> None:
    html = render("phone: assets/a.html\ncaption: The <board>")
    assert '<span class="dv-cap"><em>The &lt;board&gt;</em></span>' in html
    assert html.index("dv-cap") < html.index("dv-row")


def test_a_block_with_no_caption_and_no_locales_has_no_header() -> None:
    html = render("phone: assets/a.html")
    assert "dv-head" not in html
    assert "lw-tab" not in html


def test_an_image_fills_the_frame_and_a_board_takes_its_data_source() -> None:
    html = render(
        "phone: assets/a.png\ntablet: assets/b.svg",
        source=lambda url: "data:image/svg+xml;base64,AA" if url.endswith(".svg") else None,
    )
    assert '<img src="../../assets/a.png"' in html
    assert '<img src="data:image/svg+xml;base64,AA"' in html
    assert re.search(r"\.dv-media img\{[^}]*width:100%", device.CSS)


def test_a_video_asset_shows_with_controls() -> None:
    html = render("phone: assets/a.webm")
    assert re.search(r'<video src="../../assets/a.webm" controls ', html)


@pytest.mark.parametrize("name", ["ios", "android"])
def test_a_native_app_frame_is_reserved(name: str) -> None:
    error = refusal(f"phone: assets/a.html\n{name}: assets/a.html")
    assert error.message == (
        f"the {name} frame is reserved for native app frames and has no renderer yet"
    )
    assert error.line == FENCE + 2
    assert FRAMES[name].reserved


@pytest.mark.parametrize(
    "value",
    [
        "https://status.example.com/",
        "//cdn.example.com/a.html",
        "data:text/html,x",
        "java\tscript:x",
    ],
)
def test_a_url_asset_refuses(value: str) -> None:
    error = refusal(f"phone: {value}")
    assert "a spec page loads no URL" in error.message
    assert error.line == FENCE + 1


@pytest.mark.parametrize("value", ["board.html", "/assets/a.html", "assets/../secret.html"])
def test_a_path_outside_assets_refuses(value: str) -> None:
    assert "must be a path under assets/" in refusal(f"phone: {value}").message


def test_an_unknown_extension_refuses() -> None:
    error = refusal("caption: x\n\nphone: assets/a.pdf")
    assert "'assets/a.pdf' is no .html" in error.message
    assert error.line == FENCE + 3


def test_a_fragment_after_an_image_refuses() -> None:
    assert "only after an .html asset" in refusal("phone: assets/a.png#top").message


def test_an_unknown_line_refuses_with_its_line_number() -> None:
    error = refusal("phone: assets/a.html\nwatch: assets/a.html")
    assert error.message.startswith("the device block has no line 'watch:'")
    assert "ios:" not in error.message
    assert error.line == FENCE + 2


def test_a_line_with_no_key_refuses_with_its_line_number() -> None:
    error = refusal("phone: assets/a.html\n\njust words")
    assert error.message == "'just words' is no device line such as 'phone: assets/<file>'"
    assert error.line == FENCE + 3


def test_a_repeated_field_and_an_empty_value_refuse() -> None:
    assert refusal("url: a\nurl: b\nphone: assets/a.html").line == FENCE + 2
    assert refusal("phone:").message == "the line 'phone:' has no value"


def test_a_block_with_no_frame_refuses_on_the_fence() -> None:
    error = refusal("url: status.example.com")
    assert error.line == FENCE
    assert "no frame line" in error.message


def test_an_info_string_part_after_the_name_refuses() -> None:
    error = refusal("phone: assets/a.html", info=Info("device", title="x"))
    assert error.line == FENCE


def test_a_locale_path_without_locales_refuses() -> None:
    error = refusal(f"phone: {ASSET}")
    assert "has no locales: line" in error.message
    assert error.line == FENCE + 1


def test_locales_give_one_pane_of_frames_per_locale_and_one_switch() -> None:
    html = render(f"locales: en, ru\nphone: {ASSET}\ndesktop: assets/shared.png")
    assert 'data-lw-group="locale"' in html
    assert html.count('class="lw-tab"') == 2
    assert html.index("lw-tabs") < html.index("lw-pane")
    panes = re.findall(r'<div class="lw-pane" data-lw-pane="(\w+)">', html)
    assert panes == ["en", "ru"]
    sources = re.findall(r'<iframe src="([^"]*)"', html)
    assert sources == [
        "../../assets/2026-12-13-status-app/board.en.html",
        "../../assets/2026-12-13-status-app/board.ru.html",
    ]
    assert html.count('<img src="../../assets/shared.png"') == 2
    assert html.count('<div class="dv-row">') == 2


def missing_ru(url: str) -> str | None:
    return f"the image {url} has no file" if ".ru." in url or "gone" in url else None


def test_a_missing_locale_file_renders_a_box_and_warns_with_the_locale() -> None:
    run = Run()
    html = render(f"locales: en, ru\nphone: {ASSET}", run=run, check=missing_ru, placeholder=True)
    file = "assets/2026-12-13-status-app/board.ru.html"
    assert f'<span class="missing-asset">image missing: {file}</span>' in html
    assert len(iframes(html)) == 1
    assert run.warnings == [(f"locale 'ru': the image {file} has no file", FENCE + 2)]


def test_a_missing_locale_file_refuses_with_the_locale_without_placeholders() -> None:
    error = refusal(f"locales: en, ru\nphone: {ASSET}", check=missing_ru)
    assert error.message.startswith("locale 'ru': the image")
    assert error.line == FENCE + 2


def test_a_missing_shared_file_warns_once_and_names_no_locale() -> None:
    run = Run()
    render("locales: en, ru\nphone: assets/gone.html", run=run, check=missing_ru, placeholder=True)
    assert run.warnings == [("the image assets/gone.html has no file", FENCE + 2)]


def test_the_missing_check_reads_the_path_without_its_fragment() -> None:
    seen: list[str] = []

    def check(url: str) -> str | None:
        seen.append(url)
        return None

    render("desktop: assets/a.html#probes", check=check)
    assert seen == ["assets/a.html"]


def test_the_script_scales_each_iframe_to_its_frame_width() -> None:
    assert "ResizeObserver" in device.SCRIPT
    assert "scale(" in device.SCRIPT
    assert ".dv-fit" in device.SCRIPT
    assert re.search(r"\.dv-viewport\{[^}]*overflow:auto", device.CSS)


def test_the_module_offers_the_block_kind_only() -> None:
    assert list(device.BLOCKS) == ["device"]
    assert device.BLOCKS["device"] is device.render
    assert not device.INLINES
    assert not device.LEXERS


def test_each_frame_names_its_viewport_size_for_the_zoom() -> None:
    html = render("desktop: assets/a.html\nminiapp: assets/b.html")
    assert '<figure class="dv-frame dv-frame-desktop" data-w="1440" data-h="900">' in html
    assert '<figure class="dv-frame dv-frame-miniapp" data-w="390" data-h="788">' in html
