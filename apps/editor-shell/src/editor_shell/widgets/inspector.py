"""Inspector properties for the right sidebar or the responsive sheet."""

from __future__ import annotations

from typing import TYPE_CHECKING

from editor_gui.widgets.dpi import px
from editor_gui.widgets.flow import button_width
from imgui_bundle import imgui

from editor_shell.strings import S
from editor_shell.widgets.splitter import clamp_width
from editor_shell.widgets.tokens import TypeStyle, color, push_type, space, touch_height
from xknxeditor.app.settings import load_settings

if TYPE_CHECKING:
    from collections.abc import Callable

    from editor_shell.layout import Form

_WIDTH_KEY = "shell_inspector_width"
_MIN = 220.0
_MAX = 480.0
_DEFAULT = 280.0
_SHEET_FLAGS = (
    imgui.WindowFlags_.no_title_bar
    | imgui.WindowFlags_.no_move
    | imgui.WindowFlags_.no_resize
    | imgui.WindowFlags_.no_saved_settings
    | imgui.WindowFlags_.no_docking
)


class Inspector:
    def __init__(
        self,
        on_change: Callable[[], None] | None = None,
        request_change: Callable[[Callable[[], None]], None] | None = None,
    ) -> None:
        saved = load_settings("app").get(_WIDTH_KEY)
        self.width = (
            clamp_width(float(saved), _MIN, _MAX)
            if isinstance(saved, (int, float))
            else _DEFAULT
        )
        self.docked = True
        self.docked_content: Callable[[], None] | None = None
        self.sheet = False
        self._on_change = on_change
        self._request_change = request_change
        self._focus_sheet = False

    def visible(self, form: Form) -> bool:
        return self.docked if form == "wide" else self.sheet

    def show(self, form: Form, shown: bool) -> None:
        if self.visible(form) == shown:
            return
        if form == "wide":
            self.docked = shown
        else:
            self._focus_sheet = shown and not self.sheet
            self.sheet = shown
        if self._on_change is not None:
            self._on_change()

    def restore(self, *, docked: bool, sheet: bool) -> None:
        self.docked = docked
        self._focus_sheet = sheet and not self.sheet
        self.sheet = sheet

    def _request_visibility(self, form: Form, shown: bool) -> None:
        if self._request_change is None:
            self.show(form, shown)
        else:
            self._request_change(lambda: self.show(form, shown))

    def toggle_button(self, form: Form) -> None:
        if form == "wide":
            return
        opened = self.visible(form)
        if opened:
            imgui.push_style_color(imgui.Col_.button, color("bg.selected"))
        label = S.SHELL_INSPECTOR
        size = imgui.ImVec2(touch_height(button_width(label)), touch_height(0))
        imgui.set_cursor_pos_x(
            imgui.get_cursor_pos_x()
            + max(0, imgui.get_content_region_avail().x - size.x)
        )
        if imgui.button(f"{label}###toggle_inspector", size):
            self._request_visibility(form, not opened)
        if opened:
            imgui.pop_style_color()

    def render(
        self,
        form: Form,
        content: Callable[[], None],
        properties: Callable[[], None],
        *,
        sheet_identity: tuple[str, str] | None = None,
    ) -> None:
        """Draw the editor body. The wide shell draws the docked properties in its right stack."""
        origin = imgui.get_cursor_screen_pos()
        avail = imgui.get_content_region_avail()
        if form == "wide":
            self.docked_content = properties
        if imgui.begin_child("##inspector_body"):
            content()
        imgui.end_child()
        if form != "wide" and self.sheet:
            self._sheet(form, origin, avail, properties, sheet_identity)

    def _sheet(
        self,
        form: Form,
        origin: imgui.ImVec2,
        avail: imgui.ImVec2,
        properties: Callable[[], None],
        identity: tuple[str, str] | None,
    ) -> None:
        viewport = imgui.get_main_viewport()
        if form == "narrow":
            pos, size = viewport.work_pos, viewport.work_size
        else:
            width = min(px(self.width), avail.x)
            pos = imgui.ImVec2(origin.x + avail.x - width, origin.y)
            size = imgui.ImVec2(width, avail.y)
        imgui.set_next_window_pos(pos)
        imgui.set_next_window_size(size)
        if self._focus_sheet:
            imgui.set_next_window_focus()
            self._focus_sheet = False
        imgui.push_style_color(imgui.Col_.window_bg, color("bg.surface"))
        imgui.push_style_color(imgui.Col_.border, color("border.strong"))
        imgui.push_style_var(
            imgui.StyleVar_.window_padding, imgui.ImVec2(space(4), space(3))
        )
        imgui.push_style_var(imgui.StyleVar_.window_border_size, px(1))
        shown, _ = imgui.begin("###xknx_inspector_sheet", flags=_SHEET_FLAGS)
        imgui.pop_style_var(2)
        imgui.pop_style_color(2)
        if shown:
            close = S.SHELL_BACK if form == "narrow" else S.BTN_CLOSE
            size = imgui.ImVec2(touch_height(button_width(close)), touch_height(0))
            if imgui.button(f"{close}###close_inspector", size) or (
                imgui.is_window_focused(imgui.FocusedFlags_.root_and_child_windows)
                and imgui.shortcut(imgui.Key.escape)
            ):
                self._request_visibility(form, False)
            if self.sheet:
                if form == "narrow" and identity is not None:
                    name, address = identity
                    if name:
                        with push_type(TypeStyle.title):
                            imgui.text_wrapped(name)
                    with push_type(TypeStyle.mono):
                        imgui.text_colored(color("text.secondary"), address)
                    imgui.separator()
                properties()
        imgui.end()
