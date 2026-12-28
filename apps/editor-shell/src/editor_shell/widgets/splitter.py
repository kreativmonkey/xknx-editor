"""A vertical splitter between two panels: drag it with the pointer or a finger, or focus it and
press Left and Right (Shift for larger steps). The panel to its left owns the width."""

from __future__ import annotations

from math import ceil

from editor_gui import web
from editor_gui.widgets.dpi import px
from imgui_bundle import imgui
from imgui_bundle.imgui import internal

from editor_shell.widgets.tokens import color_u32, space

_STEP = 16.0
_LARGE_STEP = 64.0
HANDLE_WIDTH = 44.0

# The mouse x and the width where the current drag began, per splitter id.
_drag: dict[int, tuple[float, float]] = {}
_last: list[tuple[float, float, float, float]] = [(0.0, 0.0, 0.0, 0.0)]


def clamp_width(width: float, min_w: float, max_w: float) -> float:
    return max(min_w, min(max_w, width))


def calm_gutter_width() -> int:
    """Whole screen pixels reserved for the wide frame's 44-logical-pixel gutter."""
    return ceil(px(HANDLE_WIDTH))


def step_width(
    width: float, direction: int, min_w: float, max_w: float, *, large: bool
) -> float:
    """``width`` moved one key step to the right (1) or left (-1), kept in range."""
    step = _LARGE_STEP if large else _STEP
    return clamp_width(width + direction * px(step), min_w, max_w)


def last_rect() -> tuple[float, float, float, float]:
    """Screen rectangle (left, top, right, bottom) of the handle drawn last."""
    return _last[0]


def _can_start() -> bool:
    """Whether a click may start a drag: no popup is open and the window under the pointer is
    this window or one of its children (not a dialog or menu over the handle)."""
    any_popup = imgui.PopupFlags_.any_popup_id | imgui.PopupFlags_.any_popup_level
    if imgui.is_popup_open("", any_popup):
        return False
    # The handle's own button is active in the frame of the click: let it not block this.
    return imgui.is_window_hovered(
        imgui.HoveredFlags_.root_and_child_windows
        | imgui.HoveredFlags_.allow_when_blocked_by_active_item
    )


def splitter(
    id: str,
    width: float,
    min_w: float,
    max_w: float,
    *,
    calm: bool = False,
    horizontal: bool = False,
    reverse: bool = False,
    regions: tuple[str, str] | None = None,
    gutter: float | None = None,
) -> float:
    """Resize the adjoining panel. Horizontal handles move up/down; reverse grows to the left."""
    width = clamp_width(width, min_w, max_w)
    # Calm splitters reserve the hit area so adjacent widgets own their entire rectangles.
    thickness = px(HANDLE_WIDTH if calm else 6.0)
    if gutter is not None:
        thickness = gutter
    elif calm and not horizontal:
        thickness = calm_gutter_width()
    hit = px(HANDLE_WIDTH) if not calm and web.touch_used() else thickness
    avail = imgui.get_content_region_avail()
    length = max(avail.x if horizontal else avail.y, 1.0)
    start = imgui.get_cursor_screen_pos()
    offset = (hit - thickness) / 2

    def axes(along: float, across: float) -> imgui.ImVec2:
        return (
            imgui.ImVec2(across, along) if horizontal else imgui.ImVec2(along, across)
        )

    imgui.set_cursor_screen_pos(start - axes(offset, 0))
    imgui.invisible_button(
        f"##split_{id}", axes(hit, length), imgui.ButtonFlags_.enable_nav if calm else 0
    )
    low, high = imgui.get_item_rect_min(), imgui.get_item_rect_max()
    _last[0] = (low.x, low.y, high.x, high.y)
    key = imgui.get_id(id)
    # The pointer is tested against the rectangle itself, not through the item: a child
    # window drawn earlier (the list column left of the splitter) would otherwise take the
    # hover of the half that overlaps it.
    io = imgui.get_io()
    pointer = io.mouse_pos.y if horizontal else io.mouse_pos.x
    over = imgui.is_mouse_hovering_rect(low, high, calm) and (not calm or _can_start())
    if over and imgui.is_mouse_clicked(imgui.MouseButton_.left) and _can_start():
        _drag[key] = (pointer, width)
        # A click gives the handle the keyboard focus, also where a child window lies over it.
        internal.set_focus_id(imgui.get_item_id(), internal.get_current_window())
    dragging = key in _drag and imgui.is_mouse_down(imgui.MouseButton_.left)
    direction = -1 if reverse else 1
    if dragging:
        initial, start_width = _drag[key]
        width = clamp_width(start_width + direction * (pointer - initial), min_w, max_w)
    else:
        _drag.pop(key, None)
    # The arrow keys only resize while the handle itself has the keyboard focus.
    focused = imgui.is_item_focused()
    if focused:
        before = imgui.Key.up_arrow if horizontal else imgui.Key.left_arrow
        after = imgui.Key.down_arrow if horizontal else imgui.Key.right_arrow
        if imgui.is_key_pressed(before):
            width = step_width(width, -direction, min_w, max_w, large=io.key_shift)
        elif imgui.is_key_pressed(after):
            width = step_width(width, direction, min_w, max_w, large=io.key_shift)
    hot = over or dragging
    if hot:
        imgui.set_mouse_cursor(
            imgui.MouseCursor_.resize_ns if horizontal else imgui.MouseCursor_.resize_ew
        )
    draw = imgui.get_window_draw_list()
    center = start + axes(thickness / 2, 0)
    if regions is not None:
        left, right = regions
        draw.add_rect_filled(start, center + axes(0, length), color_u32(left))
        draw.add_rect_filled(center, start + axes(thickness, length), color_u32(right))
    if calm and web.touch_used():
        grip = length / 2
        draw.add_rect_filled(
            center + axes(-space(0.5), grip - space(4)),
            center + axes(space(0.5), grip + space(4)),
            color_u32("border.control"),
            space(0.5),
        )
    if hot or focused or not calm:
        role = (
            "accent.marker"
            if calm or dragging or focused
            else ("border.strong" if hot else "border.subtle")
        )
        half = px(1.0 if hot or focused else 0.5)
        draw.add_rect_filled(
            center + axes(-half, 0), center + axes(half, length), color_u32(role)
        )
    imgui.set_cursor_screen_pos(start)
    imgui.dummy(axes(thickness, length))
    return width
