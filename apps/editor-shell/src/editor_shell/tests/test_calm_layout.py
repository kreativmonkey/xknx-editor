from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import replace
from pathlib import Path

import editor_gui
import pytest
from editor_gui import web
from editor_gui.strings import get_locale, set_locale
from editor_gui.web.touch import ImGuiTouchUi, TouchGestures
from editor_gui.widgets.icon_button import ICON_ERROR
from imgui_bundle import hello_imgui, imgui

from editor_shell.host import FocusRequest
from editor_shell.shell import Shell
from editor_shell.strings import S
from editor_shell.tests.support import (
    Host,
    Rect,
    center,
    click,
    context,
    data_dir,
    frame,
    tap,
)
from editor_shell.widgets import activity_rail, right_sidebar, shell_topbar
from editor_shell.widgets import sidebar as sidebar_module
from editor_shell.widgets.tokens import color_u32

__all__ = ["context", "data_dir"]
pytestmark = pytest.mark.usefixtures("context")


def test_view_switches_keep_the_wide_frame_in_place() -> None:
    shell = Shell(Host())
    shell.open("devices")
    frame(shell, 1600)
    editor = shell.rects["editor"]
    right = shell.rects["right_column"]
    click(shell, shell.rects["left_rail:catalog"], 1600)
    assert shell.tabs.active == "panel:catalog"
    assert shell.rects["editor"] == editor
    assert shell.rects["right_column"] == right
    assert shell.state()["left_stack"]["panels"] == ["devices"]


def test_operations_use_the_right_column_without_taking_an_editor_tab() -> None:
    host = Host()
    shell = Shell(host)
    shell.open("panel:editor:device:1", pin=True)
    frame(shell)
    host.operations = (1, 2)
    host.requests.append(FocusRequest("operations"))
    frame(shell)
    assert shell.state()["operations"] == {"running": 1, "failed": 2}
    assert shell.tabs.active == "panel:editor:device:1"
    click(shell, shell.rects["right_rail:operations"])
    assert shell.state()["right_stack"]["panels"] == ["operations"]
    assert shell.state()["left_stack"]["collapsed"]
    assert all(t.key != "panel:operations" for t in shell.tabs.tabs)
    click(shell, shell.rects["left_rail_toggle"])
    assert shell.state()["right_stack"]["collapsed"]
    assert shell.tabs.active == "panel:editor:device:1"


def test_closing_other_column_restores_the_stack_and_width_the_budget_folded() -> None:
    shell = Shell(Host())
    shell.open("devices", pin=True)
    frame(shell)
    shell.set_layout(
        left_panels=["devices", "catalog"],
        left_folded=["catalog"],
        left_heights={"devices": 310},
        list_width=332,
        right_collapsed=True,
    )
    frame(shell)
    before = shell.state()["left_stack"]
    left_rect = shell.rects["left_column"]
    click(shell, shell.rects["right_rail:operations"])
    assert shell.state()["left_stack"]["collapsed"]
    frame(shell)
    click(shell, shell.rects["right_collapse"])
    frame(shell)
    assert shell.state()["left_stack"] == before
    assert shell.state()["list_width"] == 332
    assert shell.rects["left_column"] == left_rect
    assert shell.state()["right_stack"]["collapsed"]


@pytest.mark.parametrize("gesture", ["header", "shortcut", "active_icon"])
def test_a_manually_collapsed_column_stays_closed(gesture: str) -> None:
    shell = Shell(Host())
    shell.open("devices", pin=True)
    frame(shell)
    shell.set_layout(left_panels=["devices"], right_collapsed=True)
    frame(shell)
    if gesture == "shortcut":
        io = imgui.get_io()
        io.add_key_event(imgui.Key.mod_ctrl, True)
        io.add_key_event(imgui.Key.b, True)
        frame(shell)
        io.add_key_event(imgui.Key.b, False)
        io.add_key_event(imgui.Key.mod_ctrl, False)
        frame(shell)
    else:
        button = "left_collapse" if gesture == "header" else "left_rail:devices"
        click(shell, shell.rects[button])
    assert shell.state()["left_stack"]["collapsed"]
    click(shell, shell.rects["right_rail:operations"])
    frame(shell)
    click(shell, shell.rects["right_collapse"])
    assert shell.state()["left_stack"]["collapsed"]


