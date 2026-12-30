"""The top bar of the shell: navigation button (narrow), product, project name, workspace
switcher, app menu button, a search field that opens the command palette, the connection
status pill, the operations indicator and the settings gear.

Narrow: the project name hides, the workspace switcher and the Menu button shrink to icons and
the navigation button (opens the sidebar drawer) appears.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal

from editor_gui.plugins.connection.strings import S as Connection
from editor_gui.shortcuts import shortcut
from editor_gui.widgets.dpi import px
from imgui_bundle import imgui

from editor_shell.strings import S
from editor_shell.strings import S as APP
from editor_shell.widgets.text import fit_text
from editor_shell.widgets.tokens import (
    TypeStyle,
    color,
    color_u32,
    push_type,
    space,
    touch_height,
)

Rect = tuple[float, float, float, float]

_PRODUCT = "XKNX"  # the product name, not translated
_NAV = ""
_MENU = ""
_SEARCH = ""
_GEAR = ""
_LOCK = ""
_WORKSPACE = ""
_CARET = ""
_BACK = ""
_FORWARD = ""
_FOCUS = ""
_EXIT_FOCUS = ""
_STATUS_ROLES = ("success", "warning", "error", "info")


@dataclass
class TopbarState:
    project: str
    workspaces: Sequence[str] = field(default_factory=lambda: [])
    workspace: str = ""
    status_word: str = ""
    status_role: str = (
        "neutral"  # a status role name (success, warning, error, info) or neutral
    )
    writes_blocked: bool = False
    narrow: bool = False
    navigation: tuple[bool, bool] | None = None
    operations: Sequence[tuple[str, str]] = ()
    operations_detail: str = ""
    operations_pulse: bool = False
    focus: bool = False


@dataclass
class TopbarEvents:
    workspace: str | None = None
    palette: bool = False
    menu: bool = False
    settings: bool = False
    connection: bool = False
    operations: bool = False
    focus: bool = False
    nav_toggle: bool = False
    navigate: Literal["back", "forward"] | None = None


_rects: dict[str, Rect] = {}


def rects() -> dict[str, Rect]:
    """Screen rectangles of what the last frame drew, by name: nav, project, workspace,
    ``workspace:<name>`` (while the menu is open), menu, search, pill, operations, settings."""
    return dict(_rects)


_tip_until: list[tuple[str, float]] = [("", 0.0)]


def _tip(text: str) -> None:
    """``text`` as the tooltip of the last item: on hover and for a moment after a long press
    (a right click), so touch reaches it too."""
    key = str(imgui.get_item_id())
    now = imgui.get_time()
    hovered = imgui.is_item_hovered(imgui.HoveredFlags_.allow_when_disabled)
    if hovered and imgui.is_mouse_clicked(imgui.MouseButton_.right):
        _tip_until[0] = (key, now + 1.5)
    if hovered or (_tip_until[0][0] == key and now < _tip_until[0][1]):
        room = imgui.get_io().display_size.x - 2 * space(3)
        if imgui.calc_text_size(text).x <= room:
            imgui.set_tooltip(text)
        elif imgui.begin_tooltip():
            imgui.push_text_wrap_pos(imgui.get_cursor_pos_x() + room)
            imgui.text_wrapped(text)
            imgui.pop_text_wrap_pos()
            imgui.end_tooltip()


def _remember(name: str) -> None:
    low, high = imgui.get_item_rect_min(), imgui.get_item_rect_max()
    _rects[name] = (low.x, low.y, high.x, high.y)


def _button(
    name: str,
    parts: Sequence[tuple[str, str]],
    height: float,
    *,
    bordered: bool,
    min_width: float = 0.0,
    navigable: bool = False,
) -> bool:
    """A button of text ``parts`` ((text, role) side by side); whether it was pressed."""
    gap = space(1)
    widths = [imgui.calc_text_size(text).x for text, _role in parts]
    width = max(min_width, sum(widths) + gap * (len(parts) - 1) + 2 * space(2))
    flags = imgui.ButtonFlags_.enable_nav if navigable else 0
    pressed = imgui.invisible_button(
        f"##top_{name}", imgui.ImVec2(width, height), flags
    )
    _remember(name)
    low, high = imgui.get_item_rect_min(), imgui.get_item_rect_max()
    draw = imgui.get_window_draw_list()
    if imgui.is_item_hovered():
        draw.add_rect_filled(low, high, color_u32("bg.hover"), px(6.0))
    if bordered:
        draw.add_rect(low, high, color_u32("border.control"), px(6.0))
    if imgui.is_item_focused():
        draw.add_rect(low, high, color_u32("accent.marker"), px(6.0), px(2.0))
    x = low.x + (width - sum(widths) - gap * (len(parts) - 1)) / 2
    y = low.y + (height - imgui.get_text_line_height()) / 2
    for (text, role), part in zip(parts, widths, strict=True):
        draw.add_text(imgui.ImVec2(x, y), color_u32(role), text)
        x += part + gap
    return pressed or (
        navigable
        and imgui.is_item_focused()
        and (
            imgui.shortcut(imgui.Key.enter)
            or imgui.shortcut(imgui.Key.keypad_enter)
            or imgui.shortcut(imgui.Key.space)
        )
    )


def _button_width(parts: Sequence[tuple[str, str]], height: float) -> float:
    return max(
        height,
        sum(imgui.calc_text_size(text).x for text, _role in parts)
        + space(1) * (len(parts) - 1)
        + 2 * space(2),
    )


def focus_bar() -> bool:
    """The single exit control and status visible in focus mode."""
    _rects.clear()
    imgui.push_style_var(
        imgui.StyleVar_.window_padding, imgui.ImVec2(space(3), space(1))
    )
    height = touch_height(28)
    clicked = False
    if imgui.begin_child(
        "##focus_bar",
        imgui.ImVec2(0, height + 2 * space(1)),
        imgui.ChildFlags_.always_use_window_padding,
        imgui.WindowFlags_.no_scrollbar,
    ):
        clicked = _button(
            "focus",
            [(_EXIT_FOCUS, "text.secondary"), (APP.SHELL_FOCUS_EXIT, "text.primary")],
            height,
            bordered=True,
            navigable=True,
        )
    imgui.end_child()
    imgui.pop_style_var()
    return clicked


def budget_hint(text: str, origin: imgui.ImVec2) -> None:
    """Overlay a short status below the top bar without shifting the frame."""
    with push_type(TypeStyle.caption):
        size = imgui.calc_text_size(text)
        width = size.x + 2 * space(3)
        start = origin + imgui.ImVec2((imgui.get_window_width() - width) / 2, space(2))
        draw = imgui.get_foreground_draw_list()
        draw.add_rect_filled(
            start,
            start + imgui.ImVec2(width, size.y + 2 * space(2)),
            color_u32("bg.raised"),
            px(6),
        )
        draw.add_text(
            start + imgui.ImVec2(space(3), space(2)), color_u32("text.primary"), text
        )


def _focus_parts() -> list[tuple[str, str]]:
    return [(_FOCUS, "text.secondary"), (APP.SHELL_FOCUS, "text.primary")]


@dataclass(frozen=True)
class _BarControls:
    nav: Sequence[tuple[str, str]]
    workspace: Sequence[tuple[str, str]]
    menu: Sequence[tuple[str, str]]
    gear: Sequence[tuple[str, str]]
    pill: float


def _controls(
    state: TopbarState, height: float, pill_inset: float, width: float
) -> _BarControls:
    primary, secondary = "text.primary", "text.secondary"
    menu = [(_MENU, secondary)]
    workspace = [(_WORKSPACE, secondary)]
    if not state.narrow:
        menu.extend(
            [(fit_text(APP.SHELL_APP_MENU, px(80.0)), primary), (_CARET, secondary)]
        )
        workspace.extend(
            [(fit_text(state.workspace, px(150.0)), primary), (_CARET, secondary)]
        )
    marker = imgui.calc_text_size(_LOCK).x if state.writes_blocked else px(8)
    pill = max(
        height,
        2 * pill_inset
        + marker
        + space(1)
        + imgui.calc_text_size(_status_text(state)).x,
    )
    gear = [(_GEAR, primary)]
    if not state.narrow and width >= px(1000):
        gear.append((S.SHELL_SETTINGS, primary))
    return _BarControls([(_NAV, primary)], workspace, menu, gear, pill)


def _gear_width(controls: _BarControls, height: float) -> float:
    with push_type(TypeStyle.body):
        return _button_width(controls.gear, height)


def _status_text(state: TopbarState) -> str:
    return (
        Connection.STATUS_WRITES_BLOCKED if state.writes_blocked else state.status_word
    )


def topbar(state: TopbarState) -> TopbarEvents:
    """Draw the bar across the window at the cursor; return what the user did."""
    events = TopbarEvents()
    _rects.clear()
    bar_h = touch_height(40.0) + (px(8.0) if touch_height(40.0) > px(40.0) else 0.0)
    ctl_h = touch_height(24.0)
    imgui.push_style_color(imgui.Col_.child_bg, color("bg.canvas"))
    inset = space(2 if state.narrow else 3)
    gap = space(1 if state.narrow else 3)
    width = imgui.get_content_region_avail().x
    with push_type(TypeStyle.caption):
        controls = _controls(state, ctl_h, inset, width)
        required = (
            2 * inset
            + 4 * gap
            + ctl_h
            + _gear_width(controls, ctl_h)
            + sum(
                _button_width(parts, ctl_h)
                for parts in (controls.workspace, controls.menu)
            )
        )
        if state.narrow:
            required += _button_width(controls.nav, ctl_h) + gap
        if state.focus:
            required += _button_width(_focus_parts(), ctl_h) + gap
        operations_w = _button_width(state.operations, ctl_h) if state.operations else 0
    history_w = 2 * ctl_h + gap if state.navigation is not None else 0
    navigation_below = (
        bool(history_w) and width < required + controls.pill + history_w + gap
    )
    first_row = (
        required
        + controls.pill
        + (history_w + gap if history_w and not navigation_below else 0)
    )
    operations_below = bool(operations_w) and width < first_row + operations_w + gap
    operations_third = (
        navigation_below
        and operations_below
        and width < 2 * inset + history_w + gap + operations_w
    )
    rows_below = int(navigation_below or operations_below) + int(operations_third)
    height = bar_h + rows_below * (ctl_h + gap)
    imgui.push_style_var(imgui.StyleVar_.window_padding, imgui.ImVec2(inset, 0))
    imgui.push_style_var(imgui.StyleVar_.item_spacing, imgui.ImVec2(gap, 0))
    if imgui.begin_child(
        "##topbar",
        imgui.ImVec2(0, height),
        imgui.ChildFlags_.always_use_window_padding,
        imgui.WindowFlags_.no_scrollbar,
    ):
        with push_type(TypeStyle.caption):
            _bar(
                state,
                events,
                controls,
                bar_h,
                ctl_h,
                show_navigation=not navigation_below,
                operations_w=0 if operations_below else operations_w,
            )
            if navigation_below and state.navigation is not None:
                imgui.set_cursor_pos(imgui.ImVec2(inset, bar_h))
                _history_buttons(state.navigation, events, ctl_h)
            if operations_below:
                room = imgui.get_window_width() - 2 * inset
                x = inset + max(0.0, room - operations_w)
                y = bar_h + (ctl_h + gap if operations_third else 0)
                imgui.set_cursor_pos(imgui.ImVec2(x, y))
                _operations(state, events, ctl_h, room)
        if not state.focus:
            window = imgui.get_window_pos()
            imgui.get_window_draw_list().add_line(
                imgui.ImVec2(window.x, window.y + height - 1),
                imgui.ImVec2(
                    window.x + imgui.get_window_width(), window.y + height - 1
                ),
                color_u32("border.subtle"),
            )
    imgui.end_child()
    imgui.pop_style_var(2)
    imgui.pop_style_color()
    return events


def _history_buttons(
    state: tuple[bool, bool], events: TopbarEvents, height: float
) -> None:
    buttons: tuple[tuple[Literal["back", "forward"], str, str], ...] = (
        ("back", _BACK, APP.SHELL_BACK),
        ("forward", _FORWARD, APP.SHELL_FORWARD),
    )
    for (name, icon, label), enabled in zip(buttons, state, strict=True):
        if name == "forward":
            imgui.same_line()
        role = "text.primary" if enabled else "text.disabled"
        imgui.begin_disabled(not enabled)
        if _button(name, [(icon, role)], height, bordered=False, min_width=height):
            events.navigate = name
        _tip(label)
        imgui.end_disabled()


def _bar(
    state: TopbarState,
    events: TopbarEvents,
    controls: _BarControls,
    bar_h: float,
    ctl_h: float,
    *,
    show_navigation: bool,
    operations_w: float,
) -> None:
    top = (bar_h - ctl_h) / 2
    primary = "text.primary"
    secondary = "text.secondary"
    style = imgui.get_style()
    inset, gap = style.window_padding.x, style.item_spacing.x
    right_edge = imgui.get_window_width() - inset
    gear_x = right_edge - _gear_width(controls, ctl_h)
    focus_x = (
        gear_x - gap - _button_width(_focus_parts(), ctl_h) if state.focus else gear_x
    )
    operations_x = focus_x - gap - operations_w
    pill_edge = operations_x if operations_w else focus_x
    pill_w = controls.pill

    # Keep a direct search target and room for the status before laying out the optional names.
    name_room = (
        pill_edge
        - inset
        - _button_width(controls.workspace, ctl_h)
        - _button_width(controls.menu, ctl_h)
        - ctl_h
        - 4 * gap
        - pill_w
    )
    if state.narrow:
        name_room -= _button_width(controls.nav, ctl_h) + gap
    if show_navigation and state.navigation is not None:
        name_room -= 2 * (ctl_h + gap)

    # Left cluster.
    imgui.set_cursor_pos(imgui.ImVec2(inset, top))
    if state.narrow:
        if _button("nav", controls.nav, ctl_h, bordered=False, min_width=ctl_h):
            events.nav_toggle = True
        _tip(S.SHELL_NAVIGATION)
        imgui.same_line()
    if show_navigation and state.navigation is not None:
        _history_buttons(state.navigation, events, ctl_h)
        imgui.same_line()
    with push_type(TypeStyle.body_strong):
        product_width = imgui.calc_text_size(_PRODUCT).x + gap
        if name_room >= product_width:
            imgui.set_cursor_pos_y(top + (ctl_h - imgui.get_text_line_height()) / 2)
            imgui.text_colored(color(primary), _PRODUCT)
            imgui.same_line()
            name_room -= product_width
    if not state.narrow and name_room > px(40.0):
        imgui.set_cursor_pos_y(top + (ctl_h - imgui.get_text_line_height()) / 2)
        project = fit_text(state.project, min(px(200.0), name_room - gap))
        imgui.text_colored(color(secondary), project)
        _remember("project")
        imgui.same_line()
    imgui.set_cursor_pos_y(top)
    _workspace_switcher(state, events, ctl_h, controls.workspace)
    imgui.same_line()
    imgui.set_cursor_pos_y(top)
    if _button("menu", controls.menu, ctl_h, bordered=False, min_width=ctl_h):
        events.menu = True
    _tip(APP.SHELL_APP_MENU)

    # Search field between the clusters, after the Menu button.
    imgui.same_line()
    search_x = imgui.get_cursor_pos_x()
    pill_w = max(ctl_h, min(pill_w, pill_edge - 2 * gap - search_x - ctl_h))
    pill_x = pill_edge - gap - pill_w
    search_end = pill_x - gap
    search_w = max(ctl_h, min(px(300.0), search_end - search_x))
    imgui.set_cursor_pos(imgui.ImVec2(max(search_x, search_end - search_w), top))
    if _search(search_w, ctl_h):
        events.palette = True

    imgui.set_cursor_pos(imgui.ImVec2(pill_x, top))
    events.connection = _pill(state, pill_w, ctl_h, inset)
    if operations_w:
        imgui.set_cursor_pos(imgui.ImVec2(operations_x, top))
        _operations(state, events, ctl_h, operations_w)
    if state.focus:
        imgui.set_cursor_pos(imgui.ImVec2(focus_x, top))
        events.focus = _button(
            "focus", _focus_parts(), ctl_h, bordered=False, navigable=True
        )
    imgui.set_cursor_pos(imgui.ImVec2(gear_x, top))
    with push_type(TypeStyle.body):
        events.settings = _button(
            "settings",
            controls.gear,
            ctl_h,
            bordered=True,
            min_width=ctl_h,
            navigable=True,
        )
    _tip(S.SHELL_SETTINGS)


def _operations(
    state: TopbarState, events: TopbarEvents, height: float, room: float
) -> None:
    parts = state.operations
    if _button_width(parts, height) > room:
        text_room = max(0.0, room - 2 * space(2) - (len(parts) - 1) * space(1))
        parts = [(fit_text(text, text_room / len(parts)), role) for text, role in parts]
    events.operations = _button(
        "operations",
        parts,
        height,
        bordered=True,
        min_width=height,
        navigable=True,
    )
    if state.operations_pulse:
        low, high = imgui.get_item_rect_min(), imgui.get_item_rect_max()
        imgui.get_window_draw_list().add_rect(
            low, high, color_u32("accent.marker"), px(6), px(2)
        )
    label = " ".join(text for text, _role in state.operations)
    _tip(f"{label} · {state.operations_detail}" if state.operations_detail else label)


def _workspace_switcher(
    state: TopbarState,
    events: TopbarEvents,
    ctl_h: float,
    parts: Sequence[tuple[str, str]],
) -> None:
    popup = "##workspace_menu"
    if _button("workspace", parts, ctl_h, bordered=True, min_width=ctl_h):
        imgui.open_popup(popup)
    _tip(f"{S.SHELL_WORKSPACE}: {state.workspace}")
    low = imgui.get_item_rect_min()
    high = imgui.get_item_rect_max()
    imgui.set_next_window_pos(imgui.ImVec2(low.x, high.y + space(0.5)))
    if imgui.begin_popup(popup):
        for name in state.workspaces:
            row_h = touch_height(24.0)
            chosen, _selected = imgui.selectable(
                f"{name}##ws_{name}",
                name == state.workspace,
                0,
                imgui.ImVec2(max(px(180.0), high.x - low.x), row_h),
            )
            if chosen:
                events.workspace = name
                imgui.close_current_popup()
            _remember(f"workspace:{name}")
        imgui.end_popup()


def _search(width: float, height: float) -> bool:
    """The search field (a button that opens the palette); whether it was pressed."""
    pressed = imgui.invisible_button("##top_search", imgui.ImVec2(width, height))
    _remember("search")
    low, high = imgui.get_item_rect_min(), imgui.get_item_rect_max()
    draw = imgui.get_window_draw_list()
    draw.add_rect_filled(low, high, color_u32("bg.inset"), px(4.0))
    draw.add_rect(
        low,
        high,
        color_u32("accent.marker" if imgui.is_item_focused() else "border.control"),
        px(4.0),
    )
    y = low.y + (height - imgui.get_text_line_height()) / 2
    draw.add_text(
        imgui.ImVec2(low.x + space(2), y), color_u32("text.secondary"), _SEARCH
    )
    hint_x = low.x + space(2) + imgui.calc_text_size(_SEARCH).x + space(2)
    key = shortcut("K")
    shortcut_w = imgui.calc_text_size(key).x
    room = high.x - space(2) - hint_x
    if room > shortcut_w + space(3):
        hint = fit_text(S.SEARCH_HINT, room - shortcut_w - space(2))
        draw.add_text(imgui.ImVec2(hint_x, y), color_u32("text.secondary"), hint)
        draw.add_text(
            imgui.ImVec2(high.x - space(2) - shortcut_w, y),
            color_u32("text.secondary"),
            key,
        )
    _tip(f"{S.SEARCH_HINT} ({key})")
    return pressed


def _pill(state: TopbarState, width: float, height: float, inset: float) -> bool:
    """Draw the connection action with the current status."""
    pressed = imgui.invisible_button(
        "##top_pill", imgui.ImVec2(width, height), imgui.ButtonFlags_.enable_nav
    )
    focused = imgui.is_item_focused()
    keyboard = focused and (
        imgui.shortcut(imgui.Key.enter)
        or imgui.shortcut(imgui.Key.keypad_enter)
        or imgui.shortcut(imgui.Key.space)
    )
    _remember("pill")
    low, high = imgui.get_item_rect_min(), imgui.get_item_rect_max()
    draw = imgui.get_window_draw_list()
    hovered = imgui.is_item_hovered()
    if hovered:
        imgui.set_mouse_cursor(imgui.MouseCursor_.hand)
    if imgui.is_item_active():
        draw.add_rect_filled(low, high, color_u32("bg.selected"), height / 2)
    elif hovered:
        draw.add_rect_filled(low, high, color_u32("bg.hover"), height / 2)
    border = "accent.marker" if focused else "border.control"
    if state.writes_blocked and not focused:
        border = "status.warning"
    draw.add_rect(low, high, color_u32(border), height / 2)
    role = "warning" if state.writes_blocked else state.status_role
    if role not in _STATUS_ROLES:
        role = None
    marker = imgui.calc_text_size(_LOCK).x if state.writes_blocked else px(8)
    marker_x = low.x + min(inset, (width - marker) / 2)
    cy = (low.y + high.y) / 2
    text_role = f"status.{role}.text" if role else "text.secondary"
    if state.writes_blocked:
        draw.add_text(
            imgui.ImVec2(marker_x, cy - imgui.get_text_line_height() / 2),
            color_u32(text_role),
            _LOCK,
        )
    else:
        draw.add_circle_filled(
            imgui.ImVec2(marker_x + marker / 2, cy),
            marker / 2,
            color_u32(f"status.{role}" if role else "text.secondary"),
        )
    text_x = marker_x + marker + space(1)
    room = high.x - inset - text_x
    if room >= imgui.calc_text_size("…").x:
        word = fit_text(_status_text(state), room)
        draw.add_text(
            imgui.ImVec2(text_x, cy - imgui.get_text_line_height() / 2),
            color_u32(text_role),
            word,
        )
    tip = f"{state.status_word}\n{APP.SETTINGS_PAGE_CONNECTION}…"
    if state.writes_blocked:
        tip = f"{tip}\n{Connection.STATUS_WRITES_BLOCKED_HINT}"
    _tip(tip)
    return pressed or keyboard
