"""Fixed-height tree rows with independent address, name and trailing metadata."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from editor_gui.widgets.text_util import fit_text
from imgui_bundle import imgui
from imgui_bundle.imgui import internal

from editor_shell.widgets.tokens import TypeStyle, color_u32, font, push_type, space

UNLINKED_ICON = ""  # Font Awesome chain-broken
Highlight = tuple[Literal["address", "name", "metadata"], tuple[tuple[int, int], ...]]


@dataclass(frozen=True)
class RowArea:
    start: imgui.ImVec2
    end: imgui.ImVec2
    disclosure_end: float
    name_start: float
    name_end: float
    clicked: bool


def address_tree_row(
    id: str,
    address: str,
    name: str,
    metadata: str,
    depth: int,
    height: float,
    *,
    selected: bool,
    expanded: bool | None,
    highlight: Highlight | None = None,
) -> RowArea:
    """Submit one navigation item and paint its columns, clipped to the list width."""
    start = imgui.get_cursor_screen_pos()
    width = imgui.get_content_region_avail().x
    end = imgui.ImVec2(start.x + width, start.y + height)
    clicked, _ = imgui.selectable(
        id, selected, imgui.SelectableFlags_.none, imgui.ImVec2(width, height)
    )
    draw = imgui.get_window_draw_list()
    if selected:
        marker_end = imgui.ImVec2(start.x + space(0.5), end.y)
        draw.add_rect_filled(start, marker_end, color_u32("accent.marker"))

    def paint(text: str, x: float, style: TypeStyle, role: str, right: float) -> None:
        if not text or x >= right:
            return
        face, size = font(style)
        pos = imgui.ImVec2(x, start.y + (height - size) / 2)
        clip = imgui.ImVec4(start.x, start.y, right, end.y)
        draw.add_text(face, size, pos, color_u32(role), text, cpu_fine_clip_rect=clip)

    def mark(text: str, x: float, style: TypeStyle, right: float) -> None:
        assert highlight is not None
        visible = len(text.removesuffix("…"))
        with push_type(style):
            y = start.y + (height + imgui.get_font_size()) / 2
            for first, last in highlight[1]:
                if first >= visible:
                    break
                last = min(last, visible)
                left = x + imgui.calc_text_size(text[:first]).x
                end_x = min(right, x + imgui.calc_text_size(text[:last]).x)
                if end_x > left:
                    paint(text[first:last], left, style, "accent.link", right)
                    draw.add_line(
                        imgui.ImVec2(left, y),
                        imgui.ImVec2(end_x, y),
                        color_u32("accent.link"),
                    )

    x = start.x + space(2) + min(depth * space(4), width / 4)
    disclosure_end = x + space(4)
    if expanded is not None:
        paint("" if expanded else "", x, TypeStyle.body, "text.secondary", end.x)
    x = disclosure_end
    with push_type(TypeStyle.mono):
        address_width = imgui.calc_text_size(address).x
    paint(address, x, TypeStyle.mono, "text.secondary", end.x)
    if highlight is not None and highlight[0] == "address":
        mark(address, x, TypeStyle.mono, end.x)
    x += address_width + space(2)
    with push_type(TypeStyle.caption):
        if highlight is not None and highlight[0] == "metadata":
            metadata = fit_text(metadata, width * 0.45)
        meta_width = imgui.calc_text_size(metadata).x
    meta_x = end.x - space(2) - meta_width
    name_end = max(x, meta_x - space(2)) if metadata else end.x - space(2)
    if name and x < name_end:
        name_style = TypeStyle.body_strong if depth == 0 else TypeStyle.body
        with push_type(name_style):
            pos = imgui.ImVec2(x, start.y + (height - imgui.get_font_size()) / 2)
            bottom_right = imgui.ImVec2(name_end, end.y)
            if highlight is not None and highlight[0] == "name":
                shown = fit_text(name, name_end - x)
                paint(shown, x, name_style, "text.primary", name_end)
                mark(shown, x, name_style, name_end)
            else:
                internal.render_text_ellipsis(
                    draw, pos, bottom_right, name_end, name, imgui.calc_text_size(name)
                )
    paint(metadata, meta_x, TypeStyle.caption, "text.secondary", end.x)
    if highlight is not None and highlight[0] == "metadata":
        mark(metadata, meta_x, TypeStyle.caption, end.x)
    return RowArea(start, end, disclosure_end, x, name_end, clicked)


def row_cursor(area: RowArea) -> imgui.ImVec2:
    """Put a name input over the row while keeping the caller's fixed row advance."""
    next_row = imgui.get_cursor_screen_pos()
    padding = imgui.get_style().frame_padding
    y = area.start.y + max(
        0.0, (area.end.y - area.start.y - imgui.get_frame_height()) / 2
    )
    imgui.set_cursor_screen_pos(
        imgui.ImVec2(max(area.start.x, area.name_start - padding.x), y)
    )
    return next_row
