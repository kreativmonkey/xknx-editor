"""Search and choose an instantiated group object for a group address."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from editor_gui.plugins.cockpit.service import device_places
from editor_gui.widgets.dialog import begin_dialog, dialog_buttons, end_dialog
from editor_gui.widgets.dpt_value import dpt_label
from editor_gui.widgets.filter_box import filter_box
from editor_shell.views_ga.link_drop import link_notes
from editor_shell.views_ga.strings import S
from editor_shell.widgets.literal import literal_text_button
from editor_shell.widgets.tokens import color, space, touch_frame_padding
from imgui_bundle import imgui

from xknxeditor.app.device import address_order, com_object_display_name, device_label
from xknxeditor.app.plugins.project.object_linking import datapoint_effect
from xknxeditor.app.word_search import has_words, search_text, search_words

if TYPE_CHECKING:
    from collections.abc import Mapping

    from editor_shell.views_ga.link_drop import LinkDrop

    from xknxeditor.app.device import ComObject
    from xknxeditor.app.plugins.project.object_linking import LinkPreview
    from xknxeditor.app.plugins.project.service import ProjectService


def numbered_object_name(obj: ComObject) -> str:
    return f"#{obj.number} {com_object_display_name(obj) or S.ML_COL_OBJECT}"


@dataclass(frozen=True)
class _Choice:
    db_id: int
    title: str
    detail: str
    search: str
    matches_dpt: bool


class LinkPicker:
    def __init__(self, project: ProjectService, links: LinkDrop) -> None:
        self._project = project
        self._links = links
        self._stamp: tuple[int, int, int] | None = None
        self._choices: list[_Choice] = []
        self._query = ""
        self._selected: int | None = None
        self._preview: LinkPreview | None = None
        self._error: str | None = None

    def _load(self, ga_id: int, token: str | None, names: Mapping[str, str]) -> None:
        linked = {
            link.com_object_id for link in self._project.get_assignments_for_ga(ga_id)
        }
        places = device_places(self._project.get_space_tree())
        choices: list[_Choice] = []
        for device in sorted(
            self._project.devices,
            key=lambda device: address_order(device.individual_address),
        ):
            place = places.get(device.node_id)
            location = " / ".join(place.path) if place is not None else ""
            for obj in device.get_visible_com_objects():
                if obj.db_id is None or obj.db_id in linked:
                    continue
                title = numbered_object_name(obj)
                dpt = dpt_label(obj.dpt.token, names)
                fields = (device_label(device), location, device.description, dpt)
                choices.append(
                    _Choice(
                        obj.db_id,
                        title,
                        "  ·  ".join(filter(None, fields)),
                        search_text(
                            (title, obj.description, device.product_name, *fields)
                        ),
                        datapoint_effect(obj.dpt.token, token, obj.object_size)
                        == "same_dpt",
                    )
                )
        self._choices = sorted(choices, key=lambda choice: not choice.matches_dpt)
        self._selected = None
        self._preview = None
        self._error = None

    def render(
        self, ga_id: int, target: str, token: str | None, names: Mapping[str, str]
    ) -> None:
        title = f"{S.GA_LINK_CONFIRM}###shell_ga_link_picker"
        opened = imgui.button(S.GA_LINK_PICKER)
        if opened:
            self._stamp = None
            self._query = ""
            imgui.open_popup(title)
        with touch_frame_padding():
            if not begin_dialog(title, width=690):
                return
            stamp = (self._project.generation, self._project.revision, ga_id)
            if self._stamp != stamp:
                self._load(ga_id, token, names)
                self._stamp = stamp
            imgui.text_wrapped(target)
            query = filter_box("##link_object_filter", S.GA_LINK_SEARCH, self._query)
            self._render_results(ga_id, query)
            if self._preview is not None:
                for note, warning in link_notes(self._preview, names):
                    if warning:
                        imgui.push_style_color(
                            imgui.Col_.text, color("status.warning.text")
                        )
                    imgui.text_wrapped(note)
                    if warning:
                        imgui.pop_style_color()
            if self._error:
                imgui.text_wrapped(self._error)
            action = dialog_buttons(
                S.GA_LINK_CONFIRM,
                S.BTN_CANCEL,
                enabled=(self._preview is not None and not self._error, True),
            )
            if action == 1 or (
                action == 0
                and self._selected is not None
                and self._links.link(self._selected, ga_id, preview=self._preview)
            ):
                imgui.close_current_popup()
            end_dialog()

    def _render_results(self, ga_id: int, query: str) -> None:
        words = search_words(query)
        choices = [
            choice for choice in self._choices if has_words(words, choice.search)
        ]
        if query != self._query:
            self._query = query
            imgui.set_next_window_scroll(imgui.ImVec2(-1, 0))
            if not any(choice.db_id == self._selected for choice in choices):
                self._selected = None
                self._preview = None
                self._error = None
        height = min(space(8) * 9, imgui.get_main_viewport().work_size.y * 0.35)
        imgui.push_style_var(imgui.StyleVar_.button_text_align, imgui.ImVec2(0, 0.5))
        if imgui.begin_child("##available_objects", imgui.ImVec2(0, height)):
            if not choices:
                imgui.text_wrapped(S.GA_LINK_NO_MATCH)
            clipper = imgui.ListClipper()
            clipper.begin(len(choices))
            while clipper.step():
                for index in range(clipper.display_start, clipper.display_end):
                    choice = choices[index]
                    label = f"{choice.title}\n{choice.detail}"
                    selected = choice.db_id == self._selected
                    if selected:
                        imgui.push_style_color(imgui.Col_.button, color("bg.selected"))
                    if literal_text_button(
                        f"pick_object_{choice.db_id}",
                        label,
                        imgui.ImVec2(-1, 2 * imgui.get_text_line_height() + space(4)),
                    ):
                        self._selected = choice.db_id
                        self._preview = self._project.preview_com_object_link(
                            choice.db_id, ga_id
                        )
                        self._error = self._project.com_object_link_error(
                            choice.db_id, ga_id
                        )
                    imgui.set_item_tooltip(label)
                    if selected:
                        imgui.pop_style_color()
        imgui.end_child()
        imgui.pop_style_var()
