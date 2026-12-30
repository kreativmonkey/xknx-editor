"""The design tokens match design-system.md, scale with the display and keep the contrast the
prototype checks."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from editor_gui.widgets.dpi import px
from editor_shell.widgets import tokens
from editor_shell.widgets.tokens import Density, Theme, TypeStyle
from imgui_bundle import imgui


@pytest.fixture
def context() -> Iterator[None]:
    ctx = imgui.create_context()
    imgui.get_io().set_ini_filename(None)
    io = imgui.get_io()
    io.display_size = imgui.ImVec2(800, 600)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures
    yield
    imgui.destroy_context(ctx)
    tokens.set_theme(Theme.DARK)


@pytest.mark.usefixtures("context")
def test_color_follows_the_theme() -> None:
    tokens.set_theme(Theme.LIGHT)
    try:
        assert tokens.current_theme() is Theme.LIGHT
        c = tokens.color("bg.canvas")
        assert (round(c.x * 255), round(c.y * 255), round(c.z * 255), c.w) == (
            247,
            248,
            250,
            1.0,
        )
        tokens.set_theme(Theme.DARK)
        h = tokens.color("bg.hover")
        assert round(h.w * 255) == 0x0F
        assert tokens.color_u32("bg.canvas") == imgui.get_color_u32(
            imgui.ImVec4(0x1E / 255, 0x1F / 255, 0x22 / 255, 1.0)
        )
    finally:
        tokens.set_theme(Theme.DARK)


def test_unknown_role_raises() -> None:
    with pytest.raises(KeyError):
        tokens.color("bg.nonsense")


def test_space_scales_with_px() -> None:
    assert tokens.space(4) == px(16)
    assert [tokens.space(s) for s in (0.5, 1, 2, 3, 6, 8)] == [
        px(v) for v in (2, 4, 8, 12, 24, 32)
    ]
    with pytest.raises(KeyError):
        tokens.space(5)


@pytest.mark.usefixtures("context")
def test_font_sizes_follow_the_type_scale() -> None:
    sizes = {s: tokens.font(s)[1] for s in TypeStyle}
    assert sizes[TypeStyle.title] == 18
    assert sizes[TypeStyle.caption] == sizes[TypeStyle.label] == 14
    assert sizes[TypeStyle.body] == sizes[TypeStyle.mono] == 16
    assert sizes[TypeStyle.display] == 32
    assert sizes[TypeStyle.heading] == 23


@pytest.mark.usefixtures("context")
def test_push_type_balances_the_font_stack() -> None:
    imgui.new_frame()
    before = imgui.get_font_size()
    with tokens.push_type(TypeStyle.display):
        assert imgui.get_font_size() == px(32)
    assert imgui.get_font_size() == before
    imgui.end_frame()


@pytest.mark.usefixtures("context")
@pytest.mark.parametrize("density", list(Density))
def test_use_density_pushes_and_pops_balanced(density: Density) -> None:
    imgui.new_frame()
    style = imgui.get_style()
    before = (style.frame_padding.x, style.item_spacing.y, style.scrollbar_size)
    with tokens.use_density(density):
        if density is Density.COMPACT:
            assert (style.frame_padding.x, style.frame_padding.y) == (px(6), px(3))
            assert style.scrollbar_size == px(10)
        else:
            assert (style.frame_padding.x, style.frame_padding.y) == (px(10), px(6))
            assert (style.item_spacing.y, style.cell_padding.x) == (px(8), px(8))
            assert style.scrollbar_size == px(14)
    assert (style.frame_padding.x, style.item_spacing.y, style.scrollbar_size) == before
    imgui.end_frame()


@pytest.mark.usefixtures("context")
def test_touch_forces_comfortable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("editor_gui.web.touch_used", lambda: True)
    imgui.new_frame()
    with tokens.use_density(Density.COMPACT):
        assert imgui.get_style().frame_padding.x == px(10)
    imgui.end_frame()


# --- contrast (port of docs/design/prototype/tools/contrast.py) ---------------------------------


def _rgb(h: str) -> tuple[float, float, float]:
    h = h.lstrip("#")
    return (int(h[0:2], 16) / 255, int(h[2:4], 16) / 255, int(h[4:6], 16) / 255)


def _lum(c: tuple[float, float, float]) -> float:
    def f(v: float) -> float:
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4

    r, g, b = map(f, c)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _ratio(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    hi, lo = sorted((_lum(a), _lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def _blend(fg: tuple[float, float, float], bg: tuple[float, float, float], a: float):
    return tuple(fg[i] * a + bg[i] * (1 - a) for i in range(3))


def _pairs() -> list[tuple[str, str, str, float]]:
    surf = ("bg.surface", "bg.raised", "bg.inset", "bg.selected")
    pairs: list[tuple[str, str, str, float]] = []
    for bg in ("bg.surface", "bg.canvas", "bg.inset", "bg.selected"):
        pairs.append(("text.primary", bg, bg, 4.5))
    for bg in (*surf, "bg.canvas"):
        pairs.append(("text.secondary", bg, bg, 4.5))
    pairs += [
        ("accent.text", "accent", "accent", 4.5),
        ("accent.text", "accent.hover", "accent.hover", 4.5),
        ("accent", "bg.surface", "bg.surface", 3.0),
    ]
    pairs += [("border.control", bg, bg, 3.0) for bg in surf]
    pairs += [("accent.marker", bg, bg, 3.0) for bg in (*surf, "bg.canvas")]
    pairs += [("accent.link", bg, bg, 4.5) for bg in surf]
    for s in ("success", "warning", "error", "info"):
        pairs.append((f"status.{s}", "bg.surface", "bg.surface", 3.0))
        pairs += [(f"status.{s}.text", bg, bg, 4.5) for bg in surf]
    return pairs


@pytest.mark.parametrize("theme", list(Theme))
def test_contrast_pairs_meet_their_thresholds(theme: Theme) -> None:
    roles = tokens.ROLES[theme]
    for fg, bg, _, need in _pairs():
        r = _ratio(_rgb(roles[fg]), _rgb(roles[bg]))
        assert r >= need, f"{theme.name} {fg} on {bg}: {r:.2f} < {need}"


@pytest.mark.parametrize("theme", list(Theme))
def test_status_text_on_subtle_and_primary_on_hover(theme: Theme) -> None:
    roles = tokens.ROLES[theme]
    surface = _rgb(roles["bg.surface"])
    pct = 0.15 if theme is Theme.DARK else 0.10
    for s in ("success", "warning", "error", "info"):
        fill = _blend(_rgb(roles[f"status.{s}"]), surface, pct)
        assert _ratio(_rgb(roles[f"status.{s}.text"]), fill) >= 4.5, s
    hover = roles["bg.hover"]
    alpha = int(hover[7:9], 16) / 255
    over = _blend(_rgb(hover[:7]), surface, alpha)
    assert _ratio(_rgb(roles["text.primary"]), over) >= 4.5


@pytest.mark.usefixtures("context")
def test_display_dpi_and_user_font_scale_each_apply_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("imgui_bundle.hello_imgui.dpi_window_size_factor", lambda: 1.5)
    style = imgui.get_style()
    style.font_scale_dpi = 1.5
    style.font_scale_main = 1.25
    imgui.new_frame()
    try:
        with tokens.push_type(TypeStyle.body):
            assert imgui.get_font_size() == 30
            assert tokens.font(TypeStyle.body)[1] == 16
    finally:
        imgui.end_frame()


@pytest.mark.usefixtures("context")
@pytest.mark.parametrize("theme", list(Theme))
def test_hosted_labels_and_input_hints_use_readable_secondary_text(
    theme: Theme,
) -> None:
    from editor_shell.theme import apply_xknx

    apply_xknx(theme)
    imgui.new_frame()
    try:
        imgui.set_next_window_size((400, 200))
        imgui.begin("Labels")
        vertices = imgui.get_window_draw_list().vtx_buffer
        secondary = tokens.color_u32("text.secondary")
        imgui.text_disabled("Name")
        assert vertices[len(vertices) - 1].col == secondary
        imgui.input_text_with_hint("##field", "Name", "")
        assert vertices[len(vertices) - 1].col == secondary
        imgui.begin_disabled()
        imgui.text("Name")
        assert vertices[len(vertices) - 1].col >> 24 < 255
        imgui.end_disabled()
    finally:
        imgui.end()
        imgui.end_frame()


@pytest.mark.parametrize("theme", list(Theme))
def test_secondary_contrast_on_panels_and_hovered_rows(theme: Theme) -> None:
    roles = tokens.ROLES[theme]
    secondary = _rgb(roles["text.secondary"])
    hover = roles["bg.hover"]
    for role, value in roles.items():
        if role.startswith("bg.") and role != "bg.hover":
            bg = _rgb(value)
            hovered = _blend(_rgb(hover), bg, int(hover[7:], 16) / 255)
            assert _ratio(secondary, bg) >= 4.5, role
            assert _ratio(secondary, hovered) >= 4.5, role
