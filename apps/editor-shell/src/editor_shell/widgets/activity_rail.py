"""Icon rails and the shared renderer for their stacked columns."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import TYPE_CHECKING, Literal

from editor_gui.widgets.dpi import px
from imgui_bundle import imgui

from editor_shell.strings import S
from editor_shell.strings import S as WIDGETS
from editor_shell.widgets.sidebar import Rect, SidebarGroup, SidebarItem, draw_badge
from editor_shell.widgets.splitter import HANDLE_WIDTH, last_rect, splitter
from editor_shell.widgets.text import fit_text
from editor_shell.widgets.tokens import (
    TypeStyle,
    color,
    color_u32,
    push_type,
    space,
    touch_height,
)

if TYPE_CHECKING:
    from editor_shell.stack import PanelStack

Pick = Literal["click", "alongside", "only"]

_LEFT = ""
_RIGHT = ""
_TARGET = 44.0
_COLLAPSE = "##collapse"
_LABELS = ""


@dataclass
class ColumnControls:
    side: str
    stack: PanelStack
    toggle: Callable[[], None]
    pick: Callable[[str, Pick], None]
    edit_panel: Callable[[str, bool], None]
    resized: Callable[[], None]
    rects: dict[str, Rect]
    menu: Callable[[], None] | None = None

    @property
    def collapse_icon(self) -> str:
        return _LEFT if self.side == "left" else _RIGHT

    def remember(self, key: str) -> None:
        low, high = imgui.get_item_rect_min(), imgui.get_item_rect_max()
        self.rects[f"{self.side}_{key}"] = (low.x, low.y, high.x, high.y)


def _menu_row(label: str, key: str) -> bool:
    return imgui.selectable(
        f"{label}##{key}", False, 0, imgui.ImVec2(0, touch_height(0))
    )[0]


def _stack_action(column: ColumnControls, key: str) -> str:
    return S.SHELL_STACK_REMOVE if key in column.stack.open_keys else S.SHELL_STACK_PIN


def activity_rail(
    column: ColumnControls,
    width: float,
    groups: Sequence[SidebarGroup],
    *,
    disabled: Mapping[str, str],
    pulse: bool = False,
    labels: bool = False,
    toggle_labels: Callable[[], None] | None = None,
) -> None:
    """Render a rail with click, modifier-click and the shared touch context gesture."""
    target = px(_TARGET)
    inset = space(1) if labels else (width - target) / 2
    row_width = width - 2 * inset
    imgui.push_style_color(imgui.Col_.child_bg, color("bg.region.rail"))
    imgui.push_style_var(imgui.StyleVar_.window_padding, imgui.ImVec2(inset, space(1)))
    imgui.push_style_var(imgui.StyleVar_.item_spacing, imgui.ImVec2(0, 0))
    shown = imgui.begin_child(
        f"##{column.side}_rail",
        imgui.ImVec2(width, 0),
        imgui.ChildFlags_.always_use_window_padding,
        imgui.WindowFlags_.no_scrollbar,
    )
    imgui.pop_style_var(2)
    imgui.pop_style_color()
    if shown:
        if toggle_labels is not None:
            # Keep both controls visible while a long list scrolls above them.
            imgui.push_style_var(imgui.StyleVar_.item_spacing, imgui.ImVec2(0, 0))
            imgui.begin_child(
                "##rail_entries",
                imgui.ImVec2(row_width, -2 * target),
                0,
                imgui.WindowFlags_.no_scrollbar | imgui.WindowFlags_.no_background,
            )
        for index, group in enumerate(groups):
            if index:
                imgui.dummy(imgui.ImVec2(0, space(1)))
            for item in group.items:
                _rail_entry(
                    column, item, disabled.get(item.id), pulse, row_width, labels
                )
                if toggle_labels is not None:
                    imgui.dummy(imgui.ImVec2(0, space(0.5)))
        if toggle_labels is not None:
            imgui.end_child()
        # Keep the toggle reachable under short viewports, after the last entry.
        free = imgui.get_content_region_avail().y - target - space(1)
        if toggle_labels is not None:
            free -= target
        if free > 0:
            imgui.dummy(imgui.ImVec2(0, free))
        open_ = bool(column.stack.open_keys)
        expand = _RIGHT if column.side == "left" else _LEFT
        collapse_label = WIDGETS.SHELL_COLLAPSE if open_ else WIDGETS.SHELL_EXPAND
        if _rail_button(
            _COLLAPSE,
            column.collapse_icon if open_ else expand,
            selected=False,
            width=row_width,
            label=collapse_label if labels else "",
        ):
            column.toggle()
        column.remember("rail_toggle")
        if imgui.is_item_hovered() or imgui.is_item_focused():
            imgui.set_tooltip(collapse_label)
        if toggle_labels is not None:
            label = S.SHELL_HIDE_RAIL_LABELS if labels else S.SHELL_SHOW_RAIL_LABELS
            if _rail_button(
                "labels",
                _LABELS,
                selected=False,
                width=row_width,
                label=label if labels else "",
            ):
                toggle_labels()
            column.remember("rail_labels")
            if imgui.is_item_hovered() or (
                imgui.is_item_focused()
                and imgui.get_current_context().nav_cursor_visible
            ):
                imgui.set_tooltip(label)
            imgui.pop_style_var()
    imgui.end_child()
    column.remember("rail")


def _rail_entry(
    column: ColumnControls,
    item: SidebarItem,
    disabled: str | None,
    pulse: bool,
    width: float,
    labels: bool,
) -> None:
    imgui.begin_disabled(disabled is not None)
    selected = item.id in column.stack.open_keys
    marked = column.stack.collapsed and item.id in column.stack.panels
    pressed = _rail_button(
        item.id,
        item.icon,
        selected=selected,
        marked=marked,
        reverse=column.side == "right",
        item=item,
        pulse=pulse,
        width=width,
        label=item.label if labels else "",
    )
    imgui.end_disabled()
    column.remember(f"rail:{item.id}")
    label = item.label
    if item.tooltip_detail:
        label = f"{label} · {item.tooltip_detail}"
    if (
        imgui.is_item_hovered(imgui.HoveredFlags_.allow_when_disabled)
        or imgui.is_item_focused()
    ):
        imgui.set_tooltip(f"{label}\n{disabled or S.SHELL_STACK_HINT}")
    popup = f"##rail_menu_{item.id}"
    if imgui.is_item_hovered(
        imgui.HoveredFlags_.allow_when_disabled
    ) and imgui.is_mouse_clicked(imgui.MouseButton_.right):
        imgui.open_popup(popup)
    if imgui.begin_popup(popup):
        imgui.text_unformatted(item.label)
        if disabled is not None:
            _disabled_reason(disabled)
        else:
            if _menu_row(S.SHELL_STACK_ONLY, "only"):
                column.pick(item.id, "only")
            if _menu_row(_stack_action(column, item.id), "pin"):
                column.pick(item.id, "alongside")
            column.remember(f"pin:{item.id}")
            _hint()
        imgui.end_popup()
    if pressed:
        io = imgui.get_io()
        extra = io.key_ctrl or (io.config_mac_osx_behaviors and io.key_super)
        column.pick(item.id, "alongside" if extra else "click")


def _rail_button(
    key: str,
    icon: str,
    *,
    selected: bool,
    width: float,
    label: str = "",
    marked: bool = False,
    reverse: bool = False,
    item: SidebarItem | None = None,
    pulse: bool = False,
) -> bool:
    target = px(_TARGET)
    pressed = imgui.invisible_button(
        f"##rail_{key}", imgui.ImVec2(width, target), imgui.ButtonFlags_.enable_nav
    )
    low, high = imgui.get_item_rect_min(), imgui.get_item_rect_max()
    draw = imgui.get_window_draw_list()
    if selected or marked or imgui.is_item_hovered():
        fill = "bg.selected" if marked else "bg.region.side" if selected else "bg.hover"
        draw.add_rect_filled(low, high, color_u32(fill), px(6))
    if selected or marked:
        edge = high.x - space(0.5) if reverse else low.x
        draw.add_rect_filled(
            imgui.ImVec2(edge, low.y + space(2)),
            imgui.ImVec2(edge + space(0.5), high.y - space(2)),
            color_u32("accent.marker"),
        )
    if imgui.is_item_focused():
        draw.add_rect(low, high, color_u32("accent.marker"), px(6))
    badge = item.rail_badge if item is not None else None
    with push_type(TypeStyle.body):
        size = imgui.calc_text_size(icon)
        icon_at = low + imgui.ImVec2((target - size.x) / 2, (target - size.y) / 2)
        if badge is not None:
            icon_at.y = low.y + space(0.5)
        draw.add_text(
            icon_at,
            color_u32("accent.link" if selected or marked else "text.secondary"),
            icon,
        )
        if label:
            draw.add_text(
                imgui.ImVec2(low.x + target - space(1), low.y + (target - size.y) / 2),
                color_u32("text.primary"),
                fit_text(label, width - target),
            )
    if badge is not None:
        draw_badge(
            draw,
            badge,
            high.x - space(0.5),
            low.y + target / 2,
            target / 2,
            target - space(1),
            compact=True,
            pulse=pulse,
        )
    elif pulse and item is not None and item.id == "operations":
        draw.add_rect(low, high, color_u32("accent.marker"), px(6))
    return pressed


def edge_strip(column: ColumnControls, width: float) -> None:
    """Draw the grip at the cursor with a hit area as wide as the gutter in screen pixels."""
    origin = imgui.get_cursor_screen_pos()
    height = imgui.get_content_region_avail().y
    strip = round(space(3))
    target = min(px(2 * _TARGET), height)
    if target <= 0 or not column.stack.panels:
        return
    imgui.set_cursor_screen_pos(origin + imgui.ImVec2(0, (height - target) / 2))
    pressed = imgui.invisible_button(
        f"##{column.side}_edge_strip",
        imgui.ImVec2(width, target),
        imgui.ButtonFlags_.enable_nav,
    )
    column.remember("edge_strip")
    low, high = imgui.get_item_rect_min(), imgui.get_item_rect_max()
    hovered, focused = imgui.is_item_hovered(), imgui.is_item_focused()
    if hovered:
        imgui.set_mouse_cursor(imgui.MouseCursor_.hand)
    if hovered or focused:
        imgui.set_tooltip(S.SHELL_OPEN_SIDEBAR)
    x = origin.x if column.side == "left" else origin.x + width - strip
    draw = imgui.get_window_draw_list()
    draw.add_rect_filled(
        origin, origin + imgui.ImVec2(width, height), color_u32("bg.region.editor")
    )
    draw.add_rect_filled(
        imgui.ImVec2(x, origin.y),
        imgui.ImVec2(x + strip, origin.y + height),
        color_u32("bg.selected" if column.stack.auto_collapsed else "bg.region.side"),
    )
    if hovered:
        draw.add_rect_filled(
            imgui.ImVec2(x, low.y),
            imgui.ImVec2(x + strip, high.y),
            color_u32("bg.hover"),
        )
    if focused:
        draw.add_rect(low, high, color_u32("accent.marker"), space(1))
    dots = color_u32(
        "accent.link"
        if hovered or focused or column.stack.auto_collapsed
        else "text.secondary"
    )
    for offset in (-space(1), 0.0, space(1)):
        draw.add_circle_filled(
            imgui.ImVec2(x + strip / 2, origin.y + height / 2 + offset), px(1.5), dots
        )
    if pressed:
        column.toggle()


def _hint() -> None:
    with push_type(TypeStyle.caption):
        imgui.text_disabled(S.SHELL_STACK_HINT)


def _disabled_reason(reason: str) -> None:
    with push_type(TypeStyle.caption):
        imgui.push_text_wrap_pos(imgui.get_cursor_pos_x() + px(260))
        imgui.text_wrapped(reason)
        imgui.pop_text_wrap_pos()


def panel_column(
    column: ColumnControls,
    width: float,
    labels: Mapping[str, str],
    render: Callable[[str], None],
    *,
    background: str,
    title: str,
    summaries: Mapping[str, str],
    disabled: Mapping[str, str],
) -> None:
    """Fill a column with one panel or a resizable vertical stack."""
    stack = column.stack
    keys = stack.open_keys
    if not keys:
        return
    imgui.push_style_color(imgui.Col_.child_bg, color(background))
    imgui.push_style_var(imgui.StyleVar_.window_padding, imgui.ImVec2(0, 0))
    shown = imgui.begin_child(
        f"##{column.side}_column",
        imgui.ImVec2(width, 0),
        imgui.ChildFlags_.always_use_window_padding,
        imgui.WindowFlags_.no_scrollbar,
    )
    imgui.pop_style_var()
    imgui.pop_style_color()
    if shown:
        stacked = len(keys) > 1
        _column_header(
            column, title if stacked else labels[next(iter(keys))], labels, disabled
        )
        imgui.push_style_color(imgui.Col_.child_bg, color(background))
        _column_body(column, keys, labels, render, summaries)
        imgui.pop_style_color()
    imgui.end_child()
    column.remember("column")


def _quiet_button(icon: str, key: str, tip: str) -> bool:
    imgui.push_style_color(imgui.Col_.button, color("bg.region.side"))
    imgui.push_style_color(imgui.Col_.button_hovered, color("bg.hover"))
    imgui.push_style_var(imgui.StyleVar_.frame_border_size, 0)
    size = px(_TARGET)
    clicked = imgui.button(f"{icon}##{key}", imgui.ImVec2(size, size))
    imgui.pop_style_var()
    imgui.pop_style_color(2)
    if imgui.is_item_hovered() or imgui.is_item_focused():
        imgui.set_tooltip(tip)
    return clicked


def _heading(label: str, x: float, y: float, width: float) -> None:
    with push_type(TypeStyle.label):
        imgui.get_window_draw_list().add_text(
            imgui.ImVec2(x, y + (px(_TARGET) - imgui.get_text_line_height()) / 2),
            color_u32("text.secondary"),
            fit_text(label, width),
        )


def _column_header(
    column: ColumnControls,
    label: str,
    labels: Mapping[str, str],
    disabled: Mapping[str, str],
) -> None:
    x, y = imgui.get_cursor_screen_pos()
    width = imgui.get_content_region_avail().x
    target = px(_TARGET)
    _heading(label, x + space(3), y, width - 2 * target - space(4))
    imgui.set_cursor_screen_pos(imgui.ImVec2(x + width - 2 * target, y))
    if _quiet_button("", "stack_menu", f"{S.SHELL_STACK_MENU}\n{S.SHELL_STACK_HINT}"):
        imgui.open_popup("##stack_menu")
    column.remember("stack_menu")
    if imgui.begin_popup("##stack_menu"):
        if column.menu is not None:
            column.menu()
        for key, name in labels.items():
            reason = disabled.get(key)
            imgui.begin_disabled(reason is not None)
            if _menu_row(f"{_stack_action(column, key)} · {name}", key):
                column.pick(key, "alongside")
            imgui.end_disabled()
            if reason is not None:
                _disabled_reason(reason)
        _hint()
        imgui.end_popup()
    imgui.same_line(0, 0)
    if _quiet_button(column.collapse_icon, "collapse", WIDGETS.SHELL_COLLAPSE):
        column.toggle()
    column.remember("collapse")


def _column_body(
    column: ColumnControls,
    keys: tuple[str, ...],
    labels: Mapping[str, str],
    render: Callable[[str], None],
    summaries: Mapping[str, str],
) -> None:
    stack = column.stack
    stacked = len(keys) > 1
    folded = stack.folded.intersection(keys) if stacked else set[str]()
    unfolded = tuple(k for k in keys if k not in folded)
    handles = sum(a not in folded and b not in folded for a, b in pairwise(keys))
    imgui.push_style_var(imgui.StyleVar_.item_spacing, imgui.ImVec2(0, 0))
    if imgui.begin_child("##stack_body"):
        height = imgui.get_content_region_avail().y / px(1)
        heights = stack.fit_heights(
            height - _TARGET * len(folded) - HANDLE_WIDTH * handles, unfolded
        )
        for index, key in enumerate(keys):
            full = _TARGET if key in folded else heights[key]
            body_height = px(full - (_TARGET if stacked else 0))
            imgui.push_id(key)
            if stacked:
                _panel_header(
                    column, key, labels[key], key in folded, summaries.get(key, "")
                )
            if key not in folded:
                imgui.push_style_var(
                    imgui.StyleVar_.window_padding, imgui.ImVec2(space(2), space(2))
                )
                visible = imgui.begin_child(
                    "##stack_panel",
                    imgui.ImVec2(0, max(px(1), body_height)),
                    imgui.ChildFlags_.always_use_window_padding,
                )
                imgui.pop_style_var()
                if visible:
                    render(key)
                imgui.end_child()
                column.remember(f"panel:{key}")
            if (
                index + 1 < len(keys)
                and key not in folded
                and keys[index + 1] not in folded
            ):
                below = keys[index + 1]
                before = heights[key]
                # fit_heights guarantees both minima, even when the column must scroll.
                floor_height = stack.min_height
                maximum = before + heights[below] - floor_height
                after = splitter(
                    f"{key}:{below}",
                    px(before),
                    px(floor_height),
                    px(maximum),
                    calm=True,
                    horizontal=True,
                ) / px(1)
                column.rects[f"{column.side}_splitter:{key}:{below}"] = last_rect()
                if abs(after - before) > 0.5:
                    stack.resize(key, below, after, heights)
                    column.resized()
            imgui.pop_id()
    imgui.end_child()
    imgui.pop_style_var()


def _panel_header(
    column: ColumnControls, key: str, label: str, folded: bool, summary: str
) -> None:
    x, y = imgui.get_cursor_screen_pos()
    width = imgui.get_content_region_avail().x
    target = px(_TARGET)
    name = f"{label} · {summary}" if summary else label
    if _quiet_button("" if folded else "", "fold", name):
        column.edit_panel(key, False)
    column.remember(f"fold:{key}")
    _heading(name, x + target + space(1), y, width - 2 * target - space(2))
    imgui.same_line(0, 0)
    imgui.set_cursor_screen_pos(imgui.ImVec2(x + width - target, y))
    if _quiet_button("", "remove", S.SHELL_STACK_REMOVE):
        column.edit_panel(key, True)
    column.remember(f"remove:{key}")