def test_auto_collapse_is_persisted_per_workspace_across_restart() -> None:
    shell = Shell(Host())
    frame(shell)
    shell.set_layout(
        left_panels=["devices", "catalog"], list_width=332, right_collapsed=True
    )
    shell.set_layout(right_panels=["operations"])
    shell.set_workspace("diagnostics")
    assert not shell.state()["left_stack"]["auto_collapsed"]

    restored = Shell(Host())
    restored.set_workspace("planning")
    restored.open("health")
    frame(restored)
    assert restored.state()["left_stack"]["auto_collapsed"]
    click(restored, restored.rects["right_collapse"])
    assert restored.state()["left_stack"]["panels"] == ["devices", "catalog"]
    assert not restored.state()["left_stack"]["collapsed"]
    assert not restored.state()["left_stack"]["auto_collapsed"]
    assert restored.state()["list_width"] == 332


@pytest.mark.parametrize("focus_mode", [False, True])
def test_budget_collapse_survives_viewport_resizes(focus_mode: bool) -> None:
    shell = Shell(Host())
    shell.open("devices", pin=True)
    frame(shell)
    shell.set_layout(
        left_panels=["devices", "catalog"], list_width=332, right_collapsed=True
    )
    before = shell.state()["left_stack"]
    shell.set_layout(right_panels=["operations"])
    folded = shell.state()["left_stack"]
    assert folded["auto_collapsed"]
    shell.set_layout(focus_mode=focus_mode)
    for width in (800, 1400, 1600):
        frame(shell, width)
        assert shell.state()["left_stack"] == folded
    shell.set_layout(focus_mode=False)
    frame(shell, 1600)
    click(shell, shell.rects["right_collapse"], 1600)
    assert shell.state()["left_stack"] == folded
    assert shell.state()["right_stack"]["collapsed"]
    frame(shell)
    assert shell.state()["left_stack"] == folded
    shell.set_layout(right_collapsed=False)
    frame(shell)
    click(shell, shell.rects["right_collapse"])
    assert shell.state()["left_stack"] == before
    assert shell.state()["list_width"] == 332


@pytest.mark.parametrize("width", [1400, 1600, 999, 400])
def test_space_budget_changes_only_the_1000_to_1399_px_layout(width: int) -> None:
    shell = Shell(Host())
    frame(shell, width)
    shell.set_layout(left_panels=["devices"], right_panels=["operations"])
    frame(shell, width)
    assert not shell.state()["left_stack"]["collapsed"]
    assert not shell.state()["right_stack"]["collapsed"]
    shell.set_layout(right_collapsed=True)
    frame(shell, width)
    assert not shell.state()["left_stack"]["collapsed"]
    if width < 1000:
        assert "right_edge_strip" not in shell.rects


