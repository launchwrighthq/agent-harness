import pytest

from agent_harness.spec.blocks import inline_marks
from agent_harness.spec.extensions import ExtensionError, Mark


def mark(name: str, content: str = "x", line: int = 7, **attrs: str) -> Mark:
    return Mark(name=name, content=content, attrs=attrs, line=line)


def render(m: Mark) -> str:
    return inline_marks.INLINES[m.name](m)


def test_the_module_offers_kbd_and_badge_only() -> None:
    assert sorted(inline_marks.INLINES) == ["badge", "kbd"]


def test_kbd_renders_a_key_cap_around_the_rendered_content() -> None:
    assert render(mark("kbd", "Ctrl+<b>C</b>")) == '<kbd class="lw-kbd">Ctrl+<b>C</b></kbd>'


def test_kbd_refuses_any_attribute_with_the_line_of_the_mark() -> None:
    with pytest.raises(ExtensionError) as caught:
        render(mark("kbd", line=12, tone="ok"))

    assert caught.value.line == 12
    assert caught.value.message == "the inline mark 'kbd' takes no attribute, not 'tone'"


def test_badge_takes_the_info_tone_by_default() -> None:
    assert render(mark("badge", "beta")) == '<span class="lw-badge lw-badge-info">beta</span>'


@pytest.mark.parametrize("tone", ["info", "ok", "warn", "danger"])
def test_badge_renders_each_tone(tone: str) -> None:
    html = render(mark("badge", "beta", tone=tone))

    assert html == f'<span class="lw-badge lw-badge-{tone}">beta</span>'


def test_badge_refuses_an_unknown_tone_with_the_line_of_the_mark() -> None:
    with pytest.raises(ExtensionError) as caught:
        render(mark("badge", line=4, tone="loud"))

    assert caught.value.line == 4
    assert caught.value.message == "the badge tone 'loud' is none of info, ok, warn, danger"


def test_badge_refuses_an_attribute_other_than_tone() -> None:
    with pytest.raises(ExtensionError) as caught:
        render(mark("badge", line=9, colour="red"))

    assert caught.value.line == 9
    assert caught.value.message == "the inline mark 'badge' takes only tone, not 'colour'"


def test_the_css_styles_both_marks_and_every_tone() -> None:
    for selector in [".lw-kbd{", ".lw-badge{"] + [f".lw-badge-{t}{{" for t in inline_marks.TONES]:
        assert selector in inline_marks.CSS


def test_the_css_gives_each_tone_a_light_and_a_dark_colour() -> None:
    css = inline_marks.CSS
    light, rest = css.split("@media (prefers-color-scheme:dark)", 1)
    system_dark, explicit_dark = rest.split(':root[data-theme="dark"]', 1)

    for block in (light, system_dark, explicit_dark):
        for tone in inline_marks.TONES:
            assert f"--lw-badge-{tone}:#" in block
            assert f"--lw-badge-{tone}-soft:#" in block
    assert ':root:not([data-theme="light"])' in system_dark
    assert "--lw-badge-info:#1F5F99" in light
    assert "--lw-badge-info:#7FB4E8" in explicit_dark
