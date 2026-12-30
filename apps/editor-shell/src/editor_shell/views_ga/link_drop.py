"""The New interface's drag and drop between group addresses and group objects."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from editor_gui.plugins.project.ui.tree_drag import (
    Dragged,
    drag_source,
    dragging,
    drop_target,
)
from editor_gui.widgets.group_objects_widgets import RowDrop
from editor_gui.widgets.toasts import ToastAction, Toasts
from editor_shell.views_ga.strings import S
from editor_shell.widgets.tokens import color, space
from imgui_bundle import imgui

from xknxeditor.app.device import ComObject, Device, com_object_display_name
from xknxeditor.app.plugins.project.object_linking import LinkPreview, link_dpt_name

if TYPE_CHECKING:
    from xknxeditor.app.plugins.project.service import ProjectService

_GROUP_OBJECT = "XKNX_GROUP_OBJECT"


@dataclass(frozen=True)
class _AddressSource:
    id: int
    address: str


@dataclass(frozen=True)
class _ObjectSource:
    id: int
    node_id: int
    number: int


@dataclass(frozen=True)
class _LinkDrag:
    source: _AddressSource | _ObjectSource
    generation: int
    revision: int
    label: str


# The Python part of the ImGui payload, shared between panels. Capture it once,
# since an edit can redraw the source while the pointer is still down.
_drag: _LinkDrag | None = None


def _dragged_object() -> int | None:
    payload = imgui.get_drag_drop_payload_py_id()
    if payload is None or payload.type != _GROUP_OBJECT:  # pyright: ignore[reportUnnecessaryComparison]
        return None
    return payload.data_id


class _NativeAddress(Dragged):
    """Distinguish a snapshotted address from the hosted trees' drags."""


def link_notes(
    preview: LinkPreview, names: Mapping[str, str]
) -> list[tuple[str, bool]]:
    """Text and warning colour for the consequences shared by both link entry points."""
    notes: list[tuple[str, bool]] = []
    if preview.already_linked:
        notes.append((S.GA_LINK_ALREADY, False))
    elif preview.adopted_dpt:
        notes.append(
            (
                S.GA_LINK_ADOPTS.format(dpt=link_dpt_name(preview.adopted_dpt, names)),
                False,
            )
        )
    if preview.datapoint_effect in ("same_size", "different_size", "unknown_size"):
        notes.append(
            (
                S.GA_LINK_MISMATCH.format(
                    object_dpt=link_dpt_name(preview.object_dpt, names),
                    address_dpt=link_dpt_name(preview.address_dpt, names),
                ),
                True,
            )
        )
        if preview.datapoint_effect == "different_size":
            notes.append((S.GA_LINK_SIZE, True))
    if preview.middle_group_dpt:
        notes.append(
            (
                S.GA_LINK_MIDDLE.format(
                    dpt=link_dpt_name(preview.middle_group_dpt, names)
                ),
                True,
            )
        )
    return notes