@pytest.mark.parametrize(("side", "touch_used"), [("left", False), ("right", True)])
def test_edge_strip_reopens_the_stack_clear_of_the_editor(
    side: str, touch_used: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(web, "_touch", [touch_used])
    shell = Shell(Host())
    shell.open("panel:editor:device:1", pin=True)
    frame(shell)
    other = "right" if side == "left" else "left"
    shell.set_layout(left_panels=["devices", "catalog"], right_panels=["operations"])
    if side == "right":
        shell.set_layout(left_collapsed=False)
    frame(shell)

    strip = shell.rects[f"{side}_edge_strip"]
    assert strip[2] - strip[0] == 44
    assert strip[3] - strip[1] == 88
    for tab in shell.tabs.geometry.values():
        assert strip[1] >= tab.body[3]
    editor = shell.rects["editor"]
    if side == "left":
        assert strip[2] <= editor[0]
    else:
        assert strip[0] >= editor[2]
    tab_top = min(tab.body[1] for tab in shell.tabs.geometry.values())
    assert center(strip)[1] == pytest.approx((editor[3] + tab_top) / 2, abs=3)
    imgui.render()
    assert color_u32("bg.selected") in _paint_colors(
        (strip[0], tab_top, strip[2], editor[3])
    )
    before = shell.state()[f"{side}_stack"]

    if touch_used:
        touch = TouchGestures(ImGuiTouchUi(imgui.get_io()))
        tap(shell, touch, strip, 1280)
    else:
        click(shell, strip)
    frame(shell)
    assert shell.state()[f"{side}_stack"]["panels"] == before["panels"]
    assert not shell.state()[f"{side}_stack"]["collapsed"]
    assert not shell.state()[f"{side}_stack"]["auto_collapsed"]
    assert shell.state()[f"{other}_stack"]["auto_collapsed"]
    assert f"{side}_edge_strip" not in shell.rects


@pytest.mark.parametrize("scale", [1.10, 1.25])
@pytest.mark.parametrize("side", ["left", "right"])
def test_edge_strip_fills_its_gutter_at_fractional_scale(
    scale: float, side: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(hello_imgui, "dpi_window_size_factor", lambda: scale)
    shell = Shell(Host())
    shell.open("devices", pin=True)
    shell.set_layout(left_collapsed=True, right_collapsed=True)
    frame(shell, width=1280 * scale, height=700 * scale)
    strip = shell.rects[f"{side}_edge_strip"]
    editor = shell.rects["editor"]
    if side == "left":
        assert strip[2] == editor[0]
    else:
        assert strip[0] == editor[2]
    assert strip[2] - strip[0] >= 44 * scale
    rail = shell.rects[f"{side}_rail"]
    if side == "left":
        assert strip[0] == rail[2]
    else:
        assert strip[2] == rail[0]


def _paint_colors(rect: Rect) -> set[int]:
    low_x, low_y, high_x, high_y = rect
    return {
        vertex.col
        for draw in imgui.get_draw_data().cmd_lists
        for vertex in draw.vtx_buffer
        if low_x <= vertex.pos.x <= high_x and low_y <= vertex.pos.y <= high_y
    }


def test_collapsed_rails_mark_every_stack_entry() -> None:
    shell = Shell(Host())
    shell.open("devices", pin=True)
    frame(shell, 1600)
    shell.set_layout(
        left_panels=["devices", "catalog"],
        right_panels=["inspector", "operations"],
        left_collapsed=True,
        right_collapsed=True,
    )
    frame(shell, 1600)
    imgui.render()
    marker, fill = color_u32("accent.marker"), color_u32("bg.selected")
    for marked in (
        "left_rail:devices",
        "left_rail:catalog",
        "right_rail:inspector",
        "right_rail:operations",
    ):
        assert {marker, fill} <= _paint_colors(shell.rects[marked])
    assert {marker, fill}.isdisjoint(
        _paint_colors(shell.rects["left_rail:group_addresses"])
    )
    strip = shell.rects["left_edge_strip"]
    assert fill not in _paint_colors((strip[0], 0, strip[2], 700))
    shell.set_layout(left_collapsed=False, right_collapsed=False)
    frame(shell, 1600)
    imgui.render()
    active = _paint_colors(shell.rects["left_rail:devices"])
    assert {marker, color_u32("bg.region.side")} <= active
    assert fill not in active


def test_focus_escape_restores_stacks_and_editor_geometry() -> None:
    shell = Shell(Host())
    shell.open("devices", pin=True)
    frame(shell, 1600)
    shell.set_layout(
        left_panels=["devices", "catalog"], right_panels=["inspector", "operations"]
    )
    frame(shell, 1600)
    before = shell.state()
    editor = shell.rects["editor"]
    click(shell, shell_topbar.rects()["focus"], 1600)
    assert shell.state()["focus_mode"]
    assert "left_rail:devices" not in shell.rects
    assert "right_rail:operations" not in shell.rects
    io = imgui.get_io()
    io.add_key_event(imgui.Key.escape, True)
    frame(shell, 1600)
    io.add_key_event(imgui.Key.escape, False)
    frame(shell, 1600)
    assert shell.state() == before
    assert shell.rects["editor"] == editor


def test_column_header_and_keyboard_toggle_keep_the_stack() -> None:
    shell = Shell(Host())
    shell.open("devices")
    frame(shell)
    click(shell, shell.rects["left_collapse"])
    assert shell.state()["left_stack"]["collapsed"]
    io = imgui.get_io()
    io.add_key_event(imgui.Key.mod_ctrl, True)
    io.add_key_event(imgui.Key.b, True)
    frame(shell)
    io.add_key_event(imgui.Key.b, False)
    frame(shell)
    assert shell.state()["left_stack"]["panels"] == ["devices"]
    assert not shell.state()["left_stack"]["collapsed"]
    io.add_key_event(imgui.Key.mod_shift, True)
    frame(shell)
    io.add_key_event(imgui.Key.b, True)
    frame(shell)
    io.add_key_event(imgui.Key.b, False)
    frame(shell)
    assert shell.state()["focus_mode"]
    io.add_key_event(imgui.Key.b, True)
    frame(shell)
    assert not shell.state()["focus_mode"]


def test_long_press_opens_pin_alongside(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(web, "_touch", [True])
    shell = Shell(Host())
    shell.open("devices")
    frame(shell, 1600)
    touch = TouchGestures(ImGuiTouchUi(imgui.get_io()))
    x, y = center(shell.rects["left_rail:catalog"])
    touch.handle({"p": "down", "x": x, "y": y}, 0)
    frame(shell, 1600)
    touch.handle({"p": "hold", "x": x, "y": y}, 0.5)
    touch.handle({"p": "up", "x": x, "y": y}, 0.6)
    for _ in range(4):
        frame(shell, 1600)
    tap(shell, touch, shell.rects["left_pin:catalog"], 1600)
    assert shell.state()["left_stack"]["panels"] == ["devices", "catalog"]
    assert not shell.tabs.tabs


def test_modifier_click_and_fold_are_saved_per_workspace() -> None:
    shell = Shell(Host())
    shell.open("devices")
    frame(shell, 1600)
    io = imgui.get_io()
    io.add_key_event(imgui.Key.mod_ctrl, True)
    click(shell, shell.rects["left_rail:catalog"], 1600)
    io.add_key_event(imgui.Key.mod_ctrl, False)
    frame(shell, 1600)
    click(shell, shell.rects["left_fold:catalog"], 1600)
    assert shell.state()["left_stack"]["folded"] == ["catalog"]
    shell.set_workspace("diagnostics")
    assert shell.state()["left_stack"]["panels"] == ["devices"]
    assert shell.state()["left_stack"]["folded"] == []
    restored = Shell(Host())
    restored.set_workspace("planning")
    assert restored.state()["left_stack"]["panels"] == ["devices", "catalog"]
    assert restored.state()["left_stack"]["folded"] == ["catalog"]


@pytest.mark.parametrize("width", [400, 800])
def test_operations_chip_opens_a_sheet_without_activating_a_tab(
    width: int,
    russian_touch: None,
) -> None:
    host = Host()
    host.operations = (1, 2)
    shell = Shell(host)
    shell.open("catalog")
    frame(shell, width)
    assert "right_rail:operations" not in shell.rects
    rects = shell_topbar.rects()
    left, top, right, bottom = rects["operations"]
    assert left >= 0 and right <= width
    assert min(right - left, bottom - top) >= 44
    for key in ("pill", "workspace"):
        other_left, other_top, other_right, other_bottom = rects[key]
        assert (
            right <= other_left
            or other_right <= left
            or bottom <= other_top
            or other_bottom <= top
        )
    touch = TouchGestures(ImGuiTouchUi(imgui.get_io()))
    tap(shell, touch, rects["operations"], width)
    assert shell.state()["operations_sheet"]
    assert shell.tabs.active == "panel:catalog"
    assert host.drawn[-1][0] == "operations"
    sheet = next(
        window
        for window in imgui.get_current_context().windows
        if window.active and window.name == "###xknx_operations_sheet"
    )
    assert sheet.size.x == (width if width == 400 else right_sidebar.SHEET_WIDTH)


def test_operations_badge_reports_failure_count_and_summary() -> None:
    panel = next(panel for panel in right_sidebar.PANELS if panel.key == "operations")
    item = right_sidebar.rail_item(panel, running=1, failed=2)
    assert item.rail_badge is not None
    assert item.rail_badge.text == "2"
    assert item.rail_badge.icon and item.rail_badge.role == "error"
    assert item.tooltip_detail == "1 running · 2 failed"
    running = right_sidebar.rail_item(panel, running=2, failed=0)
    assert running.rail_badge is not None
    assert running.rail_badge.text == "2"
    assert running.rail_badge.role == "info"


@pytest.fixture
def russian_touch(monkeypatch: pytest.MonkeyPatch, context: None) -> Iterator[None]:
    fonts = Path(editor_gui.__file__).parent / "assets" / "fonts"
    imgui.get_io().fonts.add_font_from_file_ttf(str(fonts / "XKNXSans-Regular.ttf"), 14)
    old = get_locale()
    set_locale("ru")
    monkeypatch.setattr(web, "_touch", [True])
    try:
        yield
    finally:
        set_locale(old)


@pytest.mark.usefixtures("russian_touch")
def test_localized_operations_badge_fits_inside_the_touch_rail(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    host = Host()
    host.operations = (2, 3)
    shell = Shell(host)
    draws: list[tuple[sidebar_module.SidebarBadge, Rect]] = []
    draw_badge = activity_rail.draw_badge

    def capture(
        draw: imgui.ImDrawList,
        value: sidebar_module.SidebarBadge,
        right: float,
        top: float,
        height: float,
        room: float,
        *,
        compact: bool = False,
        pulse: bool = False,
    ) -> float:
        left = draw_badge(
            draw, value, right, top, height, room, compact=compact, pulse=pulse
        )
        draws.append((value, (left, top, right, top + height)))
        return left

    monkeypatch.setattr(activity_rail, "draw_badge", capture)
    frame(shell, 1600)
    ((value, (left, top, right, bottom)),) = draws
    rail_left, rail_top, rail_right, rail_bottom = shell.rects["right_rail:operations"]
    assert value == sidebar_module.SidebarBadge("3", "error", ICON_ERROR)
    assert rail_left <= left < right <= rail_right
    assert rail_top <= top < bottom <= rail_bottom
    label = right_sidebar.PANELS[1].label()
    assert imgui.calc_text_size(label).x > rail_right - rail_left


def test_operations_chip_pulses_while_retaining_failure_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    host = Host()
    host.operations = (1, 2)
    shell = Shell(host)
    accents: list[str] = []
    labels: list[Sequence[tuple[str, str]]] = []
    color = shell_topbar.color_u32
    button = shell_topbar._button  # pyright: ignore[reportPrivateUsage]

    def capture_color(role: str) -> int:
        if role == "accent.marker":
            accents.append(role)
        return color(role)

    def capture_button(
        name: str,
        parts: Sequence[tuple[str, str]],
        height: float,
        *,
        bordered: bool,
        min_width: float = 0,
        navigable: bool = False,
    ) -> bool:
        if name == "operations":
            labels.append(parts)
        return button(
            name,
            parts,
            height,
            bordered=bordered,
            min_width=min_width,
            navigable=navigable,
        )

    monkeypatch.setattr(shell_topbar, "color_u32", capture_color)
    monkeypatch.setattr(shell_topbar, "_button", capture_button)
    frame(shell, 800)
    assert accents == []
    assert labels == [
        [
            (
                f"{ICON_ERROR} {S.SHELL_OPERATIONS_COUNT.format(count=3)}",
                "status.error.text",
            )
        ]
    ]
    shell.operation_added()
    frame(shell, 800)
    assert accents == ["accent.marker"]
    assert labels[0] == labels[1]


def test_operation_selects_the_device_while_a_bound_editor_stays_active() -> None:
    host = Host()
    shell = Shell(host)
    shell.open_panel("editor", selection=("device", "1"), pin=True)
    frame(shell)
    shell.select_operation_device(2)
    frame(shell)
    frame(shell)
    assert host.selection() == ("device", "2")
    assert shell.tabs.active == "panel:editor:device:1"


@pytest.mark.parametrize("offset", [-12, 12])
def test_dragging_a_stack_splitter_saves_heights_on_release(offset: int) -> None:
    shell = Shell(Host())
    shell.open("devices")
    frame(shell, 1600)
    shell.set_layout(left_panels=["devices", "catalog"])
    frame(shell, 1600)
    x, y = center(shell.rects["left_splitter:devices:catalog"])
    y += offset
    io = imgui.get_io()
    io.add_mouse_pos_event(x, y)
    frame(shell, 1600)
    io.add_mouse_button_event(0, True)
    frame(shell, 1600)
    io.add_mouse_pos_event(x, y - 250)
    frame(shell, 1600)
    assert shell.state()["left_stack"]["heights"]["devices"] == 120
    assert Shell(Host()).state()["left_stack"]["heights"] == {}
    io.add_mouse_button_event(0, False)
    frame(shell, 1600)
    assert (
        Shell(Host()).state()["left_stack"]["heights"]
        == shell.state()["left_stack"]["heights"]
    )


@pytest.mark.parametrize("control", ["above", "fold", "remove"])
def test_pressing_controls_near_a_stack_splitter_does_not_resize(
    monkeypatch: pytest.MonkeyPatch,
    control: str,
) -> None:
    monkeypatch.setattr(web, "_touch", [True])
    host = Host()
    rects = {}

    def bottom_control() -> None:
        imgui.set_cursor_pos_y(
            imgui.get_cursor_pos_y() + imgui.get_content_region_avail().y - 44
        )
        imgui.button("Bottom", imgui.ImVec2(44, 44))
        low, high = imgui.get_item_rect_min(), imgui.get_item_rect_max()
        rects["bottom"] = (low.x, low.y, high.x, high.y)

    next(p for p in host.panels() if p.name == "topology").render = bottom_control
    shell = Shell(host)
    shell.open("devices")
    frame(shell, 1600)
    shell.set_layout(left_panels=["devices", "catalog"])
    frame(shell, 1600)
    rect = (
        rects["bottom"]
        if control == "above"
        else shell.rects[f"left_{control}:catalog"]
    )
    x = center(rect)[0]
    y = rect[3] - 5 if control == "above" else rect[1] + 5
    io = imgui.get_io()
    io.add_mouse_pos_event(x, y)
    frame(shell, 1600)
    io.add_mouse_button_event(0, True)
    frame(shell, 1600)
    io.add_mouse_pos_event(x, y - 8 if control == "above" else y + 8)
    frame(shell, 1600)
    io.add_mouse_button_event(0, False)
    frame(shell, 1600)
    assert not shell.state()["left_stack"]["heights"]
    if control == "fold":
        assert shell.state()["left_stack"]["folded"] == ["catalog"]
    if control == "remove":
        assert shell.state()["left_stack"]["panels"] == ["devices"]


def test_welcome_remains_in_the_center_with_idle_or_open_operations() -> None:
    host = Host()
    host.is_open = False
    shell = Shell(host)
    frame(shell, 1600)
    click(shell, shell.rects["right_rail:operations"], 1600)
    frame(shell, 1600)
    assert any(panel[0] == "operations" for panel in host.drawn)
    for workspace in ("planning", "commissioning"):
        shell.set_workspace(workspace)
        frame(shell, 1600)
        for key in ("new", "open", "recover"):
            assert shell.rects[key][2] < shell.rects["right_column"][0]
    click(shell, shell.rects["recover"], 1600)
    frame(shell, 1600)
    assert host.calls[-1] == "recover"
    assert any(panel[0] == "recover" for panel in host.drawn)
    assert "panel:recover" in shell.tabs.geometry
    assert {"new", "open", "recover"}.isdisjoint(shell.rects)


@pytest.mark.parametrize("width", [400, 800, 1600])
def test_projectless_monitor_tab_remains_reachable_after_selecting_devices(
    width: int,
) -> None:
    host = Host()
    host.is_open = False
    shell = Shell(host)
    shell.set_workspace("diagnostics")
    frame(shell, width)
    actions = {"new", "open", "recover"}
    assert actions <= shell.rects.keys()

    def select_view(key: str) -> None:
        if width == 1600:
            click(shell, shell.rects[f"left_rail:{key}"], width)
        else:
            if width == 400:
                click(shell, shell_topbar.rects()["nav"], width)
            click(shell, sidebar_module.item_rects()[key], width)
            if width == 400:
                io = imgui.get_io()
                io.delta_time = io.mouse_double_click_time + 0.01
        frame(shell, width)

    select_view("bus_monitor")
    assert host.monitor_destination == "bus_monitor"
    assert shell.tabs.active == "panel:monitor"
    assert any(name == "monitor" for name, *_ in host.drawn)
    assert actions.isdisjoint(shell.rects)
    monitor = "panel:monitor"
    pin = shell.tabs.geometry[monitor].pin
    assert pin is not None
    click(shell, pin, width)
    assert shell.tabs.tabs[0].pinned

    host.drawn.clear()
    select_view("devices")
    assert shell.tabs.active is None
    assert [tab.key for tab in shell.tabs.tabs] == [monitor]
    assert set(shell.tabs.geometry) == {monitor}
    assert actions <= shell.rects.keys()
    assert all(name != "editor" for name, *_ in host.drawn)
    host.drawn.clear()
    frame(shell, width)
    assert all(name not in {"editor", "monitor"} for name, *_ in host.drawn)

    click(shell, shell.tabs.geometry[monitor].body, width)
    assert shell.tabs.active == monitor
    assert any(name == "monitor" for name, *_ in host.drawn)
    assert actions.isdisjoint(shell.rects)
    click(shell, shell.tabs.geometry[monitor].close, width)
    frame(shell, width)
    assert shell.tabs.active is None
    assert actions <= shell.rects.keys()
    assert not shell.tabs.geometry
    assert all(
        not win.active or "##editor_tabs" not in win.name
        for win in imgui.get_current_context().windows
    )


@pytest.mark.parametrize("selection", [None, ("device", "1")])
def test_projectless_focus_requests_keep_tabs_and_show_welcome(
    selection: tuple[str, str] | None,
) -> None:
    host = Host()
    host.is_open = False
    shell = Shell(host)
    shell.open("bus_monitor", pin=True)
    frame(shell)
    host.requests.append(FocusRequest("editor", selection))
    frame(shell)
    assert shell.tabs.active is None
    assert [tab.key for tab in shell.tabs.tabs] == ["panel:monitor"]
    assert {"new", "open", "recover"} <= shell.rects.keys()
    assert host.selected == []


@pytest.mark.parametrize("width", [400, 800])
def test_responsive_navigation_keeps_the_saved_wide_stack(width: int) -> None:
    shell = Shell(Host())
    shell.open("devices")
    shell.set_layout(left_panels=["devices", "catalog"], left_folded=["catalog"])
    frame(shell, width)
    before = shell.state()["left_stack"]
    if width == 400:
        click(shell, shell_topbar.rects()["nav"], width)
    click(shell, sidebar_module.item_rects()["health"], width)
    assert shell.tabs.active == "panel:health"
    assert shell.state()["left_stack"] == before
    frame(shell, 1600)
    assert shell.state()["left_stack"] == before

    restored = Shell(Host())
    restored.open("health")
    frame(restored, width)
    assert restored.state()["left_stack"] == before


def test_focus_suspends_below_wide_and_resumes_on_return() -> None:
    shell = Shell(Host())
    shell.open("devices")
    frame(shell, 1600)
    before = shell.state()["left_stack"]
    shell.set_layout(focus_mode=True)
    frame(shell, 1600)
    assert "operations" not in shell_topbar.rects()
    frame(shell, 400)
    assert {"nav", "workspace", "operations"} <= shell_topbar.rects().keys()
    frame(shell, 800)
    assert {"workspace", "operations"} <= shell_topbar.rects().keys()
    frame(shell, 1600)
    assert set(shell_topbar.rects()) == {"focus"}
    assert shell.state()["left_stack"] == before


def test_disabled_rail_reason_on_touch_and_in_stack_menu(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(web, "_touch", [True])
    shell = Shell(Host())
    shell.set_workspace("handover")
    reason = S.SHELL_HOME_ASSISTANT_UNAVAILABLE
    messages: list[str] = []
    text_wrapped = imgui.text_wrapped

    def record(message: str) -> None:
        text_wrapped(message)
        if imgui.internal.get_current_window().flags & imgui.WindowFlags_.popup:
            messages.append(message)

    monkeypatch.setattr(imgui, "text_wrapped", record)
    frame(shell, 1600)
    touch = TouchGestures(ImGuiTouchUi(imgui.get_io()))
    x, y = center(shell.rects["left_rail:home_assistant"])
    touch.handle({"p": "down", "x": x, "y": y}, 0)
    frame(shell, 1600)
    touch.handle({"p": "hold", "x": x, "y": y}, 0.5)
    touch.handle({"p": "up", "x": x, "y": y}, 0.6)
    for _ in range(4):
        frame(shell, 1600)
    assert reason in messages
    assert not shell.host.project_service.loading
    imgui.get_io().add_key_event(imgui.Key.escape, True)
    frame(shell, 1600)
    imgui.get_io().add_key_event(imgui.Key.escape, False)
    frame(shell, 1600)
    messages.clear()
    tap(shell, touch, shell.rects["left_stack_menu"], 1600)
    assert reason in messages
    assert "home_assistant" not in shell.state()["left_stack"]["panels"]


def test_a_new_right_registry_entry_renders_without_a_second_mapping(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    inspector = next(
        panel for panel in right_sidebar.PANELS if panel.key == "inspector"
    )
    drawn: list[Shell] = []
    auxiliary = replace(
        inspector, key="extra", label=lambda: "Extra", render=drawn.append
    )
    monkeypatch.setattr(right_sidebar, "PANELS", (*right_sidebar.PANELS, auxiliary))
    shell = Shell(Host())
    shell.open("devices")
    frame(shell, 1600)
    click(shell, shell.rects["right_rail:extra"], 1600)
    frame(shell, 1600)
    assert shell.state()["right_stack"]["panels"] == ["extra"]
    assert "right_panel:extra" in shell.rects
    assert drawn[-1] is shell


def test_operations_status_is_sampled_once_per_draw(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    host = Host()
    calls: list[None] = []

    def status() -> tuple[int, int]:
        calls.append(None)
        return 1, 2

    monkeypatch.setattr(host, "operations_status", status)
    shell = Shell(host)
    shell.open("devices")
    for width in (1600, 1280, 800, 400):
        calls.clear()
        frame(shell, width)
        assert len(calls) == 1


@pytest.mark.parametrize("width", [400, 800, 1600])
@pytest.mark.parametrize("keyboard", [True, False])
def test_open_list_as_tab_from_header_menu(
    width: int, keyboard: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    io = imgui.get_io()
    io.config_flags |= imgui.ConfigFlags_.nav_enable_keyboard
    monkeypatch.setattr(web, "_touch", [not keyboard])
    shell = Shell(Host())
    frame(shell, width)
    shell.open("buildings")
    frame(shell, width)
    frame(shell, width)
    assert "open_tree:buildings" not in shell.rects
    if keyboard:
        click(shell, shell.rects["left_stack_menu"], width)
        for _ in range(3):
            frame(shell, width)
        for key in (imgui.Key.tab, imgui.Key.enter):
            io.add_key_event(key, True)
            frame(shell, width)
            io.add_key_event(key, False)
            frame(shell, width)
            frame(shell, width)
    else:
        touch = TouchGestures(ImGuiTouchUi(io))
        tap(shell, touch, shell.rects["left_stack_menu"], width)
        target = shell.rects["open_tree:buildings"]
        assert target[3] - target[1] >= 44
        tap(shell, touch, target, width)
    assert [(tab.key, tab.pinned) for tab in shell.tabs.tabs] == [
        ("tree:buildings", True)
    ]


def test_tapping_the_current_tab_returns_from_the_phone_list(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(web, "_touch", [True])
    shell = Shell(Host())
    frame(shell, 400)
    shell.open("panel:editor:device:1")
    shell.open("buildings")
    frame(shell, 400)
    frame(shell, 400)
    assert "list" in shell.rects
    touch = TouchGestures(ImGuiTouchUi(imgui.get_io()))
    tap(shell, touch, shell.tabs.geometry["panel:editor:device:1"].body, 400)
    assert "list" not in shell.rects
    assert "editor" in shell.rects


def test_list_hints_follow_the_pointer_after_a_click(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    shell = Shell(Host())
    tips: list[str] = []
    monkeypatch.setattr(imgui, "set_tooltip", tips.append)
    frame(shell, 1600)
    click(shell, shell.rects["left_rail:buildings"], 1600)
    assert any(S.SHELL_STACK_HINT in tip for tip in tips)
    tips.clear()
    imgui.get_io().add_mouse_pos_event(*center(shell.rects["editor"]))
    frame(shell, 1600)
    assert not any(S.SHELL_STACK_HINT in tip for tip in tips)


def test_native_mac_command_matches_the_rail_hint_and_layout_shortcut(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("editor_gui.shortcuts.sys.platform", "darwin")
    io = imgui.get_io()
    io.config_mac_osx_behaviors = True
    shell = Shell(Host())
    shell.open("devices")
    frame(shell, 1600)
    assert S.SHELL_STACK_HINT.startswith("Cmd+")
    io.add_key_event(imgui.Key.mod_super, True)
    click(shell, shell.rects["left_rail:buildings"], 1600)
    frame(shell, 1600)
    assert shell.state()["left_stack"]["panels"] == ["devices", "buildings"]
    io.add_key_event(imgui.Key.b, True)
    frame(shell, 1600)
    assert not shell.expanded
    io.add_key_event(imgui.Key.b, False)
    io.add_key_event(imgui.Key.mod_super, False)
    frame(shell, 1600)
    io.add_key_event(imgui.Key.mod_ctrl, True)
    io.add_key_event(imgui.Key.b, True)
    frame(shell, 1600)
    assert not shell.expanded
