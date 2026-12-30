"""Buttons for project data with literal labels."""

from editor_gui.widgets.text_util import fit_text
from imgui_bundle import imgui


def literal_text_button(
    str_id: str,
    text: str,
    size: imgui.ImVec2,
    *,
    suffix: tuple[str, imgui.ImVec4] | None = None,
) -> bool:
    """Draw a button with a separate ID and a label that may contain literal hashes."""
    pressed = imgui.button(f"###{str_id}", size)
    if not imgui.is_item_visible():
        return pressed
    low, high = imgui.get_item_rect_min(), imgui.get_item_rect_max()
    style = imgui.get_style()
    padding_x = style.frame_padding.x
    room = high.x - low.x - 2 * padding_x
    if room <= 0:
        return pressed
    suffix_text, suffix_color = suffix or ("", imgui.ImVec4())
    label = "\n".join(fit_text(line, room) for line in text.split("\n"))
    measured = imgui.calc_text_size(label)
    align = style.button_text_align
    pos = imgui.ImVec2(
        low.x + padding_x + max(0, room - measured.x) * align.x,
        low.y + max(0, high.y - low.y - measured.y) * align.y,
    )
    imgui.get_window_draw_list().add_text(
        imgui.get_font(),
        imgui.get_font_size(),
        pos,
        imgui.get_color_u32(imgui.Col_.text),
        label,
        cpu_fine_clip_rect=imgui.ImVec4(low.x, low.y, high.x - padding_x, high.y),
    )
    remaining = room - measured.x
    if suffix_text and label == text and remaining > 0:
        imgui.get_window_draw_list().add_text(
            imgui.get_font(),
            imgui.get_font_size(),
            imgui.ImVec2(pos.x + measured.x, pos.y),
            imgui.get_color_u32(suffix_color),
            fit_text(suffix_text, remaining),
            cpu_fine_clip_rect=imgui.ImVec4(low.x, low.y, high.x - padding_x, high.y),
        )
    return pressed
