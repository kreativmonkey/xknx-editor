"""The view sidebar of the shell: rows of icon, label and count or badge, grouped under small
group names.

Three shapes: expanded (200 px), collapsed to icons (52 px; the label shows when hovered and
after a long press, which counts as a right click) and a drawer (240 px, labels always, no
collapse button: the caller closes it).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

from editor_gui.widgets.dpi import px
from imgui_bundle import imgui

from editor_shell.strings import S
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

_TOGGLE = "#toggle"
_COLLAPSE_ICON = ""
_EXPAND_ICON = ""
_NAV_ICON = ""
_LABELS_ICON = ""
# How long the label of a collapsed row stays after a long press, in seconds.
_TIP_SECONDS = 1.5


@dataclass(frozen=True)
class SidebarBadge:
    text: str
    role: str = "neutral"
    icon: str = ""


@dataclass(frozen=True)
class SidebarItem:
    id: str
    label: str
    icon: str
    badges: tuple[SidebarBadge, ...] = ()
    rail_badge: SidebarBadge | None = None
    tooltip_detail: str | None = None


@dataclass(frozen=True)
class SidebarGroup:
    label: str
    items: Sequence[SidebarItem] = field(default_factory=lambda: [])


@dataclass
class SidebarEvents:
    selected: str | None = None
    toggled: bool = False


@dataclass(frozen=True)
class SidebarLayout:
    width: float
    labels: bool
    collapse_button: bool


def sidebar_layout(*, expanded: bool, drawer: bool) -> SidebarLayout:
    if drawer:
        return SidebarLayout(px(240.0), True, False)
    return SidebarLayout(px(200.0 if expanded else 52.0), expanded, True)


_rects: dict[str, Rect] = {}
# The status role of the dot drawn on the icon of a collapsed row, by row id.
_dots: dict[str, str] = {}
# The text of the tooltip shown last.
_last_tip: list[str] = [""]
# (row id, until) of a label shown after a long press.
_tip: list[tuple[str, float]] = [("", 0.0)]


def item_rects() -> dict[str, Rect]:
    """Screen rectangles of the rows drawn last (the collapse button is ``"#toggle"``)."""
    return dict(_rects)


def status_dots() -> dict[str, str]:
    """Rows of the last frame that show a status dot on their icon (collapsed sidebar), by role."""
    return dict(_dots)


def last_tooltip() -> str:
    """The text of the row tooltip shown last."""
    return _last_tip[0]


def sidebar(
    groups: Sequence[SidebarGroup],
    current: str,
    expanded: bool,
    *,
    drawer: bool,
    disabled: Mapping[str, str] | None = None,
    drawer_toggle: bool = False,
    toggle_labels: Callable[[], None] | None = None,
) -> SidebarEvents:
    """Draw the sidebar at the cursor, full height. ``current`` is the id of the selected row."""
    layout = sidebar_layout(expanded=expanded, drawer=drawer)
    events = SidebarEvents()
    flags = imgui.WindowFlags_.no_scrollbar
    if drawer:
        flags |= imgui.WindowFlags_.no_background
    _rects.clear()
    _dots.clear()
    imgui.push_style_color(imgui.Col_.child_bg, color("bg.canvas"))
    imgui.push_style_var(imgui.StyleVar_.window_padding, imgui.ImVec2(0, space(1)))
    imgui.push_style_var(imgui.StyleVar_.item_spacing, imgui.ImVec2(0, 0))
    if imgui.begin_child(
        "##nav_drawer" if drawer else "##sidebar",
        imgui.ImVec2(layout.width, 0),
        imgui.ChildFlags_.always_use_window_padding,
        flags,
    ):
        window = imgui.get_window_pos()
        size = imgui.get_window_size()
        draw = imgui.get_window_draw_list()
        if drawer:
            # ImGui can batch child backgrounds into the parent, below earlier siblings.
            draw.add_rect_filled(window, window + size, color_u32("bg.canvas"))
        _content(
            groups,
            current,
            layout,
            events,
            disabled or {},
            drawer_toggle,
            toggle_labels,
        )
        draw.add_line(
            imgui.ImVec2(window.x + size.x - 1, window.y),
            imgui.ImVec2(window.x + size.x - 1, window.y + size.y),
            color_u32("border.strong" if drawer else "border.subtle"),
        )
    imgui.end_child()
    imgui.pop_style_var(2)
    imgui.pop_style_color()
    return events


def _content(
    groups: Sequence[SidebarGroup],
    current: str,
    layout: SidebarLayout,
    events: SidebarEvents,
    disabled: Mapping[str, str],
    drawer_toggle: bool,
    toggle_labels: Callable[[], None] | None,
) -> None:
    row_h = touch_height(24.0)
    for group in groups:
        if layout.labels:
            with push_type(TypeStyle.label):
                imgui.dummy(imgui.ImVec2(0, space(3)))
                imgui.set_cursor_pos_x(space(3) + space(1))
                imgui.text_colored(color("text.secondary"), group.label)
                imgui.dummy(imgui.ImVec2(0, space(1)))
        elif group is not groups[0]:
            imgui.dummy(imgui.ImVec2(0, space(2)))
        for item in group.items:
            reason = disabled.get(item.id)
            height = (
                touch_height(36.0)
                if not layout.labels and item.rail_badge is not None
                else row_h
            )
            if _row(
                item,
                item.id == current,
                layout,
                height,
                reason=reason,
            ):
                events.selected = item.id
            if reason is not None and layout.labels:
                with push_type(TypeStyle.caption):
                    imgui.set_cursor_pos_x(space(3))
                    imgui.push_text_wrap_pos(layout.width - space(3))
                    imgui.text_disabled(reason)
                    imgui.pop_text_wrap_pos()
    if layout.collapse_button:
        free = imgui.get_content_region_avail().y - row_h - space(1)
        if toggle_labels is not None:
            free -= row_h
        if free > 0:
            imgui.dummy(imgui.ImVec2(0, free))
        if drawer_toggle:
            label, icon = S.SHELL_NAVIGATION, _NAV_ICON
        else:
            label = S.SHELL_COLLAPSE if layout.labels else S.SHELL_EXPAND
            icon = _COLLAPSE_ICON if layout.labels else _EXPAND_ICON
        if _row(SidebarItem(_TOGGLE, label, icon), False, layout, row_h, quiet=True):
            events.toggled = True
        if toggle_labels is not None:
            label = (
                S.SHELL_HIDE_RAIL_LABELS if layout.labels else S.SHELL_SHOW_RAIL_LABELS
            )
            item = SidebarItem("#labels", label, _LABELS_ICON)
            if _row(item, False, layout, row_h, quiet=True):
                toggle_labels()


def _row(
    item: SidebarItem,
    selected: bool,
    layout: SidebarLayout,
    height: float,
    *,
    quiet: bool = False,
    reason: str | None = None,
) -> bool:
    """One row across the sidebar; whether it was pressed."""
    key, label, icon = item.id, item.label, item.icon
    margin = space(1)
    width = layout.width - 2 * margin
    imgui.set_cursor_pos_x(margin)
    imgui.begin_disabled(reason is not None)
    pressed = imgui.invisible_button(f"##row_{key}", imgui.ImVec2(width, height))
    imgui.end_disabled()
    low, high = imgui.get_item_rect_min(), imgui.get_item_rect_max()
    _rects[key] = (low.x, low.y, high.x, high.y)
    hovered = imgui.is_item_hovered()
    draw = imgui.get_window_draw_list()
    if selected:
        draw.add_rect_filled(low, high, color_u32("bg.raised"), px(6.0))
        draw.add_rect_filled(
            imgui.ImVec2(low.x - margin, low.y + px(4.0)),
            imgui.ImVec2(low.x - margin + px(2.0), high.y - px(4.0)),
            color_u32("accent.marker"),
        )
    elif hovered:
        draw.add_rect_filled(low, high, color_u32("bg.hover"), px(6.0))
    if imgui.is_item_focused() and not hovered:
        draw.add_rect(low, high, color_u32("accent.marker"), px(6.0))
    with push_type(TypeStyle.body):
        line = imgui.get_text_line_height()
        slot = px(16.0)
        rail_badge = item.rail_badge if not layout.labels else None
        y = low.y + height * (0.75 if rail_badge is not None else 0.5) - line / 2
        icon_x = low.x + (space(3) if layout.labels else (width - slot) / 2)
        glyph = imgui.calc_text_size(icon).x
        draw.add_text(
            imgui.ImVec2(icon_x + (slot - glyph) / 2, y),
            color_u32(
                "text.disabled"
                if reason
                else "accent.link"
                if selected
                else "text.secondary"
            ),
            icon,
        )
        shown = label
        role = item.badges[0].role if item.badges else "neutral"
        if rail_badge is not None:
            draw_badge(
                draw,
                rail_badge,
                high.x,
                low.y,
                height / 2,
                width,
                compact=True,
            )
        elif not layout.labels and role != "neutral":
            # The badge is state: a dot on the icon (its text is in the tooltip).
            radius = px(4.0)
            centre = imgui.ImVec2(icon_x + slot - px(1.0), y + px(2.0))
            draw.add_circle_filled(centre, radius + px(1.0), color_u32("bg.canvas"))
            draw.add_circle_filled(centre, radius, color_u32(f"status.{role}"))
            _dots[key] = role
        if layout.labels:
            right = high.x - space(3)
            text_x = icon_x + slot + space(2)
            if item.badges:
                gap = space(1)
                label_width = min(imgui.calc_text_size(label).x, px(32))
                room = max(0, right - text_x - label_width - len(item.badges) * gap)
                for remaining, badge in enumerate(reversed(item.badges)):
                    left = draw_badge(
                        draw,
                        badge,
                        right,
                        low.y,
                        height,
                        room / (len(item.badges) - remaining),
                    )
                    if left < right:
                        room -= right - left
                        right = left - gap
            shown = fit_text(label, right - text_x)
            if shown:
                draw.add_text(
                    imgui.ImVec2(text_x, y),
                    color_u32(
                        "text.disabled"
                        if reason
                        else "text.secondary"
                        if quiet
                        else "text.primary"
                    ),
                    shown,
                )
    detail = item.tooltip_detail or " · ".join(badge.text for badge in item.badges)
    _tooltip(
        key,
        f"{label}\n{reason}"
        if reason
        else (S.SHELL_LABEL_WITH_BADGE(label, detail) if detail else label),
        label != shown or item.tooltip_detail is not None,
        layout,
    )
    return pressed


def draw_badge(
    draw: imgui.ImDrawList,
    badge: SidebarBadge,
    right: float,
    top: float,
    height: float,
    room: float,
    *,
    compact: bool = False,
    pulse: bool = False,
) -> float:
    """Draw a pill ending at ``right``; return its left edge."""
    role = badge.role
    with push_type(TypeStyle.caption):
        padding = space(0.5 if compact else 2)
        prefix = f"{badge.icon} " if badge.icon else ""
        count = fit_text(
            badge.text, room - 2 * padding - imgui.calc_text_size(prefix).x
        )
        text = f"{prefix}{count}".rstrip()
        size = imgui.calc_text_size(text)
        pill_w = size.x + 2 * padding
        if not text or pill_w > room:
            return right
        pill_h = size.y + space(0.5) * 2
        left = right - pill_w
        y = top + (height - pill_h) / 2
        if role == "neutral":
            fill, ink = "bg.raised", "text.secondary"
        else:
            fill, ink = f"status.{role}.subtle", f"status.{role}.text"
        if pulse:
            fill, ink = "accent", "accent.text"
        draw.add_rect_filled(
            imgui.ImVec2(left, y),
            imgui.ImVec2(right, y + pill_h),
            color_u32(fill),
            pill_h / 2,
        )
        draw.add_text(
            imgui.ImVec2(left + padding, y + (pill_h - size.y) / 2),
            color_u32(ink),
            text,
        )
    return left


def _tooltip(key: str, text: str, truncated: bool, layout: SidebarLayout) -> None:
    """The label (with the badge text) of an icon-only or truncated row on hover, and for a
    moment after a long press (a right click)."""
    if imgui.is_item_clicked(imgui.MouseButton_.right):
        _tip[0] = (key, imgui.get_time() + _TIP_SECONDS)
    held = _tip[0][0] == key and imgui.get_time() < _tip[0][1]
    if (not layout.labels or truncated) and (
        imgui.is_item_hovered(imgui.HoveredFlags_.allow_when_disabled) or held
    ):
        _last_tip[0] = text
        imgui.set_tooltip(text)
