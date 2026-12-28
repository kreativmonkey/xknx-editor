"""Compact controls for the editor group strip."""

from __future__ import annotations

from typing import Literal

from editor_gui.widgets.dpi import px
from imgui_bundle import imgui

from editor_shell.strings import S
from editor_shell.widgets.editor_tabs import TAB_PAYLOAD, dragged_tab_key
from editor_shell.widgets.tokens import (
    TypeStyle,
    color,
    color_u32,
    push_type,
    space,
    touch_height,
)

SPLIT_DOWN = ""  # Font Awesome caret-square-o-down
SPLIT_RIGHT = ""  # Font Awesome caret-square-o-right
MORE = ""
CLOSE = ""


def strip_button(icon: str, key: str, label: str, height: float) -> bool:
    imgui.push_style_color(imgui.Col_.button, color("bg.canvas"))
    imgui.push_style_color(imgui.Col_.button_hovered, color("bg.hover"))
    pressed = imgui.button(f"{icon}##{key}", imgui.ImVec2(height, height))
    imgui.pop_style_color(2)
    if imgui.is_item_hovered() or imgui.is_item_focused():
        imgui.set_tooltip(label)
    return pressed


def action(label: str, *, enabled: bool = True) -> bool:
    flags = imgui.SelectableFlags_.none if enabled else imgui.SelectableFlags_.disabled
    pressed, _ = imgui.selectable(label, False, flags, imgui.ImVec2(0, touch_height(0)))
    return pressed


def switch_button(number: int, active: bool) -> bool:
    if active:
        imgui.push_style_color(imgui.Col_.button, color("bg.selected"))
    size = px(44)
    label = S.SHELL_EDITOR_GROUP.format(number=number)
    pressed = imgui.button(f"{number}##{label}", imgui.ImVec2(size, size))
    if active:
        imgui.pop_style_color()
    if imgui.is_item_hovered() or imgui.is_item_focused():
        imgui.set_tooltip(label)
    return pressed


def focus_line(start: imgui.ImVec2, width: float) -> None:
    imgui.get_window_draw_list().add_rect_filled(
        start, start + imgui.ImVec2(width, px(2)), color_u32("accent.marker")
    )


def hosted_placeholder(title: str, kind: str) -> bool:
    """Draw the object card and allow its button or background to activate the group."""
    avail = imgui.get_content_region_avail()
    width, height = min(avail.x, px(384)), min(avail.y, px(148))
    imgui.push_style_color(imgui.Col_.child_bg, color("bg.surface"))
    imgui.push_style_var(
        imgui.StyleVar_.window_padding, imgui.ImVec2(space(4), space(3))
    )
    shown = imgui.begin_child(
        "##hosted_placeholder",
        imgui.ImVec2(max(1.0, width), max(1.0, height)),
        imgui.ChildFlags_.always_use_window_padding,
    )
    imgui.pop_style_var()
    imgui.pop_style_color()
    clicked = False
    if shown:
        with push_type(TypeStyle.caption):
            imgui.text_colored(color("text.secondary"), kind)
        with push_type(TypeStyle.title):
            imgui.text_wrapped(title)
        clicked = imgui.button(S.SHELL_EDIT_HERE, imgui.ImVec2(0, px(44)))
        with push_type(TypeStyle.caption):
            imgui.text_wrapped(S.SHELL_ONE_GROUP_AT_A_TIME)
        clicked = clicked or (
            imgui.is_window_hovered(
                imgui.HoveredFlags_.allow_when_blocked_by_active_item
            )
            and imgui.is_mouse_released(0)
            and not imgui.internal.is_drag_drop_active()
        )
    imgui.end_child()
    return clicked


def edge_drop() -> tuple[str, Literal["down", "right"], bool] | None:
    """Accept only editor tabs at the nearest quarter of this editor's edges."""
    key = dragged_tab_key()
    if key is None:
        return None
    start, size = imgui.get_window_pos(), imgui.get_window_size()
    point = imgui.get_mouse_pos() - start
    x, y = point.x / max(1.0, size.x), point.y / max(1.0, size.y)
    if not (0 <= x < 1 and 0 <= y < 1):
        return None
    distance, edge = min((y, 0), (1 - y, 1), (x, 2), (1 - x, 3))
    if distance >= 0.25:
        return None
    end = start + size
    if edge == 0:
        end.y -= size.y * 0.75
    elif edge == 1:
        start.y += size.y * 0.75
    elif edge == 2:
        end.x -= size.x * 0.75
    else:
        start.x += size.x * 0.75
    if not imgui.internal.begin_drag_drop_target_custom(
        imgui.internal.ImRect(start, end), imgui.get_id("##split_edge")
    ):
        return None
    fill = color("bg.selected")
    fill.w = 0.55
    draw = imgui.get_foreground_draw_list()
    draw.add_rect_filled(start, end, imgui.get_color_u32(fill))
    draw.add_rect(start, end, color_u32("accent.marker"), thickness=px(2))
    accepted = imgui.accept_drag_drop_payload_py_id(
        TAB_PAYLOAD, imgui.DragDropFlags_.accept_no_draw_default_rect
    )
    imgui.end_drag_drop_target()
    if accepted is not None:  # pyright: ignore[reportUnnecessaryComparison]
        return key, "down" if edge < 2 else "right", edge % 2 == 0
    return None
