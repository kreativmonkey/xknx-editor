"""Create, renumber and delete from the native Group Addresses tree."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from editor_gui.widgets.dialog import begin_dialog, dialog_buttons, end_dialog
from editor_shell.views_ga.editing import create_address, validate
from editor_shell.views_ga.strings import S
from editor_shell.widgets.tokens import color
from imgui_bundle import imgui

from xknxeditor.proj import GroupAddressSecurityError
from xknxeditor.proj.core.addressing import GroupAddressStyle, format_ga, parse_ga

if TYPE_CHECKING:
    from editor_shell.views_ga.model import CreateKind, Row, RowKey, TreeRows

    from xknxeditor.app.plugins.project.service import ProjectService


@dataclass
class Creation:
    kind: CreateKind
    parent: RowKey | None
    name: str
    number: str
    last: str = ""


class TreeDialogs:
    def __init__(self, project: ProjectService, rows: TreeRows) -> None:
        self._project = project
        self._rows = rows
        self.reset()

    def reset(self) -> None:
        self._open: str | None = None
        self._new: Creation | None = None
        self._target: RowKey | None = None
        self._address = ""
        self._error = ""

    @staticmethod
    def label(kind: CreateKind) -> str:
        return {
            "main": S.PANEL_MAIN_GROUP,
            "middle": S.PANEL_MIDDLE_GROUP,
            "range": S.PANEL_GROUP_RANGE,
            "address": S.PANEL_GROUP_ADDRESS,
        }[kind]

    def holds_addresses(self, row: Row) -> bool:
        match self._rows.style:
            case GroupAddressStyle.FREE:
                return row.group is not None
            case GroupAddressStyle.TWO_LEVEL:
                return row.group is not None and row.depth == 0
            case GroupAddressStyle.THREE_LEVEL:
                return row.group is not None and row.depth == 1

    def parent_for(self, kind: CreateKind, row: Row | None) -> Row | None:
        group = row if row is None or row.group is not None else row.parent
        if kind == "main":
            return None
        if kind == "range":
            return group
        if kind == "middle":
            while group is not None and group.parent is not None:
                group = group.parent
            return group or next(iter(self._rows.roots), None)
        if group is not None:
            if self.holds_addresses(group):
                return group
            if child := next(
                (c for c in group.children if self.holds_addresses(c)), None
            ):
                return child
        return next(
            (r for r in self._rows.by_key.values() if self.holds_addresses(r)), None
        )

    def _group_numbers(self, parent: Row | None) -> tuple[int, set[int]]:
        if parent is None:
            return 31, {int(row.address) for row in self._rows.roots}
        return 7, {
            int(row.address.rsplit("/", 1)[-1])
            for row in parent.children
            if row.group is not None
        }

    def _free_span(self, parent: Row | None) -> tuple[int, int]:
        group = parent.group if parent is not None else None
        low, high = (
            (group.range_start, group.range_end) if group is not None else (1, 65535)
        )
        return low, high

    def _next_span(self, parent: Row | None) -> tuple[int, int]:
        low, high = self._free_span(parent)
        siblings = self._rows.roots if parent is None else parent.children
        size = min(1024, max(1, (high - low + 1) // 4))
        for row in siblings:
            if row.group is None:
                continue
            if row.group.range_start > low:
                return low, min(row.group.range_start - 1, low + size - 1)
            low = max(low, row.group.range_end + 1)
        return low, min(high, low + size - 1)

    def next_number(self, kind: CreateKind, parent: Row | None) -> str:
        if kind == "address":
            address = (
                next(
                    (
                        text
                        for i in range(
                            max(1, parent.group.range_start), parent.group.range_end + 1
                        )
                        if (text := format_ga(i, self._rows.style))
                        not in self._rows.used
                    ),
                    None,
                )
                if parent is not None and parent.group is not None
                else self._project.next_free_group_address()
                if self._rows.style is GroupAddressStyle.FREE
                else None
            )
            return address or ""
        if kind == "middle" and parent is None:
            return ""
        limit, used = self._group_numbers(parent)
        number = next((i for i in range(limit + 1) if i not in used), None)
        return str(number) if number is not None else ""

    def available(self, kind: CreateKind, parent: Row | None) -> bool:
        if kind == "range":
            low, high = self._next_span(parent)
            return low <= high
        return bool(self.next_number(kind, parent))

    def create(self, kind: CreateKind, parent: Row | None) -> None:
        number = last = ""
        if kind == "range":
            start, end = self._next_span(parent)
            number, last = str(start), str(end)
        else:
            number = self.next_number(kind, parent)
        self._new = Creation(
            kind, parent.key if parent is not None else None, "", number, last
        )
        self._error = ""
        self._open = "create"

    def change_address(self, row: Row) -> None:
        self._target = row.key
        self._address = row.address
        self._error = ""
        self._open = "change"

    def delete(self, row: Row) -> None:
        self._target = row.key
        self._open = "delete"

    def render(self) -> RowKey | None:
        new = self._new
        create_title = (
            f"{self.label(new.kind)}###ga_create" if new is not None else "###ga_create"
        )
        change_title = (
            f"{S.GA_TREE_CHANGE_ADDRESS.removesuffix('…')}###ga_change_address"
        )
        delete_title = f"{S.CONTEXT_DELETE}###ga_delete"
        if self._open is not None:
            imgui.open_popup(
                {
                    "create": create_title,
                    "change": change_title,
                    "delete": delete_title,
                }[self._open]
            )
            self._open = None
        created = None
        if new is not None and begin_dialog(create_title, width=480):
            created = self._render_create(new)
            end_dialog()
        if self._target is None:
            return created
        row = self._rows.by_key.get(self._target)
        if begin_dialog(change_title, width=480):
            if row is not None:
                self._render_change(row)
            else:
                imgui.close_current_popup()
            end_dialog()
        if begin_dialog(delete_title, width=480):
            if row is not None:
                self._render_delete(row)
            else:
                imgui.close_current_popup()
            end_dialog()
        return created

    def _check(self, new: Creation, parent: Row | None) -> tuple[str, str]:
        group = parent.group if parent is not None else None
        text = new.number.strip()
        if new.kind == "address":
            style = self._rows.style
            try:
                value = parse_ga(text, style)
            except (ValueError, IndexError):
                return "", S.GA_CHECK_FORMAT
            low, high = self._free_span(parent)
            if not max(low, 1) <= value <= high or (
                style is not GroupAddressStyle.FREE and group is None
            ):
                return "", S.GA_CHECK_OUT_OF_RANGE
            if format_ga(value, style) != text:
                return "", S.GA_CHECK_FORMAT
            if text in self._rows.used:
                return "", S.GA_CHECK_IN_USE
            return text, ""
        try:
            value = int(text)
            end = int(new.last) if new.kind == "range" else value
        except ValueError:
            return "", S.GA_CHECK_FORMAT
        if new.kind == "range":
            low, high = self._free_span(parent)
            siblings = self._rows.roots if parent is None else parent.children
            if not low <= value <= end <= high:
                return "", S.GA_CHECK_OUT_OF_RANGE
            if any(
                r.group is not None
                and not (end < r.group.range_start or value > r.group.range_end)
                for r in siblings
            ):
                return "", S.GROUP_MOVE_NO_ROOM
            return f"{value}-{end}", ""
        if new.kind == "middle" and group is None:
            return "", S.GA_CHECK_NO_MAIN_GROUP
        limit, used = self._group_numbers(parent)
        if not 0 <= value <= limit:
            return "", S.GA_CHECK_OUT_OF_RANGE
        if value in used:
            return "", S.GA_CHECK_IN_USE
        return f"{parent.address}/{value}" if parent is not None else str(value), ""

    def _render_create(self, new: Creation) -> RowKey | None:
        parent = self._rows.by_key.get(new.parent) if new.parent is not None else None
        if new.parent is not None and parent is None:
            imgui.close_current_popup()
            return None
        if parent is not None:
            imgui.text_unformatted(parent.title)
        if imgui.is_window_appearing():
            imgui.set_keyboard_focus_here()
        new.name = _input(S.PROJECT_INFO_NAME, "name", new.name)
        label = (
            S.GA_ADDRESS
            if new.kind == "address"
            else S.ML_START_ADDRESS
            if new.kind == "range"
            else S.SPACE_NUMBER
        )
        new.number = _input(label, "number", new.number)
        if new.kind == "range":
            new.last = _input(S.GA_TREE_LAST, "last", new.last)
        address, issue = self._check(new, parent)
        if error := issue or self._error:
            imgui.push_style_color(imgui.Col_.text, color("status.error.text"))
            imgui.text_wrapped(error)
            imgui.pop_style_color()
        name = new.name.strip()
        action = (
            S.GA_TREE_CREATE.format(address=address)
            if address
            else S.SPACES_SPACE_CREATE
        )
        clicked = dialog_buttons(
            action, S.BTN_CANCEL, enabled=(bool(address and name), True)
        )
        if clicked == 1:
            imgui.close_current_popup()
        if clicked != 0:
            return None
        try:
            created = self._create(new, parent, name, address)
        except (KeyError, ValueError):
            created = None
        if created is None:
            self._error = S.GA_RENUMBER_FAILED
        else:
            imgui.close_current_popup()
        return created

    def _create(
        self, new: Creation, parent: Row | None, name: str, address: str
    ) -> RowKey | None:
        project = self._project
        parent_id = parent.key[1] if parent is not None else None
        if new.kind == "range":
            ident = project.create_free_group_range(
                parent_id, name, int(new.number), int(new.last)
            )
        elif new.kind != "address":
            ident = project.create_group_range(parent_id, name, int(new.number))
        elif parent_id is not None:
            ident = create_address(project, parent_id, name, address)
        else:
            ident = project.create_group_address(address, name)
        return (
            ("ga" if new.kind == "address" else "garange", ident)
            if ident is not None
            else None
        )

    def _render_change(self, row: Row) -> None:
        imgui.text_unformatted(row.title)
        if imgui.is_window_appearing():
            imgui.set_keyboard_focus_here()
        self._address = _input(S.GA_ADDRESS, "address", self._address)
        address = self._address.strip()
        check = validate(self._project, row.key[1], address)
        if address != row.address and (check.code != "ok" or self._error):
            imgui.text_wrapped(self._error or check.message)
        action = S.GA_TREE_CREATE_MIDDLE if check.creates_range else S.BTN_SAVE
        clicked = dialog_buttons(
            action,
            S.BTN_CANCEL,
            enabled=(check.code == "ok" and address != row.address, True),
        )
        if clicked == 0:
            try:
                done = self._project.set_group_address_address(row.key[1], address)
            except GroupAddressSecurityError as exc:
                self._error = str(exc)
                return
            if done:
                imgui.close_current_popup()
            else:
                self._error = S.GA_RENUMBER_FAILED
        if clicked == 1:
            imgui.close_current_popup()

    def _render_delete(self, row: Row) -> None:
        imgui.text_unformatted(row.title)
        if row.group is not None:
            imgui.text_unformatted(f"{S.PANEL_GROUP_ADDRESSES} ({row.count})")
        imgui.text_wrapped(
            S.GA_FOLDER_DELETE_CONFIRM
            if row.group is not None
            else S.GA_TREE_DELETE_CONFIRM
        )
        clicked = dialog_buttons(S.CONTEXT_DELETE, S.BTN_CANCEL)
        if clicked == 0:
            if row.group is not None:
                self._project.remove_group_range(row.key[1])
            else:
                self._project.remove_group_address(row.key[1])
        if clicked is not None:
            imgui.close_current_popup()


def _input(label: str, ident: str, value: str) -> str:
    imgui.text_unformatted(label)
    imgui.set_next_item_width(-1)
    return imgui.input_text(f"##{ident}", value)[1]
