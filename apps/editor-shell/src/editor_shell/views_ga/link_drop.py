"""The New interface's drag and drop between group addresses and group objects."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from editor_gui.plugins.project.ui.tree_drag import (
    Dragged,
    drag_source,
    dragging,
    drop_target,
)
from editor_gui.widgets.group_objects_widgets import RowDrop
from editor_shell.views_ga.strings import S
from imgui_bundle import imgui

from xknxeditor.app.device import ComObject, Device, com_object_display_name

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


class LinkDrop:
    def __init__(
        self,
        project: ProjectService,
        notify: Callable[[str], None] | None,
        warn: Callable[[str], None] | None = None,
    ) -> None:
        self._checked: tuple[_LinkDrag, int, int] | None = None
        self._allowed = False
        self._project = project
        self._notify = notify
        self._warn = warn or notify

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

        if (drop := drop_target(accepts, accepts, area=area)) is not None:
            assert co_id is not None and snapshot is not None
            self._deliver(snapshot, co_id, drop.dragged.ids[0])

    def address_target(self, ga_id: int | None) -> None:
        co_id = _dragged_object()
        if co_id is None:
            if ga_id is not None:
                drop_target(lambda _dragged: False)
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
        delivered = payload_target(_GROUP_OBJECT, accepts)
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
        if self._project.get_group_address(ga_id) is None:
            return False
        if any(
            link.group_address_id == ga_id
            for link in self._project.get_links_for_com_object(co_id)
        ):
            return False
        if self._checked != (snapshot, co_id, ga_id):
            self._checked = (snapshot, co_id, ga_id)
            self._allowed = self._project.com_object_link_error(co_id, ga_id) is None
        if self._allowed:
            return True
        if imgui.is_mouse_released(imgui.MouseButton_.left):
            # The link action reports its refusal through the app's existing log toast.
            self._deliver(snapshot, co_id, ga_id)
        return False

    def _report_stale(self) -> None:
        if self._warn is not None:
            self._warn(S.LINK_DROP_PROJECT_CHANGED)

    def _deliver(self, snapshot: _LinkDrag, co_id: int, ga_id: int) -> None:
        if not self._source_current(snapshot):
            self._report_stale()
            return
        linked = self._project.link_com_object_to_ga(co_id, ga_id)
        if linked is not None and self._notify is not None:
            self._notify(S.HISTORY_CO_LINKED)


def payload_source(payload_type: str, item_id: int, label: str, flags: int = 0) -> bool:
    """Publish a payload from the last item while it is being dragged."""
    if not imgui.begin_drag_drop_source(flags):
        return False
    imgui.set_drag_drop_payload_py_id(payload_type, item_id)
    imgui.text_unformatted(label)
    imgui.end_drag_drop_source()
    return True


def payload_target(
    payload_type: str,
    accepts: Callable[[], bool],
    *,
    area: tuple[imgui.internal.ImRect, int] | None = None,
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
        delivered = imgui.accept_drag_drop_payload_py_id(payload_type) is not None  # pyright: ignore[reportUnnecessaryComparison]
    else:
        imgui.set_mouse_cursor(imgui.MouseCursor_.not_allowed)
    imgui.end_drag_drop_target()
    return delivered
