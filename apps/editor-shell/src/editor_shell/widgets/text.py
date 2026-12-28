from editor_gui.widgets.text_util import fit_text as shorten
from imgui_bundle import imgui


def fit_text(text: str, room: float) -> str:
    """Hide a label if even the ellipsis would overrun its controls."""
    if room <= 0:
        return ""
    label = shorten(text, room)
    return "" if label == "…" and imgui.calc_text_size(label).x > room else label
