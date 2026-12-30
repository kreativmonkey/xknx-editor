"""The shell widgets: editor tabs (state and rendering), splitter, sidebar, top bar."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from itertools import pairwise

import pytest
from editor_gui import web
from editor_gui.web.touch import ImGuiTouchUi, TouchGestures
from editor_shell.widgets import sidebar as sidebar_module
from editor_shell.widgets import splitter as splitter_module
from editor_shell.widgets.editor_tabs import EditorTabs, TabEvents, dragged_tab_key
from editor_shell.widgets.shell_topbar import TopbarEvents, TopbarState, topbar
from editor_shell.widgets.sidebar import (
    SidebarBadge,
    SidebarGroup,
    SidebarItem,
    sidebar,
    sidebar_layout,
)
from editor_shell.widgets.splitter import clamp_width, splitter
from editor_shell.widgets.text import fit_text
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
    web._touch[0] = False  # pyright: ignore[reportPrivateUsage]


def _frame[T](content: Callable[[], T], width: float = 800, height: float = 300) -> T:
    imgui.new_frame()
    imgui.set_next_window_pos(imgui.ImVec2(0, 0))
    imgui.set_next_window_size(imgui.ImVec2(width, height))
    imgui.begin(
        "Host",
        flags=imgui.WindowFlags_.no_decoration | imgui.WindowFlags_.no_saved_settings,
    )
    result = content()
    imgui.end()
    imgui.end_frame()
    return result


def _click(x: float, y: float) -> None:
    io = imgui.get_io()
    io.add_mouse_pos_event(x, y)


def _press(down: bool) -> None:
    imgui.get_io().add_mouse_button_event(0, down)


def _tab_click(tabs: EditorTabs, rect: tuple[float, float, float, float]) -> TabEvents:
    """Move to ``rect``, press and release there; the events of all frames merged."""
    merged = TabEvents()

    def take(events: TabEvents) -> None:
        merged.activated = events.activated or merged.activated
        merged.closed = events.closed or merged.closed
        merged.pinned = events.pinned or merged.pinned

    _click(*_center(rect))
    take(_render(tabs))
    for down in (True, False):
        _press(down)
        take(_render(tabs))
    return merged


def _center(rect: tuple[float, float, float, float]) -> tuple[float, float]:
    return (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2


# --- EditorTabs: state -------------------------------------------------------


def test_open_a_preview_replaces_the_previous_preview() -> None:
    tabs = EditorTabs()
    tabs.open("a", "A", pin=False)
    tabs.open("b", "B", pin=False)
    assert [t.key for t in tabs.tabs] == ["b"]
    assert tabs.active == "b"
    assert not tabs.tabs[0].pinned


def test_a_pinned_tab_is_kept_when_a_preview_opens() -> None:
    tabs = EditorTabs()
    tabs.open("a", "A", pin=True)
    tabs.open("b", "B", pin=False)
    tabs.open("c", "C", pin=False)
    assert [t.key for t in tabs.tabs] == ["a", "c"]


def test_a_preview_takes_the_place_of_the_old_preview() -> None:
    tabs = EditorTabs()
    tabs.open("a", "A", pin=False)
    tabs.open("b", "B", pin=True)
    tabs.open("c", "C", pin=False)
    assert [t.key for t in tabs.tabs] == ["c", "b"]


def test_opening_an_open_object_activates_it_once() -> None:
    tabs = EditorTabs()
    tabs.open("a", "A", pin=True)
    tabs.open("b", "B", pin=True)
    tabs.open("a", "A", pin=False)
    assert [t.key for t in tabs.tabs] == ["a", "b"]
    assert tabs.active == "a"
    assert tabs.tabs[0].pinned


def test_opening_a_preview_again_with_pin_pins_it() -> None:
    tabs = EditorTabs()
    tabs.open("a", "A", pin=False)
    tabs.open("a", "A", pin=True)
    assert tabs.tabs[0].pinned


def test_closing_the_active_tab_activates_its_right_neighbour() -> None:
    tabs = EditorTabs()
    for key in "abc":
        tabs.open(key, key, pin=True)
    tabs.activate("b")
    tabs.close("b")
    assert tabs.active == "c"


def test_closing_the_last_tab_activates_its_left_neighbour() -> None:
    tabs = EditorTabs()
    for key in "abc":
        tabs.open(key, key, pin=True)
    tabs.close("c")
    assert tabs.active == "b"


def test_closing_an_inactive_tab_keeps_the_active_one() -> None:
    tabs = EditorTabs()
    for key in "abc":
        tabs.open(key, key, pin=True)
    tabs.close("a")
    assert tabs.active == "c"


def test_closing_the_only_tab_leaves_none_active() -> None:
    tabs = EditorTabs()
    tabs.open("a", "A", pin=True)
    tabs.close("a")
    assert tabs.active is None
    assert tabs.tabs == []
    tabs.close("missing")


def test_moving_a_tab_preserves_the_active_key_and_preview() -> None:
    tabs = EditorTabs()
    for key in "abc":
        tabs.open(key, key, pin=key != "b")
    tabs.activate("b")
    tabs.move("b", 2)
    tabs.move("c", -100)
    assert [(tab.key, tab.pinned) for tab in tabs.tabs] == [
        ("c", True),
        ("a", True),
        ("b", False),
    ]
    assert tabs.active == "b"
    tabs.open("d", "d", pin=False)
    assert [tab.key for tab in tabs.tabs] == ["c", "a", "d"]


# --- EditorTabs: rendering ---------------------------------------------------


def _render(tabs: EditorTabs, width: float = 800) -> TabEvents:
    return _frame(tabs.render, width)


@pytest.mark.usefixtures("context")
def test_closing_an_earlier_tab_keeps_the_active_tab_visible_at_phone_width() -> None:
    tabs = EditorTabs()
    for key in "abcdefghi":
        tabs.open(key, key, pin=True)
    tabs.activate("e")
    for _ in range(4):
        _render(tabs, 320)
    tabs.close("a")
    for _ in range(4):
        _render(tabs, 320)
    assert tabs.active == "e"
    left, _top, right, _bottom = tabs.geometry["e"].body
    assert tabs.view[0] <= left < right <= tabs.view[1]


@pytest.mark.usefixtures("context")
@pytest.mark.parametrize("touch", [False, True], ids=["mouse", "touch-hold"])
def test_dragging_a_tab_reorders_the_strip(touch: bool) -> None:
    web._touch[0] = touch  # pyright: ignore[reportPrivateUsage]
    tabs = EditorTabs()
    for key in "abc":
        tabs.open(key, key, pin=True)
    _render(tabs)
    _render(tabs)
    start_x, y = _center(tabs.geometry["a"].body)
    target_x = tabs.geometry["c"].body[2] - 5

    if touch:
        gestures = TouchGestures(ImGuiTouchUi(imgui.get_io()))
        gestures.handle({"p": "down", "x": start_x, "y": y}, 0)
        _render(tabs)
        gestures.handle({"p": "hold", "x": start_x, "y": y}, 0.5)
        gestures.handle({"p": "move", "x": start_x + 20, "y": y}, 0.6)
        _render(tabs)
        _render(tabs)
        gestures.handle({"p": "move", "x": target_x, "y": y}, 0.7)
        _render(tabs)
        _render(tabs)
        assert dragged_tab_key() == "a"
        gestures.handle({"p": "up", "x": target_x, "y": y}, 0.8)
    else:
        _click(start_x, y)
        _render(tabs)
        _press(True)
        _render(tabs)
        _click(target_x, y)
        _render(tabs)
        _render(tabs)
        assert dragged_tab_key() == "a"
        _press(False)
    _render(tabs)
    _render(tabs)
    assert [tab.key for tab in tabs.tabs] == ["b", "c", "a"]
    assert tabs.active == "c"


@pytest.mark.usefixtures("context")
@pytest.mark.parametrize(
    "wheel", [(-1.0, 0.0), (0.0, -1.0)], ids=["horizontal", "vertical"]
)
def test_the_wheel_scrolls_an_overflowing_strip(wheel: tuple[float, float]) -> None:
    tabs = EditorTabs()
    for key in "abcdef":
        tabs.open(key, key, pin=True)
    tabs.activate("a")
    for _ in range(3):
        _render(tabs)
    start = tabs.geometry["a"].body[0]
    _click(*_center(tabs.geometry["a"].body))
    _render(tabs)
    imgui.get_io().add_mouse_wheel_event(*wheel)
    _render(tabs)
    _render(tabs)
    assert tabs.geometry["a"].body[0] < start
    window = next(
        w for w in imgui.get_current_context().windows if "##editor_tabs" in w.name
    )
    assert window.scrollbar_x and window.scrollbar_sizes.y == 6


@pytest.mark.usefixtures("context")
def test_the_overflow_list_can_activate_and_close_tabs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tabs = EditorTabs()
    for key in "abcde":
        tabs.open(key, key, pin=key != "d")
    rows: dict[str, tuple[float, float, float, float]] = {}
    close: dict[str, tuple[float, float, float, float]] = {}
    activations: dict[str, bool] = {}
    button, selectable = imgui.button, imgui.selectable
    row = ""

    def rect() -> tuple[float, float, float, float]:
        low, high = imgui.get_item_rect_min(), imgui.get_item_rect_max()
        return low.x, low.y, high.x, high.y

    def record_button(label: str, size: imgui.ImVec2) -> bool:
        pressed = button(label, size)
        if label.endswith("##open_tabs"):
            rows["overflow"] = rect()
        elif label.endswith("##close"):
            close[row] = rect()
        return pressed

    def record_selectable(
        label: str, selected: bool, flags: int, size: imgui.ImVec2
    ) -> tuple[bool, bool]:
        nonlocal row
        result = selectable(label, selected, flags, size)
        row = label.split("##", 1)[0]
        rows[row] = rect()
        activations[row] = selected
        return result

    monkeypatch.setattr(imgui, "button", record_button)
    monkeypatch.setattr(imgui, "selectable", record_selectable)
    _render(tabs)
    _tab_click(tabs, rows["overflow"])
    _render(tabs)
    assert activations == {key: key == "e" for key in "abcde"}
    assert _tab_click(tabs, rows["a"]).activated == "a"
    _tab_click(tabs, rows["overflow"])
    _render(tabs)
    assert _tab_click(tabs, close["d"]).closed == "d"
    assert tabs.active == "a"
    assert [tab.key for tab in tabs.tabs] == list("abce")
    # Keep the chooser open when the browser is resized from desktop to phone width.
    imgui.get_io().display_size = imgui.ImVec2(320, 600)
    close.clear()
    for _ in range(3):
        _render(tabs, 320)
    assert set(close) == set("abce")
    for row_rect in close.values():
        assert 0 <= row_rect[0] < row_rect[2] <= 320


@pytest.mark.usefixtures("context")
def test_the_active_tab_stays_in_view_with_12_tabs() -> None:
    tabs = EditorTabs()
    for index in range(12):
        tabs.open(f"k{index}", f"Tab {index}", pin=True)
        for _ in range(3):
            _render(tabs)
        left, _top, right, _bottom = tabs.geometry[f"k{index}"].body
        view_left, view_right = tabs.view
        assert view_left - 0.5 <= left and right <= view_right + 0.5, index
    tabs.activate("k0")
    for _ in range(3):
        _render(tabs)
    left, _top, right, _bottom = tabs.geometry["k0"].body
    assert left >= tabs.view[0] - 0.5 and right <= tabs.view[1] + 0.5


@pytest.mark.usefixtures("context")
def test_a_click_activates_a_tab() -> None:
    tabs = EditorTabs()
    tabs.open("a", "A", pin=True)
    tabs.open("b", "B", pin=True)
    _render(tabs)
    events = _tab_click(tabs, tabs.geometry["a"].body)
    assert events.activated == "a"
    assert tabs.active == "a"


@pytest.mark.usefixtures("context")
def test_the_close_button_closes_a_tab() -> None:
    tabs = EditorTabs()
    tabs.open("a", "A", pin=True)
    tabs.open("b", "B", pin=True)
    _render(tabs)
    events = _tab_click(tabs, tabs.geometry["b"].close)
    assert events.closed == "b"
    assert [t.key for t in tabs.tabs] == ["a"]
    assert tabs.active == "a"


@pytest.mark.usefixtures("context")
def test_a_preview_tab_has_a_pin_button_and_a_pinned_one_not() -> None:
    tabs = EditorTabs()
    tabs.open("a", "A", pin=True)
    tabs.open("b", "B", pin=False)
    _render(tabs)
    assert tabs.geometry["a"].pin is None
    pin = tabs.geometry["b"].pin
    assert pin is not None
    events = _tab_click(tabs, pin)
    assert events.pinned == "b"
    assert tabs.tabs[1].pinned


@pytest.mark.usefixtures("context")
def test_a_double_click_pins_a_preview_tab() -> None:
    tabs = EditorTabs()
    tabs.open("a", "A", pin=False)
    _render(tabs)
    _click(*_center(tabs.geometry["a"].body))
    _render(tabs)
    events = TabEvents()
    for down in (True, False, True, False):
        _press(down)
        events = _render(tabs)
        if events.pinned:
            break
    assert events.pinned == "a"
    assert tabs.tabs[0].pinned


@pytest.mark.usefixtures("context")
def test_the_close_button_is_44_px_under_touch() -> None:
    web._touch[0] = True  # pyright: ignore[reportPrivateUsage]
    tabs = EditorTabs()
    tabs.open("a", "A", pin=True)
    _render(tabs)
    left, top, right, bottom = tabs.geometry["a"].close
    assert right - left >= 44 and bottom - top >= 44


# --- splitter ----------------------------------------------------------------


def test_clamp_width() -> None:
    assert clamp_width(100, 200, 400) == 200
    assert clamp_width(500, 200, 400) == 400
    assert clamp_width(300, 200, 400) == 300


@pytest.mark.usefixtures("context")
def test_the_splitter_clamps_a_width_outside_its_range() -> None:
    assert _frame(lambda: splitter("s", 900, 200, 400)) == 400
    assert _frame(lambda: splitter("s", 50, 200, 400)) == 200


@pytest.mark.usefixtures("context")
def test_dragging_the_splitter_changes_the_width_within_the_range() -> None:
    width = 300.0

    def draw() -> float:
        return splitter("s", width, 200, 400)

    _frame(draw)
    handle = splitter_module.last_rect()
    x, y = _center(handle)
    _click(x, y)
    _frame(draw)
    _press(True)
    _frame(draw)
    _click(x + 50, y)
    width = _frame(draw)
    assert width == pytest.approx(350, abs=1)
    _click(x + 500, y)
    width = _frame(draw)
    assert width == 400
    _press(False)
    _frame(draw)


@pytest.mark.usefixtures("context")
def test_arrow_keys_move_a_focused_splitter() -> None:
    width = 300.0

    def draw() -> float:
        return splitter("s", width, 200, 400)

    _frame(draw)
    x, y = _center(splitter_module.last_rect())
    _click(x, y)
    _frame(draw)
    _press(True)
    _frame(draw)
    _press(False)
    _frame(draw)
    imgui.get_io().add_key_event(imgui.Key.left_arrow, True)
    width = _frame(draw)
    imgui.get_io().add_key_event(imgui.Key.left_arrow, False)
    _frame(draw)
    assert width < 300
    assert splitter_module.step_width(390, 1, 200, 400, large=True) == 400
    assert splitter_module.step_width(210, -1, 200, 400, large=False) == 200


@pytest.mark.usefixtures("context")
def test_the_splitter_handle_is_wider_under_touch() -> None:
    _frame(lambda: splitter("s", 300, 200, 400))
    mouse = splitter_module.last_rect()
    web._touch[0] = True  # pyright: ignore[reportPrivateUsage]
    _frame(lambda: splitter("s", 300, 200, 400))
    touch = splitter_module.last_rect()
    assert touch[2] - touch[0] > mouse[2] - mouse[0]
    assert touch[2] - touch[0] >= 14


# --- sidebar -----------------------------------------------------------------

_GROUPS = [
    SidebarGroup(
        "Project",
        [
            SidebarItem("devices", "Devices", "", (SidebarBadge("12"),)),
            SidebarItem("ga", "Group Addresses", ""),
        ],
    ),
    SidebarGroup(
        "Check", [SidebarItem("health", "Health", "", (SidebarBadge("2", "warning"),))]
    ),
]


def test_sidebar_layout_collapsed_expanded_and_drawer() -> None:
    expanded = sidebar_layout(expanded=True, drawer=False)
    collapsed = sidebar_layout(expanded=False, drawer=False)
    drawer = sidebar_layout(expanded=False, drawer=True)
    assert (expanded.width, expanded.labels, expanded.collapse_button) == (
        200,
        True,
        True,
    )
    assert (collapsed.width, collapsed.labels, collapsed.collapse_button) == (
        52,
        False,
        True,
    )
    # A drawer always shows the labels and has no collapse button: closing it is the caller's.
    assert (drawer.width, drawer.labels, drawer.collapse_button) == (240, True, False)


@pytest.mark.usefixtures("context")
def test_clicking_a_sidebar_row_selects_it() -> None:
    def draw() -> sidebar_module.SidebarEvents:
        return _frame(lambda: sidebar(_GROUPS, "devices", True, drawer=False))

    draw()
    _click(*_center(sidebar_module.item_rects()["ga"]))
    draw()
    _press(True)
    draw()
    _press(False)
    events = draw()
    assert events.selected == "ga"
    assert not events.toggled


@pytest.mark.usefixtures("context")
def test_the_collapse_button_toggles_the_sidebar() -> None:
    def draw() -> sidebar_module.SidebarEvents:
        return _frame(lambda: sidebar(_GROUPS, "devices", True, drawer=False))

    draw()
    _click(*_center(sidebar_module.item_rects()["#toggle"]))
    draw()
    _press(True)
    draw()
    _press(False)
    assert draw().toggled


@pytest.mark.usefixtures("context")
def test_a_drawer_has_no_collapse_button() -> None:
    _frame(lambda: sidebar(_GROUPS, "devices", False, drawer=True))
    assert "#toggle" not in sidebar_module.item_rects()


@pytest.mark.usefixtures("context")
def test_sidebar_rows_are_44_px_under_touch() -> None:
    web._touch[0] = True  # pyright: ignore[reportPrivateUsage]
    _frame(lambda: sidebar(_GROUPS, "devices", True, drawer=False))
    _left, top, _right, bottom = sidebar_module.item_rects()["devices"]
    assert bottom - top >= 44


# --- top bar -----------------------------------------------------------------


def _state(**changes: object) -> TopbarState:
    base = TopbarState(
        project="Musterhaus",
        workspaces=["Planning", "Commissioning"],
        workspace="Planning",
        status_word="Connected",
        status_role="success",
    )
    for name, value in changes.items():
        setattr(base, name, value)
    return base


@pytest.mark.usefixtures("context")
def test_the_topbar_reports_nothing_without_input() -> None:
    assert _frame(lambda: topbar(_state())) == TopbarEvents()


@pytest.mark.parametrize(
    ("target", "narrow", "event"),
    [
        ("search", False, "palette"),
        ("settings", False, "settings"),
        ("menu", False, "menu"),
        ("nav", True, "nav_toggle"),
    ],
)
@pytest.mark.usefixtures("context")
def test_topbar_buttons_report_their_event(
    target: str, narrow: bool, event: str
) -> None:
    from editor_shell.widgets import shell_topbar

    def draw() -> TopbarEvents:
        return _frame(lambda: topbar(_state(narrow=narrow)))

    draw()
    _click(*_center(shell_topbar.rects()[target]))
    draw()
    _press(True)
    draw()
    _press(False)
    events = draw()
    assert getattr(events, event) is True


@pytest.mark.usefixtures("context")
def test_choosing_a_workspace_from_the_switcher() -> None:
    from editor_shell.widgets import shell_topbar

    def draw() -> TopbarEvents:
        return _frame(lambda: topbar(_state()))

    def click() -> TopbarEvents:
        draw()
        _press(True)
        draw()
        _press(False)
        return draw()

    draw()
    _click(*_center(shell_topbar.rects()["workspace"]))
    click()
    draw()
    rect = shell_topbar.rects()["workspace:Commissioning"]
    _click(*_center(rect))
    events = click()
    assert events.workspace == "Commissioning"


@pytest.mark.usefixtures("context")
def test_the_narrow_topbar_hides_the_project_name_and_keeps_the_nav_button() -> None:
    from editor_shell.widgets import shell_topbar

    _frame(lambda: topbar(_state(narrow=False)))
    assert "project" in shell_topbar.rects()
    assert "nav" not in shell_topbar.rects()
    _frame(lambda: topbar(_state(narrow=True)))
    assert "project" not in shell_topbar.rects()
    assert "nav" in shell_topbar.rects()
    assert "pill" in shell_topbar.rects()


# --- fix round 1 -------------------------------------------------------------


@pytest.mark.usefixtures("context")
def test_a_collapsed_row_with_a_status_badge_shows_a_dot_and_the_badge_in_its_label() -> (
    None
):
    def draw() -> None:
        _frame(lambda: sidebar(_GROUPS, "ga", False, drawer=False))

    draw()
    assert sidebar_module.status_dots() == {"health": "warning"}
    _click(*_center(sidebar_module.item_rects()["health"]))
    for _ in range(3):
        draw()
    assert sidebar_module.last_tooltip() == "Health · 2"


@pytest.mark.usefixtures("context")
def test_a_collapsed_row_with_a_neutral_count_has_no_dot_but_the_count_in_its_label() -> (
    None
):
    def draw() -> None:
        _frame(lambda: sidebar(_GROUPS, "ga", False, drawer=False))

    draw()
    assert "devices" not in sidebar_module.status_dots()
    _click(*_center(sidebar_module.item_rects()["devices"]))
    for _ in range(3):
        draw()
    assert sidebar_module.last_tooltip() == "Devices · 12"


@pytest.mark.usefixtures("context")
def test_text_never_overdraws_when_there_is_no_room_for_an_ellipsis() -> None:
    def draw() -> None:
        ellipsis = imgui.calc_text_size("…").x
        assert all(
            fit_text("Operations", width) == "" for width in (-4, 0, ellipsis / 2)
        )
        assert fit_text("Operations", ellipsis) == "…"

    _frame(draw)


@pytest.mark.usefixtures("context")
def test_an_expanded_sidebar_draws_no_dots() -> None:
    _frame(lambda: sidebar(_GROUPS, "ga", True, drawer=False))
    assert sidebar_module.status_dots() == {}


@pytest.mark.usefixtures("context")
def test_the_pin_button_is_at_least_44_px_wide_under_touch() -> None:
    web._touch[0] = True  # pyright: ignore[reportPrivateUsage]
    tabs = EditorTabs()
    tabs.open("a", "A long title that has to be shortened to fit", pin=False)
    _render(tabs)
    pin = tabs.geometry["a"].pin
    assert pin is not None
    assert pin[2] - pin[0] >= 44 and pin[3] - pin[1] >= 44
    body = tabs.geometry["a"].body
    assert body[2] - body[0] > 80  # the title keeps room: the controls do not shrink


@pytest.mark.usefixtures("context")
def test_the_splitter_hit_area_is_44_px_under_touch_and_centred_on_the_thin_line() -> (
    None
):
    web._touch[0] = True  # pyright: ignore[reportPrivateUsage]
    advance: list[float] = []

    def draw() -> float:
        before = imgui.get_cursor_screen_pos().x
        width = splitter("s", 300, 200, 400)
        advance.append(imgui.get_cursor_screen_pos().x - before)
        return width

    _frame(draw)
    left, _top, right, _bottom = splitter_module.last_rect()
    assert right - left >= 44
    assert advance[-1] <= 8  # layout still advances by the thin line, not the hit area
    _click((left + right) / 2 + 20, 100)
    _frame(draw)
    _press(True)
    _frame(draw)
    _click((left + right) / 2 + 60, 100)
    assert _frame(draw) == pytest.approx(340, abs=1)
    _press(False)
    _frame(draw)


# --- fix round 2 -------------------------------------------------------------


def _record_tooltips(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    shown: list[str] = []
    monkeypatch.setattr(imgui, "set_tooltip", shown.append)
    return shown


def _right(down: bool) -> None:
    imgui.get_io().add_mouse_button_event(1, down)


_LONG = "A truncated title that is far too long for a tab of 200 pixels"


@pytest.mark.usefixtures("context")
def test_a_truncated_tab_title_shows_in_full_on_hover(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    shown = _record_tooltips(monkeypatch)
    tabs = EditorTabs()
    tabs.open("a", _LONG, pin=True)
    _render(tabs)
    assert shown == []
    _click(*_center(tabs.geometry["a"].body))
    for _ in range(3):
        _render(tabs)
    assert shown and set(shown) == {_LONG}


@pytest.mark.usefixtures("context")
def test_a_short_tab_title_has_no_tooltip(monkeypatch: pytest.MonkeyPatch) -> None:
    shown = _record_tooltips(monkeypatch)
    tabs = EditorTabs()
    tabs.open("a", "Kitchen", pin=True)
    _render(tabs)
    _click(*_center(tabs.geometry["a"].body))
    for _ in range(3):
        _render(tabs)
    assert shown == []


@pytest.mark.usefixtures("context")
def test_a_long_press_keeps_the_full_tab_title_after_the_finger_moves_on(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    shown = _record_tooltips(monkeypatch)
    tabs = EditorTabs()
    tabs.open("a", _LONG, pin=True)
    _render(tabs)
    _click(*_center(tabs.geometry["a"].body))
    _render(tabs)
    _right(True)
    _render(tabs)
    _right(False)
    _render(tabs)
    shown.clear()
    _click(700, 250)  # the finger leaves the tab
    _render(tabs)
    _render(tabs)
    assert shown and set(shown) == {_LONG}


@pytest.mark.usefixtures("context")
def test_connection_pill_hover_shows_the_status_and_action(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from editor_shell.strings import S
    from editor_shell.widgets import shell_topbar

    shown = _record_tooltips(monkeypatch)
    state = _state(status_word="Connection failed", status_role="error")
    _frame(lambda: topbar(state))
    imgui.get_io().add_mouse_pos_event(*_center(shell_topbar.rects()["pill"]))
    _frame(lambda: topbar(state))
    assert shown[-1] == f"{state.status_word}\n{S.SETTINGS_PAGE_CONNECTION}…"
    assert imgui.get_mouse_cursor() == imgui.MouseCursor_.hand


@pytest.mark.usefixtures("context")
def test_an_icon_only_topbar_button_shows_its_label_on_hover(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from editor_shell.strings import S
    from editor_shell.widgets import shell_topbar

    shown = _record_tooltips(monkeypatch)
    _frame(lambda: topbar(_state()))
    assert shown == []
    _click(*_center(shell_topbar.rects()["settings"]))
    for _ in range(3):
        _frame(lambda: topbar(_state()))
    assert shown and set(shown) == {S.SHELL_SETTINGS}


@pytest.mark.usefixtures("context")
@pytest.mark.parametrize(("locale", "label"), [("en", "Menu"), ("de", "Menü")])
def test_app_menu_displays_its_translated_label_and_hamburger(
    monkeypatch: pytest.MonkeyPatch, locale: str, label: str
) -> None:
    from collections.abc import Sequence

    from editor_gui.strings import get_locale, set_locale
    from editor_shell.widgets import shell_topbar

    parts: dict[str, list[str]] = {}
    button = shell_topbar._button  # pyright: ignore[reportPrivateUsage]

    def record(
        name: str,
        text: Sequence[tuple[str, str]],
        height: float,
        *,
        bordered: bool,
        min_width: float = 0.0,
        navigable: bool = False,
    ) -> bool:
        parts[name] = [word for word, _role in text]
        return button(
            name,
            text,
            height,
            bordered=bordered,
            min_width=min_width,
            navigable=navigable,
        )

    previous = get_locale()
    try:
        set_locale(locale)
        monkeypatch.setattr(shell_topbar, "_button", record)
        _frame(lambda: topbar(_state()))
        assert parts["menu"][:2] == ["", label]
        _frame(lambda: topbar(_state(narrow=True)))
        assert parts["menu"] == [""]
        assert parts["nav"] != parts["menu"]
    finally:
        set_locale(previous)


@pytest.mark.usefixtures("context")
@pytest.mark.parametrize("button", ["settings", "menu"])
def test_a_long_press_shows_the_label_of_an_icon_only_topbar_button(
    monkeypatch: pytest.MonkeyPatch, button: str
) -> None:
    from editor_shell.strings import S
    from editor_shell.strings import S as APP
    from editor_shell.widgets import shell_topbar

    state = _state(narrow=button == "menu")
    shown = _record_tooltips(monkeypatch)
    _frame(lambda: topbar(state))
    _click(*_center(shell_topbar.rects()[button]))
    _frame(lambda: topbar(state))
    _right(True)
    _frame(lambda: topbar(state))
    _right(False)
    _frame(lambda: topbar(state))
    shown.clear()
    _click(400, 250)  # away from the bar: only the long press keeps the label
    _frame(lambda: topbar(state))
    _frame(lambda: topbar(state))
    assert shown and set(shown) == {
        APP.SHELL_APP_MENU if button == "menu" else S.SHELL_SETTINGS
    }


@pytest.mark.usefixtures("context")
def test_a_press_on_the_half_of_the_splitter_over_a_child_window_starts_a_drag() -> (
    None
):
    web._touch[0] = True  # pyright: ignore[reportPrivateUsage]
    width = 300.0

    def draw() -> float:
        # The list column: a child window to the left, drawn before the splitter.
        imgui.begin_child("list", imgui.ImVec2(width, 200))
        imgui.button("Row")
        imgui.end_child()
        imgui.same_line(0, 0)
        return splitter("s", width, 200, 400)

    _frame(draw)
    left, _top, right, _bottom = splitter_module.last_rect()
    centre = (left + right) / 2
    assert left < centre - 20  # the hit area reaches into the child window
    _click(centre - 20, 150)
    _frame(draw)
    _press(True)
    _frame(draw)
    _click(centre - 20 + 30, 150)
    width = _frame(draw)
    assert width == pytest.approx(330, abs=1)
    _press(False)
    _frame(draw)


@pytest.mark.usefixtures("context")
def test_the_collapsed_label_with_a_badge_comes_from_a_translatable_text() -> None:
    from editor_shell.strings import S

    assert S.SHELL_LABEL_WITH_BADGE("Health", "2") == "Health · 2"


# --- fix round 3 -------------------------------------------------------------


@pytest.mark.usefixtures("context")
def test_arrow_keys_for_another_widget_do_not_resize_the_splitter() -> None:
    width = 300.0
    typed = ["x"]

    def draw() -> float:
        result = splitter("s", width, 200, 400)
        imgui.same_line()
        imgui.set_next_item_width(120)
        _changed, typed[0] = imgui.input_text("##field", typed[0])
        return result

    _frame(draw)
    x, y = _center(splitter_module.last_rect())
    _click(x, y)
    _frame(draw)
    _press(True)
    _frame(draw)
    _press(False)
    _frame(draw)
    _frame(draw)
    # The splitter has the focus now: an arrow key resizes it ...
    imgui.get_io().add_key_event(imgui.Key.left_arrow, True)
    assert _frame(draw) < 300
    imgui.get_io().add_key_event(imgui.Key.left_arrow, False)
    _frame(draw)
    # ... but after the focus moves to the text field it does not.
    imgui.get_io().add_key_event(imgui.Key.tab, True)
    _frame(draw)
    imgui.get_io().add_key_event(imgui.Key.tab, False)
    _frame(draw)
    imgui.get_io().add_key_event(imgui.Key.left_arrow, True)
    assert _frame(draw) == 300
    imgui.get_io().add_key_event(imgui.Key.left_arrow, False)
    _frame(draw)


@pytest.mark.usefixtures("context")
def test_a_press_under_an_open_popup_does_not_start_a_drag() -> None:
    state = {"popup": False}

    def draw() -> float:
        result = splitter("s", 300, 200, 400)
        if state["popup"]:
            imgui.open_popup("menu")
            state["popup"] = False
        imgui.set_next_window_pos(imgui.ImVec2(0, 0))
        imgui.set_next_window_size(imgui.ImVec2(700, 280))
        if imgui.begin_popup("menu"):
            imgui.text("A menu over the splitter")
            imgui.end_popup()
        return result

    _frame(draw)
    x, y = _center(splitter_module.last_rect())
    state["popup"] = True
    _frame(draw)
    _frame(draw)
    _click(x, y)
    _frame(draw)
    _press(True)
    _frame(draw)
    _click(x + 40, y)
    assert _frame(draw) == 300
    _press(False)
    _frame(draw)


@pytest.mark.usefixtures("context")
@pytest.mark.parametrize("width", [320, 400, 800, 1280])
def test_the_search_field_stays_between_the_menu_button_and_the_pill(
    width: int,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from editor_shell.widgets import shell_topbar

    status = "Connection failed"
    fitted: list[tuple[str, float]] = []
    fit_text = shell_topbar.fit_text

    def record(text: str, room: float) -> str:
        result = fit_text(text, room)
        if text == status:
            fitted.append((result, imgui.calc_text_size(result).x - room))
        return result

    monkeypatch.setattr(shell_topbar, "fit_text", record)
    web._touch[0] = True  # pyright: ignore[reportPrivateUsage]
    _frame(
        lambda: topbar(
            _state(narrow=width < 600, status_word=status, status_role="error")
        ),
        width=width,
    )
    rects = shell_topbar.rects()
    controls = ["workspace", "menu", "search", "pill", "settings"]
    if width < 600:
        controls.insert(0, "nav")
    for first, second in pairwise(controls):
        assert rects[first][2] <= rects[second][0]
    left, top, right, bottom = rects["search"]
    assert right - left >= 44 and bottom - top >= 44
    left, top, right, bottom = rects["pill"]
    assert right - left >= 44 and bottom - top >= 44
    assert rects["settings"][2] <= width
    word, overflow = fitted[-1]
    assert overflow <= 0
    if width == 320:
        assert word.endswith("…")


@pytest.mark.usefixtures("context")
def test_locked_connection_pill_explains_the_lock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from editor_gui.plugins.connection.strings import S as Connection
    from editor_shell.widgets import shell_topbar

    tips = _record_tooltips(monkeypatch)
    monkeypatch.setattr(imgui, "text_wrapped", tips.append)
    state = _state(writes_blocked=True)
    _frame(lambda: topbar(state))
    imgui.get_io().add_mouse_pos_event(*_center(shell_topbar.rects()["pill"]))
    _frame(lambda: topbar(state))
    assert any(Connection.STATUS_WRITES_BLOCKED_HINT in tip for tip in tips)
