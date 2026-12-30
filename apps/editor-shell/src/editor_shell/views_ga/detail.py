"""Native detail tabs for group addresses and their main, middle and Free-style ranges."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Sequence
from typing import TYPE_CHECKING

from editor_gui.plugins.project.ui.group_addresses import range_ga_texts
from editor_gui.strings import S as APP
from editor_gui.widgets.device_rows import device_label_for
from editor_gui.widgets.dialog import begin_dialog, dialog_buttons, end_dialog
from editor_gui.widgets.dpi import px
from editor_gui.widgets.dpt_select import dpt_combo
from editor_gui.widgets.dpt_value import dpt_label
from editor_gui.widgets.flow import button_width, same_line_if_fits
from editor_gui.widgets.strings import S as WIDGETS
from editor_gui.widgets.tables import (
    begin_data_table,
    data_table_headers,
    row_selectable,
)
from editor_gui.widgets.text_util import fit_text, text_clipped_tooltip
from editor_gui.widgets.x_button import x_button
from editor_shell.layout import form as shell_form
from editor_shell.views_ga.editing import create_address, validate
from editor_shell.views_ga.link_picker import LinkPicker, numbered_object_name
from editor_shell.views_ga.strings import S
from editor_shell.widgets.inline_rename import (
    RenameKind,
    RenameResult,
    cancel_rename,
    inline_rename,
)
from editor_shell.widgets.literal import literal_text_button
from editor_shell.widgets.tokens import (
    Density,
    TypeStyle,
    color,
    push_type,
    space,
    touch_frame_padding,
    touch_height,
    use_density,
)
from imgui_bundle import imgui
from imgui_bundle.imgui import internal

from xknxeditor.app.device import device_label
from xknxeditor.proj import GroupAddressSecurityError
from xknxeditor.proj.core.addressing import GroupAddressStyle, format_ga, parse_ga

if TYPE_CHECKING:
    from editor_gui.widgets.device_rows import DeviceLabel, DeviceLabels
    from editor_shell.layout import Form
    from editor_shell.views import ViewHost
    from editor_shell.views_ga.group_value import GroupValueReads
    from editor_shell.views_ga.link_drop import LinkDrop
    from editor_shell.views_ga.model import CreateKind, Row, RowKey

    from xknxeditor.app.device import ComObject, Device
    from xknxeditor.app.plugins.project.service import Assignment, ProjectService
    from xknxeditor.proj.core.service import DeviceLinkInfo

_DELETE = "###native_ga_range_delete"
_LINK = "###native_ga_link_detail"
_LINK_MENU = "##linked_object_actions"
_NEXT = ""
_CANCEL = ""
_TABLE_FLAGS = (
    imgui.TableFlags_.borders_inner_h
    | imgui.TableFlags_.sizing_stretch_same
    | imgui.TableFlags_.scroll_y
    | imgui.TableFlags_.no_saved_settings
)


def _section(text: str) -> None:
    if imgui.get_content_region_avail().x >= space(8) * 8:
        imgui.dummy(imgui.ImVec2(0, space(3)))
    with push_type(TypeStyle.body_strong):
        imgui.text_wrapped(text)


def _caption(text: str, *, error: bool = False) -> None:
    with push_type(TypeStyle.caption):
        imgui.push_style_color(
            imgui.Col_.text, color("status.error.text" if error else "text.secondary")
        )
        imgui.text_wrapped(text)
        imgui.pop_style_color()


def _mono(text: str) -> None:
    with push_type(TypeStyle.mono):
        imgui.text_unformatted(text)


def _table(
    id: str, columns: Sequence[tuple[str, float]], rows: int, width: float = 0
) -> bool:
    style = imgui.get_style()
    height = (
        rows * (imgui.get_frame_height() + 2 * style.cell_padding.y)
        + imgui.get_text_line_height_with_spacing()
        + 2 * style.cell_padding.y
    )
    size = imgui.ImVec2(
        width, min(height, max(space(8) * 4, imgui.get_content_region_avail().y))
    )
    # Optional columns are already left out at narrow widths.
    if not begin_data_table(id, len(columns), _TABLE_FLAGS, size, min_width=0):
        return False
    for label, width in columns:
        flags = (
            imgui.TableColumnFlags_.width_fixed
            if width
            else imgui.TableColumnFlags_.width_stretch
        )
        imgui.table_setup_column(label, flags, width)
    with push_type(TypeStyle.label):
        data_table_headers()
    return True


def _range_width() -> float:
    return min(space(8) * 20, imgui.get_content_region_avail().x)


def _action_width(label: str) -> float:
    return max(button_width(label), space(8) * 2)


def _primary_button(label: str, width: float) -> bool:
    imgui.push_style_color(imgui.Col_.button, color("accent"))
    imgui.push_style_color(imgui.Col_.button_hovered, color("accent.hover"))
    imgui.push_style_color(imgui.Col_.button_active, color("accent.hover"))
    imgui.push_style_color(imgui.Col_.text, color("accent.text"))
    clicked = imgui.button(label, imgui.ImVec2(width, 0))
    imgui.pop_style_color(4)
    return clicked


def _linked_name(label: str, id: str, suffix: str = "") -> bool:
    """Content-sized button so ImGui can fit the table column to its full label."""
    imgui.push_style_var(imgui.StyleVar_.button_text_align, imgui.ImVec2(0, 0.5))
    imgui.push_style_var(imgui.StyleVar_.frame_border_size, 0)
    imgui.push_style_color(imgui.Col_.button, color("bg.surface"))
    width = (
        imgui.calc_text_size(label + suffix).x + 2 * imgui.get_style().frame_padding.x
    )
    available = min(width, max(1.0, imgui.get_content_region_avail().x))
    start = imgui.get_cursor_screen_pos()
    clicked = literal_text_button(
        id, label, imgui.ImVec2(available, 0), suffix=(suffix, color("text.secondary"))
    )
    if available < width:
        imgui.set_item_tooltip(label + suffix)
        imgui.set_cursor_screen_pos(start)
        imgui.dummy(imgui.ImVec2(width, imgui.get_frame_height()))
    imgui.pop_style_color()
    imgui.pop_style_var(2)
    return clicked


def _flags(link: DeviceLinkInfo) -> tuple[tuple[str, str, bool | None], ...]:
    return (
        (
            APP.FLAG_LETTER_COMMUNICATION,
            APP.FLAG_NAME_COMMUNICATION,
            link.communication,
        ),
        (APP.FLAG_LETTER_READ, APP.FLAG_NAME_READ, link.read),
        (APP.FLAG_LETTER_WRITE, APP.FLAG_NAME_WRITE, link.write),
        (APP.FLAG_LETTER_TRANSMIT, APP.FLAG_NAME_TRANSMIT, link.transmit),
        (APP.FLAG_LETTER_UPDATE, APP.FLAG_NAME_UPDATE, link.update),
    )


def _flags_text(link: DeviceLinkInfo) -> str:
    return " ".join(letter for letter, _, active in _flags(link) if active) or "\u2013"


def _visible_link_rows(count: int, height: float) -> Iterator[int]:
    clipper = imgui.ListClipper()
    clipper.begin(count, height)
    while clipper.step():
        yield from range(clipper.display_start, clipper.display_end)


def link_target(
    project: ProjectService, link: DeviceLinkInfo
) -> tuple[Device | None, ComObject | None]:
    device = project.find_device_by_node_id(link.device_id)
    obj = (
        next(
            (obj for obj in device.com_objects if obj.db_id == link.com_object_id),
            None,
        )
        if device is not None
        else None
    )
    return device, obj


def _visible_body_row(height: float) -> internal.ImRect:
    """The current row's visible area below the frozen header and inside the scrollbars."""
    table = internal.get_current_table()
    view = table.inner_clip_rect
    top = table.row_pos_y1
    return internal.ImRect(
        view.min.x,
        max(top, table.bg2_clip_rect_for_draw_cmd.min.y),
        view.max.x,
        min(top + height, view.max.y),
    )


