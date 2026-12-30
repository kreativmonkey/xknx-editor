"""Device label order and the device rows drawn in the project trees."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from imgui_bundle import imgui
from imgui_bundle.imgui import internal

from editor_gui.strings import S
from editor_gui.widgets.bidi import visual_order
from editor_gui.widgets.description import (
    device_marks_width,
    render_device_marks,
    wrapped_tooltip,
)
from editor_gui.widgets.dpi import px
from editor_gui.widgets.fonts import bold
from editor_gui.widgets.text_util import fit_text
from editor_gui.widgets.tree import row_height
from xknxeditor.app.settings import load_settings, save_settings
from xknxeditor.app.settings_model import Setting

if TYPE_CHECKING:
    from xknxeditor.app.device import Device, UnloadedDevice


@dataclass(frozen=True)
class DeviceLabel:
    address: str
    primary: str
    secondary: str = ""

    @property
    def title(self) -> str:
        return self.main + self.suffix

    @property
    def main(self) -> str:
        return f"{self.address}  {self.primary}" if self.address else self.primary

    @property
    def suffix(self) -> str:
        return f"  ·  {self.secondary}" if self.secondary else ""


def device_label_parts(
    address: str,
    name: str,
    description: str,
    product: str,
    *,
    description_first: bool = True,
) -> DeviceLabel:
    """The same single-line label for a tree, editor title or linked-object cell."""
    detail = " ".join(description.split())
    product = " ".join(product.split())
    name = " ".join(name.split()) or product or "?"
    if not detail:
        return DeviceLabel(address, name)
    primary, secondary = (
        (detail, product or name) if description_first else (name, detail)
    )
    return DeviceLabel(address, primary, secondary if secondary != primary else "")


def device_label_for(
    device: Device | UnloadedDevice,
    *,
    description_first: bool = True,
    address: str | None = None,
) -> DeviceLabel:
    return device_label_parts(
        device.individual_address if address is None else address,
        device.display_name,
        device.description,
        device.product_name or device.display_name,
        description_first=description_first,
    )


_ORDER = "device_label_order"


class DeviceLabels:
    """An interface-specific default and a shared, persisted user preference."""

    def __init__(self, *, shell: bool) -> None:
        self.shell = shell
        saved = load_settings("app").get(_ORDER)
        self.description_first = (
            saved == "description_first"
            if saved in ("description_first", "name_first")
            else shell
        )

    @property
    def readable_rows(self) -> bool:
        return self.shell or self.description_first

    def setting(self) -> Setting:
        return Setting(
            _ORDER,
            lambda: S.SETTING_DEVICE_LABEL_ORDER,
            "choice",
            get=lambda: "description_first" if self.description_first else "name_first",
            set=self.set_order,
            choices=lambda: [
                ("description_first", S.DEVICE_LABEL_DESCRIPTION_FIRST),
                ("name_first", S.DEVICE_LABEL_NAME_FIRST),
            ],
        )

    def set_order(self, order: object) -> None:
        data = load_settings("app")
        data[_ORDER] = order
        if save_settings("app", data):
            self.description_first = order == "description_first"


def draw_device_row(
    node_id: int,
    label: DeviceLabel,
    description: str,
    start: imgui.ImVec2,
    *,
    hovered: bool,
    strong: bool = False,
    icon: str = "",
    details: str = "",
) -> None:
    """Draw the label over its navigation item, leaving independent slots for status icons."""
    window = internal.get_current_window()
    right = window.clip_rect.max.x - px(3)
    marks = device_marks_width()
    text_end = right - marks - px(8)
    height = row_height()
    draw = imgui.get_window_draw_list()
    x = start.x

    def paint(text: str, color: imgui.Col_) -> None:
        nonlocal x
        room = text_end - x
        if not text or room < imgui.calc_text_size("…").x:
            return
        visual = visual_order(text)
        shown = fit_text(visual, room)
        size = imgui.get_font_size()
        pos = imgui.ImVec2(x, round(start.y + (height - size) / 2))
        draw.add_text(pos, imgui.get_color_u32(color), shown)
        x = text_end if shown != visual else x + imgui.calc_text_size(shown).x + px(8)

    if icon:
        icon_slot = 1.5 * imgui.get_font_size()
        x += (icon_slot - imgui.calc_text_size(icon).x) / 2
        paint(icon, imgui.Col_.text_disabled)
        x = start.x + icon_slot + px(8)
    paint(label.address, imgui.Col_.text)
    if strong:
        with bold():
            paint(label.primary, imgui.Col_.text)
    else:
        paint(label.primary, imgui.Col_.text)
    paint(label.secondary, imgui.Col_.text_disabled)

    marks_hovered = render_device_marks(node_id, None, show_pending=True, right=right)
    if hovered and not marks_hovered:
        note = description.strip()
        lines = [label.title]
        # The title already carries a single-line description in full.
        if "\n" in note:
            lines.append(note)
        lines.extend(
            line
            for line in details.splitlines()
            if line not in (label.primary, label.secondary)
        )
        wrapped_tooltip("\n".join(dict.fromkeys(lines)))