class LinkDrop:
    def __init__(
        self,
        project: ProjectService,
        notify: Callable[[str], None] | None,
        warn: Callable[[str], None] | None = None,
        *,
        dpt_names: Callable[[], Mapping[str, str]] = dict,
        toasts: Toasts | None = None,
    ) -> None:
        self._checked: dict[tuple[int, int], tuple[LinkPreview | None, str | None]] = {}
        self._snapshot: _LinkDrag | None = None
        self._target: tuple[int, LinkPreview, str | None] | None = None
        self._project = project
        self._notify = notify
        self._warn = warn or notify
        self._dpt_names = dpt_names
        self._toasts = toasts

    fallback: RowDrop | None = None

    @property
    def dragging(self) -> bool:
        return dragging() is not None

    def row(
        self,
        area: imgui.internal.ImRect,
        item_id: int,
        com_objects: Sequence[ComObject],
    ) -> None:
        drag = dragging()
        if drag is None:
            return
        if isinstance(drag, _NativeAddress) and (
            _drag is None or not self._source_current(_drag)
        ):
            if imgui.is_mouse_released(imgui.MouseButton_.left):
                self._report_stale()
            return
        if not isinstance(drag, _NativeAddress) or len(com_objects) != 1:
            if self.fallback is not None:
                self.fallback.row(area, item_id, com_objects)
            return
        self.object_target(com_objects[0].db_id, (area, item_id))

    def drag_object(self, device: Device, obj: ComObject) -> None:
        if obj.db_id is not None:
            self.object_source(
                obj.db_id, device.node_id, obj.number, com_object_display_name(obj)
            )

    def address_source(
        self, ga_id: int, address: str, label: str, flags: int = 0
    ) -> None:
        global _drag
        previous = _drag if imgui.internal.is_drag_drop_active() else None
        drag_id = previous.source.id if previous else ga_id
        if (
            drag_source(
                _NativeAddress("group_address", (drag_id,)),
                previous.label if previous else label,
                flags,
                preview=self._tooltip,
            )
            and previous is None
        ):
            _drag = _LinkDrag(
                _AddressSource(ga_id, address),
                self._project.generation,
                self._project.revision,
                label,
            )

    def object_source(self, co_id: int, node_id: int, number: int, label: str) -> None:
        global _drag
        previous = _drag if imgui.internal.is_drag_drop_active() else None
        drag_id = previous.source.id if previous else co_id
        if (
            payload_source(
                _GROUP_OBJECT,
                drag_id,
                previous.label if previous else label,
                imgui.DragDropFlags_.source_allow_null_id,
                preview=self._tooltip,
            )
            and previous is None
        ):
            _drag = _LinkDrag(
                _ObjectSource(co_id, node_id, number),
                self._project.generation,
                self._project.revision,
                label,
            )

    def object_target(
        self, co_id: int | None, area: tuple[imgui.internal.ImRect, int]
    ) -> None:
        if _dragged_object() is not None:
            payload_target(_GROUP_OBJECT, lambda: False, area=area)
            return
        snapshot = _drag

        def accepts(dragged: Dragged) -> bool:
            return (
                co_id is not None
                and dragged.kind == "group_address"
                and snapshot is not None
                and isinstance(snapshot.source, _AddressSource)
                and snapshot.source.id == dragged.ids[0]
                and self._accepts(snapshot, co_id, dragged.ids[0])
            )

        if (
            drop := drop_target(accepts, accepts, area=area, highlight=self._highlight)
        ) is not None:
            assert co_id is not None and snapshot is not None
            self._deliver(snapshot, co_id, drop.dragged.ids[0])

    def address_target(
        self,
        ga_id: int | None,
        *,
        area: tuple[imgui.internal.ImRect, int] | None = None,
    ) -> None:
        co_id = _dragged_object()
        if co_id is None:
            if ga_id is not None:
                drop_target(lambda _dragged: False, area=area)
            return
        snapshot = _drag

        def accepts() -> bool:
            return (
                ga_id is not None
                and snapshot is not None
                and isinstance(snapshot.source, _ObjectSource)
                and snapshot.source.id == co_id
                and self._accepts(snapshot, co_id, ga_id)
            )

        # The address label is already drawn. Keep the target outline above it without
        # painting the opaque selection background over the text.
        background = imgui.Col_.drag_drop_target_bg
        imgui.push_style_color(background, imgui.get_color_u32(background, 0.0))
        delivered = payload_target(
            _GROUP_OBJECT, accepts, area=area, highlight=self._highlight
        )
        imgui.pop_style_color()
        if delivered:
            assert ga_id is not None and snapshot is not None
            self._deliver(snapshot, co_id, ga_id)

    def _source_current(self, snapshot: _LinkDrag) -> bool:
        project = self._project
        if (snapshot.generation, snapshot.revision) != (
            project.generation,
            project.revision,
        ):
            return False
        source = snapshot.source
        if isinstance(source, _AddressSource):
            address = project.get_group_address(source.id)
            return address is not None and address.address == source.address
        device = project.find_device_by_node_id(source.node_id)
        return device is not None and any(
            (co.db_id, co.number) == (source.id, source.number)
            for co in device.com_objects
        )

    def _accepts(self, snapshot: _LinkDrag, co_id: int, ga_id: int) -> bool:
        if not self._source_current(snapshot):
            if imgui.is_mouse_released(imgui.MouseButton_.left):
                self._report_stale()
            return False
        if self._snapshot is not snapshot:
            self._snapshot = snapshot
            self._checked.clear()
        key = (co_id, ga_id)
        if key not in self._checked:
            preview = self._project.preview_com_object_link(co_id, ga_id)
            error = (
                self._project.com_object_link_error(co_id, ga_id)
                if preview is not None and not preview.already_linked
                else None
            )
            self._checked[key] = (preview, error)
        preview, error = self._checked[key]
        if preview is None:
            return False
        self._target = (imgui.get_frame_count(), preview, error)
        if (
            error is not None
            and self._warn is not None
            and imgui.is_mouse_released(imgui.MouseButton_.left)
        ):
            self._warn(error)
        return error is None and not preview.already_linked

    def _highlight(self) -> imgui.ImVec4 | None:
        if self._target is not None:
            preview = self._target[1]
            if preview.middle_group_dpt or preview.datapoint_effect in (
                "same_size",
                "different_size",
                "unknown_size",
            ):
                return color("status.warning")
        return None

    def _tooltip(self) -> None:
        snapshot = self._snapshot
        if self._target is None or snapshot is None or snapshot is not _drag:
            return
        frame, preview, error = self._target
        if frame < imgui.get_frame_count() - 1:
            return
        source = preview.source
        target = (
            f"{preview.address} {preview.address_name}".strip()
            if isinstance(snapshot.source, _ObjectSource)
            else f"{source.device_address} {source.device}: {source.com_object}".strip()
        )
        imgui.push_text_wrap_pos(imgui.get_cursor_pos_x() + space(8) * 10)
        imgui.text_wrapped(target)
        if preview.participants:
            imgui.text_unformatted(S.GA_LINK_PARTICIPANTS)
            for part in preview.participants[:3]:
                device = f"{part.device_address} {part.device}".strip()
                imgui.text_wrapped(" · ".join(filter(None, (device, part.com_object))))
            if (more := len(preview.participants) - 3) > 0:
                imgui.text_unformatted(S.GA_LINK_MORE(more).format(count=more))
        for note, warning in link_notes(preview, self._dpt_names()):
            if warning:
                imgui.push_style_color(imgui.Col_.text, color("status.warning.text"))
            imgui.text_wrapped(note)
            if warning:
                imgui.pop_style_color()
        if error is not None:
            imgui.text_wrapped(error)
        imgui.pop_text_wrap_pos()

    def _report_stale(self) -> None:
        if self._warn is not None:
            self._warn(S.LINK_DROP_PROJECT_CHANGED)

    def _deliver(self, snapshot: _LinkDrag, co_id: int, ga_id: int) -> None:
        if not self._source_current(snapshot):
            self._report_stale()
            return
        self.link(co_id, ga_id, preview=self._checked[co_id, ga_id][0])

    def link(
        self, co_id: int, ga_id: int, *, preview: LinkPreview | None = None
    ) -> bool:
        """Commit a single link and let the user undo the resulting history step."""
        project = self._project
        preview = preview or project.preview_com_object_link(co_id, ga_id)
        if (
            preview is None
            or preview.already_linked
            or project.link_com_object_to_ga(co_id, ga_id) is None
        ):
            return False
        message = S.GA_LINK_SUCCESS.format(
            address=f"{preview.address} {preview.address_name}".strip(),
            device=preview.source.device,
            object=preview.source.com_object,
        )
        if preview.adopted_dpt:
            message += "\n" + S.LINK_DPT_ADOPTED.format(
                address=preview.address,
                dpt=link_dpt_name(preview.adopted_dpt, self._dpt_names()),
            )
        if self._toasts is not None:
            stamp = (project.generation, project.revision, project.cursor)

            def available() -> bool:
                return not project.loading and stamp == (
                    project.generation,
                    project.revision,
                    project.cursor,
                )

            def undo() -> bool:
                with project.reading() as held:
                    return held and available() and project.undo()

            self._toasts.add(message, "success", 8.0, undo=ToastAction(available, undo))
        elif self._notify is not None:
            self._notify(message)
        return True