class GroupAddressDetail:
    def __init__(
        self,
        project: ProjectService,
        next_number: Callable[[CreateKind, Row | None], str],
        notify: Callable[[str], None],
        dpt_names: Callable[[], Mapping[str, str]],
        *,
        link_drop: LinkDrop,
        group_reads: GroupValueReads | None = None,
        device_labels: DeviceLabels | None = None,
        latest_value: Callable[[str, str | None], tuple[str, str, float] | None]
        | None = None,
    ) -> None:
        self._project = project
        self._next_number = next_number
        self._notify = notify
        self._dpt_names = dpt_names
        self._link_drop = link_drop
        self._picker = LinkPicker(project, link_drop)
        self._group_reads = group_reads
        self._device_labels = device_labels
        self._latest_value = latest_value
        self._rename_id = f"ga_detail_{id(self)}"
        self._name_scope = 0
        self._focus: tuple[int, RowKey] | None = None
        self._frame = -1
        self._reset()

    def pause(self) -> None:
        """Keep the mounted form while a background edit holds the project lock."""
        self._frame = imgui.get_frame_count()
        if self._field_id:
            internal.keep_alive_id(self._field_id)

    def discard(self) -> None:
        """Release the inline rename when this editor is unmounted."""
        cancel_rename(self._rename_id)

    def _reset(self) -> None:
        self.discard()
        self._field_id = 0
        self._renaming = False
        self._start_name = False
        self._row_rename: RowKey | None = None
        self._selected: RowKey | None = None
        self._edit_address: str | None = None
        self._dpt_draft: str | None = None
        self._dpt_error = ""
        self._description_draft: str | None = None
        self._focus_address = False
        self._focus_new = False
        self._draft: str | None = None
        self._link_object: Assignment | None = None
        self._link_menu: tuple[Assignment, int] | None = None
        self._open_link_menu = False
        self._link_width_stamp: (
            tuple[int, bool, int, float, float, bool, Mapping[str, str]] | None
        ) = None
        self._link_widths: list[float] = []
        self._error = ""
        self._allocation: tuple[int, str] | None = None

    def render(self, shell: ViewHost, row: Row, *, generation: int) -> None:
        frame = imgui.get_frame_count()
        focus = (self._project.generation, row.key)
        if self._focus != focus or self._frame != frame - 1:
            self._reset()
        self._focus, self._frame = focus, frame
        with (
            use_density(Density.COMPACT),
            push_type(TypeStyle.body),
            touch_frame_padding(),
        ):
            imgui.push_id(f"{generation}:{row.key[0]}:{row.key[1]}")
            imgui.push_style_var(
                imgui.StyleVar_.window_padding, imgui.ImVec2(space(4), space(4))
            )
            shown = imgui.begin_child(
                "##ga_detail",
                imgui.ImVec2(0, 0),
                imgui.ChildFlags_.always_use_window_padding,
            )
            imgui.pop_style_var()
            if shown:
                self._name_scope = imgui.get_id("##ga_detail_name")
                form = shell_form(imgui.get_main_viewport().work_size.x / px(1))
                inspector = shell.inspector
                if row.group is None:
                    names = self._dpt_names()
                    self._title(row, dpt_label(row.datapoint_type, names))
                    if self._latest_value is not None and (
                        live := self._latest_value(row.address, row.datapoint_type)
                    ):
                        value, timestamp, _ = live
                        _caption(
                            f"{S.GA_WRITE_VALUE_LABEL}  {value}  {timestamp}".strip()
                        )
                    self._read_value(row, generation)
                    inspector.toggle_button(form)
                    inspector.render(
                        form,
                        lambda: self._links(shell, row, names),
                        lambda: self._properties(shell, row, form, names),
                        sheet_identity=(row.name, row.address),
                    )
                else:
                    self._title(row, self._range_kind(row))
                    inspector.toggle_button(form)
                    inspector.render(
                        form,
                        lambda: self._range_detail(shell, row, generation),
                        lambda: self._properties(shell, row, form, {}),
                        sheet_identity=(row.name, row.address),
                    )
            imgui.end_child()
            imgui.pop_id()
            self._render_link_menu(shell, row)

    def _read_value(self, row: Row, generation: int) -> None:
        reads = self._group_reads
        if reads is None:
            return
        connected = reads.connected()
        label = S.GA_READ_VALUE if row.group is None else S.GA_READ_VALUES
        imgui.begin_disabled(
            not connected or (row.group is not None and row.count == 0)
        )
        clicked = imgui.button(label)
        imgui.end_disabled()
        if clicked:
            if row.group is None:
                reads.read(row.address)
            else:
                reads.schedule(range_ga_texts(row.group), generation=generation)
        if not connected:
            _caption(S.GA_NOT_CONNECTED)

    def _name_input(self, name: str, key: RowKey | None = None) -> RenameResult:
        # A table cell and the narrow layout's standalone input share the detail ID scope.
        internal.push_override_id(self._name_scope)
        imgui.push_id(f"{key[0]}:{key[1]}" if key is not None else "draft")
        result = inline_rename(
            self._rename_id, name, start=self._start_name, creating=key is None
        )
        imgui.pop_id()
        imgui.pop_id()
        self._start_name = False
        return result

    def _rename(self, row: Row) -> None:
        result = self._name_input(row.name, row.key)
        if result.kind is RenameKind.NONE:
            return
        self._renaming = False
        self._row_rename = None
        if result.kind is RenameKind.ERROR:
            self._notify(S.RENAME_EMPTY)
        if result.kind is RenameKind.COMMIT:
            if row.group is None:
                self._project.rename_group_address(row.key[1], result.text)
            else:
                self._project.rename_group_range(row.key[1], result.text)

    def _title(self, row: Row, info: str) -> None:
        imgui.begin_group()
        with push_type(TypeStyle.title), touch_frame_padding():
            if self._renaming:
                self._rename(row)
            else:
                imgui.align_text_to_frame_padding()
                imgui.text_wrapped(
                    row.name or (S.PANEL_GROUP_ADDRESS if row.group is None else info)
                )
                if (imgui.is_item_hovered() and imgui.is_mouse_double_clicked(0)) or (
                    not imgui.get_io().want_text_input and imgui.shortcut(imgui.Key.f2)
                ):
                    self._start_title_rename()
        with push_type(TypeStyle.caption):
            imgui.push_style_color(imgui.Col_.text, color("text.secondary"))
            _mono(row.address)
            if info:
                same_line_if_fits(imgui.calc_text_size(info).x + space(4), space(2))
                imgui.text_wrapped(f"· {info}")
            imgui.pop_style_color()
        imgui.end_group()
        if row.group is None and not self._renaming:
            self._link_drop.address_source(
                row.key[1],
                row.address,
                row.title,
                imgui.DragDropFlags_.source_allow_null_id,
            )
            self._link_drop.address_target(row.key[1])

    def _start_title_rename(self) -> None:
        cancel_rename(self._rename_id)
        self._draft = None
        self._row_rename = None
        self._renaming = self._start_name = True

    def _properties(
        self, shell: ViewHost, row: Row, form: Form, names: Mapping[str, str]
    ) -> None:
        if row.group is None:
            _section(S.GA_ADDRESS)
            if self._edit_address is None:
                if imgui.button(
                    S.GA_DETAIL_CHANGE,
                    imgui.ImVec2(
                        touch_height(_action_width(S.GA_DETAIL_CHANGE)), touch_height(0)
                    ),
                ):
                    self._edit_address = row.address
                    self._focus_address = True
                    self._error = ""
            else:
                self._address_form(row)
            _section(S.GA_DATA_TYPE)
            self._dpt_field(row, names)
        else:
            _section(S.CONFIGURE_DESCRIPTION)
            description = row.group.description
            value = (
                description
                if self._description_draft is None
                else self._description_draft
            )
            _, edited = imgui.input_text_multiline(
                "##range_description",
                value,
                imgui.ImVec2(-1, touch_height(space(8) * 2)),
            )
            if imgui.is_item_active():
                self._field_id = imgui.get_item_id()
            if imgui.is_item_deactivated_after_edit() and edited != description:
                self._project.set_element_description("group_range", row.key[1], edited)
            self._description_draft = edited if imgui.is_item_active() else None
        label = f"{S.GA_TREE_RENAME} (F2)"
        if imgui.button(
            f"{label}###rename_detail",
            imgui.ImVec2(touch_height(_action_width(label)), touch_height(0)),
        ):
            if form != "wide":
                shell.inspector.show(form, False)
            self._start_title_rename()

    def _dpt_field(self, row: Row, names: Mapping[str, str]) -> None:
        token = row.datapoint_type or ""
        imgui.set_next_item_width(-1)
        if names:
            changed, chosen = dpt_combo(
                "inspector_dpt",
                token,
                names,
                S.ML_FILTER_HINT,
                option_height=touch_height(0),
            )
        else:
            value = token if self._dpt_draft is None else self._dpt_draft
            _, chosen = imgui.input_text("##inspector_dpt", value)
            if imgui.is_item_active():
                self._field_id = imgui.get_item_id()
            changed = imgui.is_item_deactivated_after_edit()
            self._dpt_draft = chosen if imgui.is_item_active() else None
        if changed and chosen != token:
            self._dpt_error = self._project.set_element_dpt(row.key[1], chosen) or ""
        if self._dpt_error:
            _caption(self._dpt_error, error=True)

    def _address_form(self, row: Row) -> None:
        assert self._edit_address is not None
        imgui.text_unformatted(S.GA_DETAIL_NEW_ADDRESS)
        if self._focus_address:
            imgui.set_keyboard_focus_here()
            self._focus_address = False
        with push_type(TypeStyle.mono):
            imgui.set_next_item_width(
                min(space(8) * 5, imgui.get_content_region_avail().x)
            )
            changed, self._edit_address = imgui.input_text(
                "##new_group_address",
                self._edit_address,
                imgui.InputTextFlags_.auto_select_all,
            )
            if imgui.is_item_active():
                self._field_id = imgui.get_item_id()
        if changed:
            self._error = ""
        address = self._edit_address.strip()
        check = validate(self._project, row.key[1], address)
        valid = check.code == "ok" and address != row.address
        message = (
            S.GA_DETAIL_CURRENT_ADDRESS if address == row.address else check.message
        )
        _caption(self._error or message, error=bool(self._error) or check.code != "ok")
        label = (
            S.GA_DETAIL_CREATE_MIDDLE.format(address=address.rsplit("/", 1)[0])
            if check.creates_range
            else S.GA_DETAIL_APPLY
        )
        cancel = imgui.button(
            S.BTN_CANCEL, imgui.ImVec2(_action_width(S.BTN_CANCEL), 0)
        ) or imgui.is_key_pressed(imgui.Key.escape, False)
        width = _action_width(label)
        same_line_if_fits(width, space(2))
        available = imgui.get_content_region_avail().x
        if width > available:
            # The translated move action can take more space than the editor has.
            lines: list[str] = []
            for word in label.split():
                if lines and button_width(f"{lines[-1]} {word}") <= available:
                    lines[-1] += f" {word}"
                else:
                    lines.append(word)
            label = "\n".join(lines)
            width = min(_action_width(label), available)
        imgui.begin_disabled(not valid)
        apply = _primary_button(f"{label}###apply_address", width)
        imgui.end_disabled()
        try:
            done = cancel or (
                apply and self._project.set_group_address_address(row.key[1], address)
            )
        except GroupAddressSecurityError as exc:
            self._error = str(exc)
            return
        if done:
            self._edit_address = None
        elif apply:
            self._error = S.GA_RENUMBER_FAILED

    def _links(self, shell: ViewHost, row: Row, names: Mapping[str, str]) -> None:
        ga_id = row.key[1]
        assignments = {
            link.com_object_id: link
            for link in self._project.get_assignments_for_ga(ga_id)
        }
        links = [
            link
            for link in self._project.device_links()
            if link.group_address_id == ga_id
        ]
        _section(f"{S.GA_DETAIL_LINKS} ({len(links)})")
        self._picker.render(ga_id, row.title, row.datapoint_type, names)
        title = f"{S.ML_COL_OBJECT}{_LINK}"
        if not links:
            _caption(S.GA_DETAIL_NO_LINKS)
        elif (
            chosen := self._link_table(shell, ga_id, links, assignments, names)
        ) is not None:
            self._link_object = chosen
            imgui.open_popup(title)
        with use_density(Density.COMFORTABLE), touch_frame_padding():
            if begin_dialog(title, width=480):
                selected = self._link_object
                link = None
                if (
                    selected is not None
                    and (current := assignments.get(selected.com_object_id)) is not None
                    and current.id == selected.id
                ):
                    link = next(
                        (
                            link
                            for link in links
                            if link.com_object_id == selected.com_object_id
                        ),
                        None,
                    )
                if (
                    link is None
                    or selected is None
                    or self._link_detail(shell, link, selected, names)
                ):
                    imgui.close_current_popup()
                    self._link_object = None
                end_dialog()

    def _link_table(
        self,
        shell: ViewHost,
        ga_id: int,
        links: Sequence[DeviceLinkInfo],
        assignments: Mapping[int, Assignment],
        names: Mapping[str, str],
    ) -> Assignment | None:
        columns = [S.GA_COL_DEVICE, S.GA_COL_OBJECT]
        width = imgui.get_content_region_avail().x
        wide = width >= space(8) * 16
        if wide:
            columns += [S.GA_DATA_TYPE, S.GA_DETAIL_FLAGS]
        # A stable table ID shares widths between addresses and persists in the ImGui settings.
        internal.push_override_id(internal.im_hash_str("shell_linked_group_objects"))
        row_height = imgui.get_frame_height() + 2 * imgui.get_style().cell_padding.y
        height = min(
            (len(links) + 2) * row_height,
            max(4 * row_height, imgui.get_content_region_avail().y),
        )
        shown = begin_data_table(
            "##linked_group_objects" if wide else "##linked_group_objects_narrow",
            len(columns) + 1,
            imgui.TableFlags_.borders_inner_h
            | imgui.TableFlags_.borders_inner_v
            | imgui.TableFlags_.resizable
            | imgui.TableFlags_.sizing_fixed_fit
            | imgui.TableFlags_.scroll_x
            | imgui.TableFlags_.scroll_y,
            imgui.ImVec2(0, height),
            min_width=0,
        )
        if not shown:
            imgui.pop_id()
            return None
        side = imgui.get_frame_height()
        imgui.table_setup_column(
            "",
            imgui.TableColumnFlags_.width_fixed | imgui.TableColumnFlags_.no_resize,
            side,
        )
        imgui.table_setup_scroll_freeze(1, 1)
        # A long product description must not push the object out of reach.
        name_room = (
            width - side - (len(columns) + 1) * 2 * imgui.get_style().cell_padding.x
        )
        for index, label in enumerate(columns):
            initial = 0.0
            if index < 2:
                initial = max(
                    imgui.calc_text_size(label).x, name_room * (0.38 if wide else 0.5)
                )
            imgui.table_setup_column(
                label, imgui.TableColumnFlags_.width_fixed, initial
            )
        with push_type(TypeStyle.label):
            data_table_headers()
        imgui.push_id(f"{self._rename_id}:{self._project.generation}:{ga_id}")
        widths = self._linked_column_widths(links, names, wide=wide)
        chosen = None
        unlink = None
        for index in _visible_link_rows(len(links), row_height):
            link = links[index]
            assignment = assignments.get(link.com_object_id)
            device, obj = link_target(self._project, link)
            imgui.push_id(
                assignment.id if assignment else f"object:{link.com_object_id}"
            )
            imgui.table_next_row()
            # Feed the widest labels to ImGui's auto-fit calculation without
            # submitting any of the widgets in the clipped rows.
            for column, measured in enumerate(widths, start=1):
                if imgui.table_set_column_index(column):
                    start = imgui.get_cursor_screen_pos()
                    imgui.dummy(imgui.ImVec2(measured, 0))
                    imgui.set_cursor_screen_pos(start)
            widths = []
            imgui.table_set_column_index(0)
            imgui.begin_disabled(assignment is None)
            if x_button(f"unlink_{link.com_object_id}", imgui.ImVec2(side, side)):
                unlink = assignment
            imgui.end_disabled()
            imgui.set_item_tooltip(S.SPACES_UNASSIGN)
            imgui.table_set_column_index(1)
            if device is not None:
                label = self._device_label(device)
                if _linked_name(
                    label.main, f"linked_device_{link.com_object_id}", label.suffix
                ):
                    self._open_device(shell, link.device_id)
            else:
                imgui.align_text_to_frame_padding()
                imgui.text_unformatted("\u2013")
            imgui.table_set_column_index(2)
            label = numbered_object_name(obj) if obj else S.ML_COL_OBJECT
            if _linked_name(label, f"linked_object_{link.com_object_id}"):
                chosen = assignment
            if wide:
                imgui.table_set_column_index(3)
                imgui.align_text_to_frame_padding()
                text_clipped_tooltip(
                    dpt_label(obj.dpt.token, names) if obj else "\u2013"
                )
                imgui.table_set_column_index(4)
                imgui.align_text_to_frame_padding()
                imgui.text_unformatted(_flags_text(link))
            if (
                assignment is not None
                and imgui.is_mouse_released(imgui.MouseButton_.right)
                and imgui.is_window_hovered()
            ):
                area = _visible_body_row(row_height)
                if area.contains(imgui.get_mouse_pos()):
                    self._link_menu = (assignment, link.device_id)
                    self._open_link_menu = True
            imgui.pop_id()
        imgui.pop_id()
        imgui.end_table()
        imgui.pop_id()
        if unlink is not None:
            self._unlink(unlink)
        return chosen

    @property
    def _description_first(self) -> bool:
        return self._device_labels is None or self._device_labels.description_first

    def _device_label(self, device: Device) -> DeviceLabel:
        return device_label_for(
            device,
            description_first=self._description_first,
            address=(
                device.individual_address
                or self._project.parked_address(device.node_id)
            ),
        )

    def _linked_column_widths(
        self, links: Sequence[DeviceLinkInfo], names: Mapping[str, str], *, wide: bool
    ) -> list[float]:
        padding = 2 * imgui.get_style().frame_padding.x
        stamp = (
            self._project.revision,
            self._description_first,
            imgui.get_font().font_id,
            imgui.get_font_size(),
            padding,
            wide,
            names,
        )
        if self._link_width_stamp != stamp:
            widths = [0.0] * (4 if wide else 2)
            for link in links:
                device, obj = link_target(self._project, link)
                device_text = self._device_label(device).title if device else "\u2013"
                object_text = numbered_object_name(obj) if obj else S.ML_COL_OBJECT
                cells = [
                    imgui.calc_text_size(device_text).x + (padding if device else 0),
                    imgui.calc_text_size(object_text).x + padding,
                ]
                if wide:
                    dpt = dpt_label(obj.dpt.token, names) if obj else "\u2013"
                    cells.extend(
                        (
                            imgui.calc_text_size(dpt).x,
                            imgui.calc_text_size(_flags_text(link)).x,
                        )
                    )
                widths = [max(old, new) for old, new in zip(widths, cells, strict=True)]
            self._link_width_stamp, self._link_widths = stamp, widths
        return self._link_widths

    def _render_link_menu(self, shell: ViewHost, row: Row) -> None:
        # The pane owns the popup. Scrolling or submitting a different table cannot
        # change which assignment its actions use.
        if self._open_link_menu:
            imgui.open_popup(_LINK_MENU)
            self._open_link_menu = False
        if not imgui.begin_popup(_LINK_MENU):
            self._link_menu = None
            return
        target = self._link_menu
        if (
            target is None
            or row.key != ("ga", target[0].group_address_id)
            or not self._has_assignment(target[0])
        ):
            imgui.close_current_popup()
        else:
            assignment, device_id = target
            if imgui.menu_item(S.SPACES_UNASSIGN, "", False)[0]:
                self._unlink(assignment)
            if imgui.menu_item(
                S.GA_LINK_OPEN_DEVICE,
                "",
                False,
                self._project.find_device_by_node_id(device_id) is not None,
            )[0]:
                self._open_device(shell, device_id)
        imgui.end_popup()

    def _open_device(self, shell: ViewHost, device_id: int) -> None:
        shell.host.select("device", str(device_id))
        self._project.focus_editor()

    def _has_assignment(self, assignment: Assignment) -> bool:
        return any(
            link.id == assignment.id and link.com_object_id == assignment.com_object_id
            for link in self._project.get_assignments_for_ga(
                assignment.group_address_id
            )
        )

    def _unlink(self, assignment: Assignment) -> None:
        if self._has_assignment(assignment):
            self._project.unlink_com_object_from_ga(
                assignment.id, assignment.com_object_id
            )

    def _link_detail(
        self,
        shell: ViewHost,
        link: DeviceLinkInfo,
        assignment: Assignment,
        names: Mapping[str, str],
    ) -> bool:
        device, obj = link_target(self._project, link)
        with push_type(TypeStyle.body_strong):
            imgui.text_wrapped(
                numbered_object_name(obj) if obj is not None else S.CONFIGURE_IP_UNKNOWN
            )
        _section(S.GA_COL_DEVICE)
        imgui.text_wrapped(
            device_label(device) if device is not None else S.CONFIGURE_IP_UNKNOWN
        )
        _caption(WIDGETS.GA_SENDING if link.is_sending else WIDGETS.GA_RECEIVING)
        _section(S.GA_DATA_TYPE)
        datatype = dpt_label(obj.dpt.token, names) if obj is not None else ""
        imgui.text_wrapped(datatype or S.CONFIGURE_IP_UNKNOWN)
        _section(S.GA_DETAIL_FLAGS)
        for _, label, active in _flags(link):
            status = (
                S.CONFIGURE_IP_UNKNOWN
                if active is None
                else WIDGETS.PARAM_ON
                if active
                else WIDGETS.PARAM_OFF
            )
            imgui.text_wrapped(f"{label} · {status}")
        if device is not None and imgui.button(S.GA_LINK_OPEN_DEVICE):
            self._open_device(shell, link.device_id)
            return True
        if imgui.button(S.SPACES_UNASSIGN):
            self._unlink(assignment)
            return True
        return dialog_buttons(S.BTN_CLOSE) == 0

    def _range_kind(self, row: Row) -> str:
        if self._project.group_address_style is GroupAddressStyle.FREE:
            return S.PANEL_GROUP_RANGE
        return S.PANEL_MAIN_GROUP if row.parent is None else S.PANEL_MIDDLE_GROUP

    def _range_detail(self, shell: ViewHost, row: Row, generation: int) -> None:
        style = self._project.group_address_style
        free = style is GroupAddressStyle.FREE
        middle_children = row.parent is None and style is GroupAddressStyle.THREE_LEVEL
        imgui.dummy(imgui.ImVec2(0, space(2)))
        self._summary(row, style, middle_children)
        ranges = [child for child in row.children if child.group is not None]
        if free and ranges:
            _section(f"{S.GA_DETAIL_GROUP_RANGES} ({len(ranges)})")
            self._children(shell, row, ranges, group_rows=True, draft=None)
        children = (
            ranges
            if middle_children
            else [child for child in row.children if child.group is None]
        )
        self._quick_create(shell, row, children, middle_children)
        self._read_value(row, generation)

    def _summary(self, row: Row, style: GroupAddressStyle, middle: bool) -> None:
        assert row.group is not None
        groups = row.range_count
        count = S.GA_DETAIL_ADDRESS_COUNT(row.count).format(count=row.count)
        if middle or groups:
            group_count = (
                S.GA_DETAIL_MIDDLE_COUNT if middle else S.GA_DETAIL_RANGE_COUNT
            )
            count = f"{group_count(groups).format(count=groups)} · {count}"
        imgui.push_style_color(imgui.Col_.child_bg, color("bg.inset"))
        imgui.push_style_var(
            imgui.StyleVar_.window_padding, imgui.ImVec2(space(4), space(3))
        )
        imgui.push_style_var(imgui.StyleVar_.child_rounding, space(2))
        shown = imgui.begin_child(
            "##summary",
            imgui.ImVec2(_range_width(), 0),
            imgui.ChildFlags_.auto_resize_y
            | imgui.ChildFlags_.always_use_window_padding,
        )
        imgui.pop_style_var(2)
        imgui.pop_style_color()
        delete = False
        if shown:
            with push_type(TypeStyle.label):
                imgui.text_unformatted(S.GA_DETAIL_RANGE)
            _mono(
                f"{format_ga(row.group.range_start, style)} \u2013 {format_ga(row.group.range_end, style)}"
            )
            with push_type(TypeStyle.label):
                imgui.text_unformatted(S.GA_DETAIL_CONTAINS)
            imgui.text_wrapped(count)
            imgui.separator()
            label = S.GA_TREE_DELETE
            width = _action_width(label)
            imgui.set_cursor_pos_x(
                imgui.get_cursor_pos_x()
                + max(0, imgui.get_content_region_avail().x - width)
            )
            imgui.push_style_color(imgui.Col_.text, color("status.error.text"))
            delete = imgui.button(label, imgui.ImVec2(width, 0))
            imgui.pop_style_color()
        imgui.end_child()

        if delete:
            imgui.open_popup(f"{S.CONTEXT_DELETE}{_DELETE}")
        with use_density(Density.COMFORTABLE), touch_frame_padding():
            if begin_dialog(f"{S.CONTEXT_DELETE}{_DELETE}", width=480):
                imgui.text_wrapped(row.title)
                imgui.text_wrapped(S.GA_DETAIL_DELETE_CASCADE)
                imgui.text_wrapped(count)
                imgui.text_wrapped(
                    S.GA_DETAIL_LINK_COUNT(row.link_count).format(count=row.link_count)
                )
                _caption(S.GA_DETAIL_UNDO_DELETE)
                # Require an explicit choice, even if Enter is still down from opening.
                imgui.separator()
                answer = None
                if imgui.button(S.CONTEXT_DELETE):
                    answer = 0
                same_line_if_fits(button_width(S.BTN_CANCEL), space(2))
                if imgui.button(S.BTN_CANCEL) or imgui.is_key_pressed(
                    imgui.Key.escape, False
                ):
                    answer = 1
                imgui.set_item_default_focus()
                if answer is not None:
                    imgui.close_current_popup()
                    if answer == 0:
                        self._project.remove_group_range(row.key[1])
                end_dialog()

    def _number(self, row: Row, middle: bool) -> str:
        revision = self._project.revision
        if self._allocation is None or self._allocation[0] != revision:
            number = self._next_number("middle" if middle else "address", row)
            self._allocation = (
                revision,
                f"{row.address}/{number}" if middle and number else number,
            )
        return self._allocation[1]

    def _quick_create(
        self, shell: ViewHost, row: Row, children: list[Row], middle: bool
    ) -> None:
        title = S.GA_DETAIL_MIDDLE_GROUPS if middle else S.PANEL_GROUP_ADDRESSES
        left = imgui.get_cursor_pos_x()
        room = _range_width()
        _section(f"{title} ({len(children)})")
        label = f"+ {S.GA_DETAIL_ADD_MIDDLE if middle else S.GA_DETAIL_ADD_ADDRESS}"
        width = _action_width(label)
        if imgui.get_item_rect_size().x + width + space(3) <= room:
            imgui.same_line()
            imgui.set_cursor_pos_x(left + room - width)
        number = self._number(row, middle)
        imgui.begin_disabled(not number or self._draft is not None)
        new = (
            _primary_button(label, width)
            if not children and number and self._draft is None
            else imgui.button(label, imgui.ImVec2(width, 0))
        )
        if new:
            cancel_rename(self._rename_id)
            self._renaming = False
            self._row_rename = None
            self._draft = number
            self._start_name = True
            self._error = ""
        imgui.end_disabled()
        if self._focus_new:
            self._focus_new = False
            window = internal.get_current_window()
            internal.focus_window(window)
            internal.set_focus_id(imgui.get_item_id(), window)
        if not number:
            _caption(S.GA_DETAIL_FULL_MIDDLE if middle else S.GA_DETAIL_FULL_ADDRESS)
        if self._error:
            _caption(self._error, error=True)
        if not children and self._draft is None:
            _caption(S.GA_DETAIL_EMPTY_MIDDLE if middle else S.GA_DETAIL_EMPTY_ADDRESS)
            return
        self._children(shell, row, children, group_rows=middle, draft=self._draft)

    def _children(
        self,
        shell: ViewHost,
        row: Row,
        children: list[Row],
        *,
        group_rows: bool,
        draft: str | None,
    ) -> None:
        names = self._dpt_names()
        width = _range_width()
        stacked_editor = width < space(8) * 13
        if stacked_editor:
            if draft is not None:
                self._draft_row(row, draft, group_rows, None)
                draft = None
            elif self._row_rename is not None:
                child = next(
                    (child for child in children if child.key == self._row_rename), None
                )
                if child is not None:
                    _mono(child.address)
                    self._rename(child)
            if not children:
                return
        columns = [(S.GA_ADDRESS, space(8) * 2), (S.CONFIGURE_NAME, 0.0)]
        wide = width >= space(8) * 16
        if group_rows:
            if wide:
                columns += [(S.PANEL_GROUP_ADDRESSES, space(8) * 4)]
        else:
            if wide:
                columns += [(S.GA_DATA_TYPE, space(8) * 4)]
            link_width = max(space(8) * 2, imgui.calc_text_size(S.GA_DETAIL_LINKED).x)
            if width >= space(8) * 8 + link_width:
                columns += [(S.GA_DETAIL_LINKED, link_width)]
        columns.append(("", touch_height(24)))
        cells: list[Row | None] = list(children)
        draft_index: int | None = None
        if draft is not None:
            style = self._project.group_address_style
            # Middle numbers share their parent. All other addresses sort by their raw value.
            value = (
                int(draft.rsplit("/", 1)[-1]) if group_rows else parse_ga(draft, style)
            )
            draft_index = next(
                (
                    i
                    for i, child in enumerate(children)
                    if value
                    < (
                        int(child.address.rsplit("/", 1)[-1])
                        if group_rows
                        else parse_ga(child.address, style)
                    )
                ),
                len(children),
            )
            cells.insert(draft_index, None)
        if not _table(
            "##child_ranges" if group_rows else "##child_addresses",
            columns,
            len(cells),
            width,
        ):
            return
        clipper = imgui.ListClipper()
        clipper.begin(len(cells))
        if draft_index is not None:
            clipper.include_item_by_index(draft_index)
        while clipper.step():
            for index in range(clipper.display_start, clipper.display_end):
                child = cells[index]
                imgui.push_id(child.key[1] if child is not None else "draft")
                imgui.table_next_row()
                if child is None:
                    assert draft is not None
                    self._draft_row(row, draft, group_rows, len(columns) - 1)
                else:
                    self._child(
                        shell,
                        child,
                        names,
                        len(columns) - 1,
                        wide,
                        inline_editor=not stacked_editor,
                    )
                imgui.pop_id()
        imgui.end_table()

    def _draft_row(
        self, row: Row, number: str, middle: bool, last_column: int | None
    ) -> None:
        if last_column is not None:
            imgui.table_set_column_index(0)
            imgui.align_text_to_frame_padding()
        _mono(number)
        if self._start_name:
            imgui.set_scroll_here_y()
        if last_column is not None:
            imgui.table_set_column_index(1)
        default = S.GA_DEFAULT_MIDDLE_GROUP if middle else S.GA_DEFAULT_GROUP_ADDRESS
        result = self._name_input(default)
        if last_column is not None:
            imgui.table_set_column_index(last_column)
        cancel = imgui.button(
            f"{_CANCEL}###discard_child", imgui.ImVec2(touch_height(24), 0)
        )
        if result.kind is RenameKind.NONE and not cancel:
            return
        cancel_rename(self._rename_id)
        self._draft = None
        self._focus_new = True
        if cancel or result.kind is RenameKind.CANCEL:
            return
        if result.kind is RenameKind.ERROR:
            self._error = S.RENAME_EMPTY
            return
        parent = row.key[1]
        created = (
            self._project.create_group_range(parent, result.text)
            if middle and self._number(row, True) == number
            else create_address(self._project, parent, result.text, number)
            if not middle
            else None
        )
        if created is None:
            self._error = S.GA_DETAIL_CREATE_FAILED
        else:
            self._selected = ("garange" if middle else "ga", int(created))

    def _child(
        self,
        shell: ViewHost,
        child: Row,
        names: Mapping[str, str],
        last_column: int,
        wide: bool,
        *,
        inline_editor: bool,
    ) -> None:
        selected = child.key == self._selected
        imgui.table_set_column_index(0)
        flags = imgui.SelectableFlags_.allow_overlap
        with push_type(TypeStyle.mono):
            imgui.push_style_var(
                imgui.StyleVar_.selectable_text_align, imgui.ImVec2(0, 0.5)
            )
            clicked = row_selectable(
                child.address,
                selected,
                flags,
                imgui.ImVec2(0, imgui.get_frame_height()),
            )[0]
            imgui.pop_style_var()
        item_id = imgui.get_item_id()
        area = _visible_body_row(
            imgui.get_frame_height() + 2 * imgui.get_style().cell_padding.y
        )
        over_body = area.contains(imgui.get_mouse_pos())
        context = (
            imgui.is_item_hovered(imgui.HoveredFlags_.allow_when_overlapped_by_item)
            and over_body
            and imgui.is_mouse_released(imgui.MouseButton_.right)
        )
        focused = imgui.is_item_focused()
        rename = focused and imgui.is_key_pressed(imgui.Key.f2, False)
        pin_child = focused and (
            imgui.is_key_pressed(imgui.Key.enter, False)
            or imgui.is_key_pressed(imgui.Key.keypad_enter, False)
        )
        open_child = pin_child
        if clicked:
            self._selected = child.key
        if child.group is None and child.key != self._row_rename:
            self._link_drop.address_source(child.key[1], child.address, child.title)
        if over_body:
            self._link_drop.address_target(
                child.key[1]
                if child.group is None and child.key != self._row_rename
                else None,
                area=(area, item_id),
            )
        imgui.table_set_column_index(1)
        if inline_editor and child.key == self._row_rename:
            self._rename(child)
        else:
            imgui.align_text_to_frame_padding()
            shown = fit_text(child.name, imgui.get_content_region_avail().x)
            imgui.text_unformatted(shown)
            if shown != child.name:
                imgui.set_item_tooltip(child.name)
            rename |= imgui.is_item_hovered(
                imgui.HoveredFlags_.allow_when_overlapped_by_item
            ) and imgui.is_mouse_double_clicked(0)
        if wide or last_column > 2:
            imgui.table_set_column_index(2)
            imgui.align_text_to_frame_padding()
            if child.group is not None:
                imgui.text_unformatted(str(child.count))
            else:
                if wide:
                    text_clipped_tooltip(dpt_label(child.datapoint_type, names))
                if last_column > (3 if wide else 2):
                    imgui.table_set_column_index(last_column - 1)
                    imgui.align_text_to_frame_padding()
                    imgui.text_unformatted(
                        str(child.link_count) if child.link_count else "\u2013"
                    )
        imgui.table_set_column_index(last_column)
        open_child |= imgui.button(
            f"{_NEXT}###open_child", imgui.ImVec2(touch_height(24), 0)
        )
        if imgui.is_item_hovered():
            imgui.set_tooltip(APP.WEB_OPEN)
        if context or (
            imgui.is_item_hovered()
            and over_body
            and imgui.is_mouse_released(imgui.MouseButton_.right)
        ):
            imgui.open_popup("##child_actions")
        if imgui.begin_popup("##child_actions"):
            spacing = imgui.get_style().item_spacing
            imgui.push_style_var(
                imgui.StyleVar_.item_spacing,
                imgui.ImVec2(
                    spacing.x,
                    max(spacing.y, touch_height(0) - imgui.get_text_line_height()),
                ),
            )
            open_child |= imgui.menu_item(APP.WEB_OPEN, "", False)[0]
            rename |= imgui.menu_item(S.GA_TREE_RENAME, "", False)[0]
            imgui.pop_style_var()
            imgui.end_popup()
        if rename:
            cancel_rename(self._rename_id)
            self._renaming = False
            self._draft = None
            self._row_rename = self._selected = child.key
            self._start_name = True
        if open_child:
            shell.open_object(
                child.key[0], str(child.key[1]), child.title, pin=pin_child
            )
