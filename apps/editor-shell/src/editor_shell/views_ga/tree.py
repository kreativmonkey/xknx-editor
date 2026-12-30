"""The native Group Addresses list and its object tabs."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from functools import partial
from typing import TYPE_CHECKING

from editor_gui import web
from editor_gui.plugins.project.ui.group_addresses import range_ga_texts
from editor_gui.plugins.project.ui.paste_special import (
    PasteSpecialDialog,
    ShortcutRow,
    is_cut,
    render_copy_group_address_item,
    render_copy_name_path_items,
)
from editor_gui.plugins.project.ui.tree_drag import Dragged, drag_source, drop_target
from editor_gui.strings import S as APP
from editor_gui.widgets.dpt_value import dpt_label
from editor_gui.widgets.filter_box import filter_box
from editor_gui.widgets.tree import begin_tree_area
from editor_shell.views_ga.detail import GroupAddressDetail, link_target
from editor_shell.views_ga.dialogs import TreeDialogs
from editor_shell.views_ga.expansion import saved_expansion
from editor_shell.views_ga.group_tree import group_name_path
from editor_shell.views_ga.group_value import read_menu_item
from editor_shell.views_ga.link_drop import LinkDrop
from editor_shell.views_ga.model import Row, RowKey, TreeRows, creation_kinds
from editor_shell.views_ga.strings import S
from editor_shell.widgets.address_tree_row import (
    UNLINKED_ICON,
    address_tree_row,
    row_cursor,
)
from editor_shell.widgets.editor_tabs import pin_interval
from editor_shell.widgets.inline_rename import RenameKind, cancel_rename, inline_rename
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

from xknxeditor.app.device import com_object_display_name, device_label
from xknxeditor.app.plugins.project.paste import (
    PasteError,
    PasteKind,
    PasteTarget,
    paste_error_text,
)
from xknxeditor.proj.core.addressing import GroupAddressStyle
from xknxeditor.proj.core.paste import PasteOptions

if TYPE_CHECKING:
    from editor_shell.views import ViewHost
    from editor_shell.views_ga.group_value import GroupValueReads
    from editor_shell.widgets.address_tree_row import RowArea

    from xknxeditor.app.plugins.project.service import ProjectService


_HOVER_OBJECT_LIMIT = 20
_CHILD = "##group_addresses_tree"
_CONTEXT = "##group_addresses_context"


class GroupAddressTree:
    def __init__(
        self,
        project: ProjectService,
        notify: Callable[[str], None],
        dpt_names: Callable[[], Mapping[str, str]] = dict,
        *,
        link_notify: Callable[[str], None] | None = None,
        link_drop: LinkDrop | None = None,
        rows: TreeRows | None = None,
        group_reads: GroupValueReads | None = None,
        latest_value: Callable[[str, str | None], tuple[str, str, float] | None]
        | None = None,
    ) -> None:
        self.rows = rows if rows is not None else TreeRows(dpt_names)
        self.filter = ""
        self._project = project
        self._generation = project.generation
        self._notify = notify
        self._group_reads = group_reads
        self._dpt_names = dpt_names
        self._hover: tuple[tuple[int, int, int, str], str] | None = None
        self._selection: RowKey | None = None
        self._context_pos = imgui.ImVec2()
        self._context_generation = project.generation
        self._context_row: RowKey | None = None
        self._rename_id = f"native_ga_name_{id(self)}"
        self._rename: RowKey | None = None
        self._start_rename = False
        self._reveal: RowKey | None = None
        self._last_click: tuple[RowKey, float] | None = None
        self._drill: RowKey | None = None
        self._list_frame = -1
        self._dialogs = TreeDialogs(project, self.rows)
        self._link_drop = link_drop or LinkDrop(
            project, link_notify, notify, dpt_names=dpt_names
        )
        self._make_detail = partial(
            GroupAddressDetail,
            project,
            self._dialogs.next_number,
            notify,
            dpt_names,
            link_drop=self._link_drop,
            group_reads=group_reads,
            latest_value=latest_value,
        )
        self._details: dict[int, GroupAddressDetail] = {}
        self._previous_details: dict[int, GroupAddressDetail] = {}
        self._editor_frame = -1
        self._paste = PasteSpecialDialog(
            "native_ga",
            group_style=lambda: project.group_address_style,
            group_ranges=project.get_group_range_tree,
            names=project.paste_names,
            on_paste=self._paste_copies,
            notify=notify,
            on_move=project.move_pasted,
        )

    def _paste_copies(
        self,
        kind: PasteKind,
        ids: list[int],
        target: PasteTarget,
        options: PasteOptions,
    ) -> str | None:
        try:
            self._project.paste(kind, ids, target, options)
        except PasteError as exc:
            return paste_error_text(exc)
        return None

    def live_rows(self) -> TreeRows:
        """Synchronize the project and initialize this tree's expansion once per project."""
        stamp = self.rows.stamp
        self.rows.sync(self._project)
        if self.rows.stamp is not None and (
            stamp is None or stamp[0] != self.rows.stamp[0]
        ):
            self.rows.set_expansion(saved_expansion())
        return self.rows

    def render(self, shell: ViewHost) -> None:
        if self._project.loading:
            return
        frame = imgui.get_frame_count()
        new_project = self._generation != self._project.generation
        if frame != self._list_frame + 1:
            self._last_click = self._drill = None
        self._list_frame = frame
        if imgui.is_mouse_clicked(0) or imgui.is_mouse_clicked(1):
            self._drill = None
        if new_project:
            self._generation = self._project.generation
            self.filter = ""
            self._selection = self._context_row = self._reveal = None
            self._last_click = self._drill = None
            self._cancel_rename()
            self._dialogs.reset()
            self._paste.cancel()
        self.live_rows()
        selection = shell.host.selection()
        current: RowKey | None = None
        if selection is not None and selection[0] in (
            "group_range",
            "garange",
            "group_address",
            "ga",
        ):
            current = (
                "ga" if selection[0] in ("ga", "group_address") else "garange",
                int(selection[1]),
            )
        if current != self._selection:
            self._selection = current
            if (
                current is not None
                and (row := self.rows.by_key.get(current)) is not None
            ):
                if not self.filter.strip():
                    self.rows.expand_parents(row)
                self._reveal = row.key
        with use_density(Density.COMPACT), push_type(TypeStyle.body):
            self._toolbar()
            self._list(shell)
            self._finish_drill(shell)
            with push_type(TypeStyle.caption):
                imgui.text_colored(
                    color("text.secondary"), f"{UNLINKED_ICON}  {S.GA_TREE_UNLINKED}"
                )
        with use_density(Density.COMFORTABLE), touch_frame_padding():
            self._paste.render()
            if (created := self._dialogs.render()) is not None:
                self.rows.sync(self._project)
                if (row := self.rows.by_key.get(created)) is not None:
                    self.filter = ""
                    self._open(shell, row, pin=True)

    def render_editor(self, shell: ViewHost, kind: str, ref: str) -> None:
        if self._project.loading:
            if detail := self._details.get(imgui.get_id("##ga_detail_instance")):
                detail.pause()
            return
        self.live_rows()
        if (
            (stamp := self.rows.stamp) is not None
            and kind in ("ga", "garange")
            and (row := self.rows.by_key.get((kind, int(ref)))) is not None
        ):
            frame = imgui.get_frame_count()
            if frame != self._editor_frame:
                for detail in self._previous_details.values():
                    detail.discard()
                self._previous_details, self._details = self._details, {}
                self._editor_frame = frame
            # The editor group's window provides the scope. The rows and services
            # stay shared while each mounted editor owns its own form.
            scope = imgui.get_id("##ga_detail_instance")
            detail = self._details.get(scope)
            if detail is None:
                detail = self._previous_details.pop(scope, None) or self._make_detail()
                self._details[scope] = detail
            detail.render(shell, row, generation=stamp[0])

    def _toolbar(self) -> None:
        label = f"+ {APP.KNXPROD_STATUS_NEW} "
        style = imgui.get_style()
        gap = style.item_spacing.x
        width = imgui.calc_text_size(label).x + 2 * style.frame_padding.x
        height = max(imgui.get_frame_height(), touch_height(24))
        with_width = imgui.get_content_region_avail().x > width + gap + space(8) * 2
        imgui.push_style_var(
            imgui.StyleVar_.frame_padding,
            imgui.ImVec2(style.frame_padding.x, (height - imgui.get_font_size()) / 2),
        )
        imgui.push_style_color(imgui.Col_.text_disabled, color("text.secondary"))
        self.filter = filter_box(
            "##ga_filter",
            S.GA_TREE_FILTER,
            self.filter,
            reserve=width + gap if with_width else 0.0,
        )
        imgui.pop_style_color()
        if with_width:
            imgui.same_line()
        if imgui.button(f"{label}###ga_new", imgui.ImVec2(width, height)):
            imgui.open_popup("##ga_new_menu")
        imgui.pop_style_var()
        if imgui.begin_popup("##ga_new_menu"):
            row = (
                self.rows.by_key.get(self._selection)
                if self._selection is not None
                else None
            )
            self._push_menu_spacing()
            self._create_items(row, contextual=False)
            imgui.pop_style_var()
            imgui.end_popup()

    def _list(self, shell: ViewHost) -> None:
        visible = self.rows.visible(self.filter)
        if self._rename is not None and all(row.key != self._rename for row in visible):
            self._cancel_rename()
        footer = imgui.get_text_line_height_with_spacing() + space(1)
        if begin_tree_area(_CHILD, -footer):
            if visible:
                self._draw_rows(shell, visible)
            else:
                imgui.text_colored(
                    color("text.secondary"),
                    APP.PALETTE_NO_MATCH if self.filter.strip() else S.GA_TREE_EMPTY,
                )
                if self.filter.strip() and imgui.button(
                    S.GA_TREE_CLEAR, imgui.ImVec2(0, touch_height(0))
                ):
                    self.filter = ""
            if (
                imgui.is_window_hovered()
                and not imgui.is_any_item_hovered()
                and imgui.is_mouse_released(1)
            ):
                self._open_context(None)
            self._context_menu(shell)
            selected = (
                self.rows.by_key.get(self._selection) if self._selection else None
            )
            if selected is not None and self._rename is None:
                self._paste.handle_shortcuts(
                    ShortcutRow(
                        self._copy_source(selected),
                        lambda source: self._paste_target(selected, source),
                        movable=self._can_cut(selected),
                        named=False,
                    )
                )
        imgui.end_child()

    def _draw_rows(self, shell: ViewHost, visible: list[Row]) -> None:
        height = max(touch_height(24), imgui.get_font_size())
        imgui.push_style_var(
            imgui.StyleVar_.item_spacing,
            imgui.ImVec2(imgui.get_style().item_spacing.x, 0),
        )
        clipper = imgui.ListClipper()
        clipper.begin(len(visible), height)
        if self._reveal is not None:
            for index, row in enumerate(visible):
                if row.key == self._reveal:
                    clipper.include_item_by_index(index)
                    break
        if self._rename is not None:
            for index, row in enumerate(visible):
                if row.key == self._rename:
                    clipper.include_item_by_index(index)
                    break
        while clipper.step():
            for row in visible[clipper.display_start : clipper.display_end]:
                self._draw_row(shell, row, height)
        self._reveal = None
        imgui.pop_style_var()

    def _draw_row(self, shell: ViewHost, row: Row, height: float) -> None:
        editing = self._rename == row.key
        filtered = bool(self.filter.strip())
        expanded = (
            (filtered or row.key not in self.rows.closed) if row.children else None
        )
        metadata = (
            str(row.count)
            if row.group is not None
            else UNLINKED_ICON
            if row.unlinked
            else ""
        )
        best = self.rows.best_match
        if (
            best is not None
            and best.row == row.key
            and imgui.is_rect_visible(
                imgui.ImVec2(imgui.get_content_region_avail().x, height)
            )
        ):
            highlight = (best.field, best.spans)
            if best.field == "metadata":
                metadata = f"{best.text} {metadata}".strip()
        else:
            highlight = None
        area = address_tree_row(
            f"##{row.key[0]}_{row.key[1]}",
            row.address,
            "" if editing else row.name,
            metadata,
            row.depth,
            height,
            selected=row.key == self._selection,
            expanded=expanded,
            highlight=highlight,
        )
        hovered = imgui.is_item_hovered()
        focused = imgui.is_item_focused()
        if (
            hovered
            and row.group is None
            and not editing
            and not web.touch_used()
            and (tip := self._hover_text(row))
        ):
            imgui.set_tooltip(tip)
        if row.key == self._reveal:
            imgui.set_scroll_here_y()
        if editing:
            with touch_frame_padding():
                next_position = row_cursor(area)
                result = inline_rename(
                    self._rename_id, row.name, start=self._start_rename
                )
            imgui.set_cursor_screen_pos(next_position)
            self._start_rename = False
            if result.kind is RenameKind.COMMIT:
                rename = (
                    self._project.rename_group_address
                    if row.group is None
                    else self._project.rename_group_range
                )
                rename(row.key[1], result.text)
                self._rename = None
                shell.open_object(
                    row.key[0],
                    str(row.key[1]),
                    f"{row.address} {result.text}",
                    pin=True,
                )
            elif result.kind is not RenameKind.NONE:
                self._rename = None
                if result.kind is RenameKind.ERROR:
                    self._notify(S.RENAME_EMPTY)
            return

        if row.group is not None:
            drag_source(Dragged("group_range", (row.key[1],)), row.title)
            self._range_drop(shell, row)
        else:
            self._link_drop.address_source(row.key[1], row.address, row.title)
        self._link_drop.address_target(row.key[1] if row.group is None else None)
        if hovered and imgui.is_mouse_released(1):
            self._open_context(row)
        if focused and imgui.is_key_pressed(imgui.Key.f2, False):
            self._begin_rename(row)
        if focused and imgui.is_key_pressed(imgui.Key.enter, False):
            self._open(shell, row, pin=True)
        elif (
            not filtered
            and expanded is not None
            and focused
            and imgui.is_key_pressed(
                imgui.Key.left_arrow if expanded else imgui.Key.right_arrow, False
            )
        ):
            self.rows.toggle(row)
        elif area.clicked:
            if imgui.is_mouse_released(0):
                self._click_row(
                    shell, row, area, disclosure=expanded is not None and not filtered
                )
            else:
                self._open(shell, row, pin=False)

    def _hover_text(self, row: Row) -> str:
        """Summarize the DPT and the links already available in the detail tab."""
        ga_id = row.key[1]
        label = dpt_label(row.datapoint_type, self._dpt_names())
        stamp = (self._project.generation, self._project.revision, ga_id, label)
        if self._hover is not None and self._hover[0] == stamp:
            return self._hover[1]
        lines = [label] if label else []
        links = [
            link
            for link in self._project.device_links()
            if link.group_address_id == ga_id
        ]
        for link in links[:_HOVER_OBJECT_LIMIT]:
            device, obj = link_target(self._project, link)
            name = device_label(device) if device is not None else "?"
            object_name = com_object_display_name(obj) if obj is not None else "?"
            marker = "» " if link.is_sending else ""
            lines.append(f"{marker}{name}  —  {object_name}")
        if len(links) > _HOVER_OBJECT_LIMIT:
            lines.append("…")
        text = "\n".join(lines)
        self._hover = (stamp, text)
        return text

    def _click_row(
        self, shell: ViewHost, row: Row, area: RowArea, *, disclosure: bool
    ) -> None:
        io = imgui.get_io()
        if io.mouse_drag_max_distance_sqr[0] > io.mouse_drag_threshold**2:
            self._drill = None
            return
        x = io.mouse_pos.x
        if disclosure and x < area.disclosure_end:
            self._last_click = self._drill = None
            self.rows.toggle(row)
            return
        pressed = io.mouse_clicked_time[0]
        last = self._last_click
        double = (
            io.mouse_source != imgui.MouseSource.touch_screen
            and last is not None
            and last[0] == row.key
            and 0 < pressed - last[1] <= pin_interval()
        )
        self._last_click = None if double else (row.key, pressed)
        if double:
            rename = area.name_start <= x <= area.name_end
            self._open(shell, row, pin=True, keep_list=rename)
            if rename:
                self._begin_rename(row)
        else:
            keep_list = (
                shell.transient_list
                and io.mouse_source != imgui.MouseSource.touch_screen
            )
            self._open(shell, row, pin=False, keep_list=keep_list)
            self._drill = row.key if keep_list else None

    def _finish_drill(self, shell: ViewHost) -> None:
        if imgui.internal.is_drag_drop_active():
            self._last_click = self._drill = None
        if self._drill is None or self._last_click is None or imgui.is_mouse_down(0):
            return
        if imgui.get_time() >= self._last_click[1] + pin_interval():
            row = self.rows.by_key.get(self._drill)
            self._drill = None
            if row is not None and row.key == self._selection and shell.transient_list:
                self._open(shell, row, pin=False)

    def _open(
        self, shell: ViewHost, row: Row, *, pin: bool, keep_list: bool = False
    ) -> None:
        self._drill = None
        shell.open_object(
            row.key[0], str(row.key[1]), row.title, pin=pin, keep_list=keep_list
        )
        if row.key != self._selection:
            self._selection = row.key
            if not self.filter.strip():
                self.rows.expand_parents(row)

    def _cancel_rename(self) -> None:
        cancel_rename(self._rename_id)
        self._rename = None
        self._start_rename = False

    def _begin_rename(self, row: Row) -> None:
        self._drill = None
        self._cancel_rename()
        self._rename = row.key
        self._start_rename = True

    def _open_context(self, row: Row | None) -> None:
        self._last_click = self._drill = None
        self._context_row = row.key if row is not None else None
        self._context_generation = self._project.generation
        self._context_pos = imgui.get_mouse_pos()
        imgui.open_popup(_CONTEXT)

    def _context_menu(self, shell: ViewHost) -> None:
        if not imgui.is_popup_open(_CONTEXT):
            return
        imgui.set_next_window_pos(self._context_pos, imgui.Cond_.appearing)
        if not imgui.begin_popup(_CONTEXT):
            return
        row = (
            self.rows.by_key.get(self._context_row)
            if self._context_row is not None
            else None
        )
        if self._context_generation != self._project.generation or (
            self._context_row is not None and row is None
        ):
            imgui.close_current_popup()
            imgui.end_popup()
            return
        viewport = imgui.get_main_viewport()
        low, size = viewport.work_pos, viewport.work_size
        popup = imgui.get_window_size()
        x = max(low.x, min(self._context_pos.x, low.x + size.x - popup.x))
        y = max(low.y, min(self._context_pos.y, low.y + size.y - popup.y))
        pos = imgui.get_window_pos()
        if (pos.x, pos.y) != (x, y):
            imgui.set_window_pos(imgui.ImVec2(x, y))
        self._push_menu_spacing()
        if self.rows.roots:
            if imgui.menu_item(S.GA_TREE_EXPAND_ALL, "", False)[0]:
                self.rows.set_expansion("all")
            if imgui.menu_item(S.GA_TREE_COLLAPSE_ALL, "", False)[0]:
                self.rows.set_expansion("collapsed")
            imgui.separator()
        if row is None:
            self._create_items(None, contextual=False)
        else:
            if imgui.menu_item(APP.WEB_OPEN, "", False)[0]:
                self._open(shell, row, pin=True)
            if imgui.menu_item(S.GA_TREE_RENAME, "F2", False)[0]:
                self._begin_rename(row)
            if row.group is None:
                render_copy_group_address_item(row.address)
            render_copy_name_path_items(
                row.name,
                group_name_path(
                    self._project.get_group_range_tree(),
                    ga_id=row.key[1] if row.group is None else None,
                    range_id=row.group.id if row.group is not None else None,
                ),
            )
            self._read_item(row)
            if imgui.begin_menu(APP.KNXPROD_STATUS_NEW):
                self._create_items(row, contextual=True)
                imgui.end_menu()
            if (
                row.group is None
                and imgui.menu_item(S.GA_TREE_CHANGE_ADDRESS, "", False)[0]
            ):
                self._dialogs.change_address(row)
            imgui.separator()
            if imgui.menu_item(S.GA_TREE_DELETE, "", False)[0]:
                self._dialogs.delete(row)
            imgui.separator()
            self._paste.render_copy_item(
                self._copy_source(row), movable=self._can_cut(row)
            )
        self._paste.render_paste_items(lambda source: self._paste_target(row, source))
        imgui.pop_style_var()
        imgui.end_popup()

    def _read_item(self, row: Row) -> None:
        reads = self._group_reads
        if reads is None:
            return
        connected = reads.connected()
        if row.group is None:
            if read_menu_item(S.GA_READ_VALUE, connected):
                reads.read(row.address)
        elif (
            read_menu_item(S.GA_READ_VALUES, connected, row.count > 0)
            and (stamp := self.rows.stamp) is not None
        ):
            reads.schedule(range_ga_texts(row.group), generation=stamp[0])
        if not connected:
            imgui.text_disabled(S.GA_NOT_CONNECTED)

    @staticmethod
    def _copy_source(row: Row) -> Dragged:
        kind = "group_range" if row.group is not None else "group_address"
        return Dragged(kind, (row.key[1],))

    def _can_cut(self, row: Row) -> bool:
        return row.parent is not None or self.rows.style is GroupAddressStyle.FREE

    def _paste_target(self, row: Row | None, source: Dragged) -> PasteTarget | None:
        if row is None:
            if source.kind != "group_range":
                return None
            for ident in source.ids:
                group = self.rows.by_key.get(("garange", ident))
                if group is None or (is_cut() and group.parent is None):
                    return None
                if (
                    self.rows.style is not GroupAddressStyle.FREE
                    and group.parent is not None
                ):
                    return None
            return PasteTarget("group_range", None)
        if row.group is None:
            if source.kind != "group_address" or row.parent is None:
                return None
            row = row.parent
        return self._drop_place(row, source, copy=not is_cut())

    @staticmethod
    def _push_menu_spacing() -> None:
        spacing = imgui.get_style().item_spacing
        imgui.push_style_var(
            imgui.StyleVar_.item_spacing,
            imgui.ImVec2(
                spacing.x, max(spacing.y, touch_height(0) - imgui.get_font_size())
            ),
        )

    def _create_items(self, row: Row | None, *, contextual: bool) -> None:
        for kind in creation_kinds(self.rows.style):
            parent = self._dialogs.parent_for(kind, row)
            if (
                contextual
                and row is not None
                and row.group is not None
                and parent is not row
            ):
                continue
            available = self._dialogs.available(kind, parent)
            if imgui.menu_item(f"{self._dialogs.label(kind)}…", "", False, available)[
                0
            ]:
                self._dialogs.create(kind, parent)

    def _drop_place(
        self, row: Row, dragged: Dragged, *, copy: bool
    ) -> PasteTarget | None:
        if dragged.kind not in ("group_address", "group_range"):
            return None
        kind = "ga" if dragged.kind == "group_address" else "garange"
        sources = [self.rows.by_key.get((kind, ident)) for ident in dragged.ids]
        if None in sources or (
            not copy
            and all(source is not None and source.parent is row for source in sources)
        ):
            return None
        target_id = row.key[1]
        if kind == "ga":
            return (
                PasteTarget("group_range", target_id)
                if self._dialogs.holds_addresses(row)
                else None
            )
        if self.rows.style is GroupAddressStyle.FREE:
            ancestor: Row | None = row
            while ancestor is not None:
                if ancestor.key[1] in dragged.ids:
                    return None
                ancestor = ancestor.parent
            return PasteTarget("group_range", target_id)
        if row.parent is not None:
            return None
        if all(source is not None and source.parent is None for source in sources):
            return PasteTarget("group_range", None) if copy else None
        if self.rows.style is GroupAddressStyle.THREE_LEVEL and all(
            source is not None and source.parent is not None for source in sources
        ):
            return PasteTarget("group_range", target_id)
        return None

    def _range_drop(self, shell: ViewHost, row: Row) -> None:
        drop = drop_target(
            lambda d: self._drop_place(row, d, copy=False) is not None,
            lambda d: self._drop_place(row, d, copy=True) is not None,
        )
        if drop is None:
            return
        place = self._drop_place(row, drop.dragged, copy=drop.copy)
        assert place is not None
        if drop.copy:
            self._paste.open(drop.dragged.kind, list(drop.dragged.ids), place)
        else:
            reason = self._project.move_pasted(
                drop.dragged.kind, list(drop.dragged.ids), place
            )
            shell.list_drop_applied()
            if reason:
                self._notify(reason)