def payload_source(
    payload_type: str,
    item_id: int,
    label: str,
    flags: int = 0,
    *,
    preview: Callable[[], None] | None = None,
) -> bool:
    """Publish a payload from the last item while it is being dragged."""
    if not imgui.begin_drag_drop_source(flags):
        return False
    imgui.set_drag_drop_payload_py_id(payload_type, item_id)
    imgui.text_unformatted(label)
    if preview is not None:
        preview()
    imgui.end_drag_drop_source()
    return True


def payload_target(
    payload_type: str,
    accepts: Callable[[], bool],
    *,
    area: tuple[imgui.internal.ImRect, int] | None = None,
    highlight: Callable[[], imgui.ImVec4 | None] | None = None,
) -> bool:
    """Accept the matching payload on release, using the last item or explicit bounds."""
    begun = (
        imgui.internal.begin_drag_drop_target_custom(*area)
        if area is not None
        else imgui.begin_drag_drop_target()
    )
    if not begun:
        return False
    delivered = False
    if accepts():
        tint = highlight() if highlight is not None else None
        if tint is not None:
            imgui.push_style_color(imgui.Col_.drag_drop_target, tint)
        delivered = imgui.accept_drag_drop_payload_py_id(payload_type) is not None  # pyright: ignore[reportUnnecessaryComparison]
        if tint is not None:
            imgui.pop_style_color()
    else:
        imgui.set_mouse_cursor(imgui.MouseCursor_.not_allowed)
    imgui.end_drag_drop_target()
    return delivered
