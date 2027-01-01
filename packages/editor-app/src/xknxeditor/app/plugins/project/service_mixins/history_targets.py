"""Public destinations of undo steps. Never serialize event payloads."""

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any

from xknxeditor.app.plugins.project.history import HistoryEntry
from xknxeditor.proj.core.addressing import GroupAddressStyle
from xknxeditor.proj.core.event_store import HistoryEntry as Event

from .history_labels import _history_label, _single_events

DEVICE = {
    "AddDevice",
    "RemoveDevice",
    "MoveDevice",
    "UpdateDeviceApplication",
    "ChangeDeviceApplication",
    "SyncDeviceComObjects",
    "SyncDeviceModuleInstances",
    "RebindDeviceComObjects",
    "ResetDeviceParameters",
    "SetDeviceSecureCommissioning",
    "SetDeviceIpConfig",
    "SetDeviceAdditionalAddresses",
    "SetBusInterfaceGroupAddresses",
    "SetSecureTunnelling",
    "SetDeviceName",
    "SetDeviceDescription",
    "AddTradeDevice",
    "RemoveTradeDevice",
    "SetDeviceSpace",
    "SetDeviceCommissioning",
    "UpsertDeviceBinaryData",
    "RemoveDeviceBinaryData",
    "SetDeviceAddinData",
}
SPACE = {
    "CreateSpace",
    "RenameSpace",
    "SetSpaceNumber",
    "SetSpaceUsage",
    "SetSpaceDefaultLine",
    "SetSpaceDescription",
    "SetSpaceType",
    "MoveSpace",
    "RemoveSpace",
    "CreateFunction",
    "MoveFunction",
}
GROUP = {
    "CreateGroupAddress",
    "RenameGroupAddress",
    "RemoveGroupAddress",
    "SetGroupAddressAddress",
    "SetGroupAddressDatapointType",
    "SetGroupAddressSecurity",
    "SetGroupAddressCentral",
    "SetGroupAddressWrittenByAnotherProgram",
    "AddFunctionGroupAddress",
    "RemoveFunctionGroupAddress",
}
OBJECT = {
    "LinkComObject",
    "UnlinkComObject",
    "SetComObjectFlag",
    "SetComObjectDatapointType",
    "SetComObjectPriority",
    "SetComObjectDescription",
    "SetComObjectSending",
}
RANGE = {
    "SetGroupRangeSecurity",
    "SetGroupRangeWrittenByAnotherProgram",
    "SetGroupRangeAddress",
    "MoveGroupRange",
    "CreateGroupRange",
    "RenameGroupRange",
    "RemoveGroupRange",
}
SPECIAL = {
    *RANGE,
    "Composite",
    "SetParameter",
    "SetComment",
    "SetCompletionStatus",
    "SetGroupDescription",
    "SetFields",
    "ImportGroupAddresses",
    "CreateFunctionWithGroupAddresses",
}
# No corresponding page in the editor.
NO_TARGET = {
    "AddInstallation",
    "CreateArea",
    "CreateLine",
    "CreateSegment",
    "SetSegmentDomainAddress",
    "SetSegmentBusAccess",
    "SetInstallationAttribute",
    "RenameSegment",
    "SetSegmentMedium",
    "RemoveArea",
    "RemoveLine",
    "RemoveSegment",
    "RenameArea",
    "SetProjectName",
    "SetProjectUserFile",
    "SetProjectCodePage",
    "SetDeviceCertificates",
    "RenameLine",
    "SetTopologyDescription",
    "SetTopologyAddress",
    "MoveLine",
    "MoveSegment",
    "RemoveFunction",
    "RenameFunction",
    "SetFunctionType",
    "SetFunctionDescription",
    "SetFunctionGroupAddressRole",
    "CreateTrade",
    "SetTradeField",
    "MoveTrade",
    "RemoveTrade",
}


@dataclass
class Target:
    kind: str
    id: int
    ref_id: str | None = None
    removed: bool = False
    before: str | None = None
    after: str | None = None
    label: str = ""
    fallback_device: int | None = None


@dataclass
class Step(HistoryEntry):
    targets: tuple[Target, ...] = ()
    removed_space_type: str = ""


_MODELS = {
    "Device": "device",
    "Space": "space",
    "GroupAddress": "group_address",
    "GroupRange": "group_range",
    "ComObject": "com_object",
}


def _targets(
    kind: str, data: dict[str, Any], link: Callable[[int], int | None]
) -> Iterator[Target]:
    row: dict[str, Any] = (
        data["rows"][0] if data.get("rows") and kind != "SetFields" else {}
    )
    target = data.get("target_id")
    if kind == "SetParameter":
        yield Target(
            "parameter",
            data["device_id"],
            data["ref_id"],
            before=data.get("old_value"),
            after=data["value"],
            label=data.get("target", ""),
        )
    elif kind in DEVICE:
        if (
            id := data.get("device_id")
            or row.get("device_id")
            or (target if kind == "RemoveDevice" else None)
        ):
            yield Target("device", id)
    elif kind in SPACE:
        if id := data.get("space_id") or target:
            yield Target(
                "space",
                id,
                label=data.get("target", "") if kind == "RemoveSpace" else "",
            )
    elif kind in RANGE:
        if id := data.get("range_id") or data.get("group_range_id") or target:
            yield Target("group_range", id)
    elif kind in GROUP:
        if (
            id := data.get("ga_id")
            or data.get("group_address_id")
            or row.get("group_address_id")
            or (target if kind == "RemoveGroupAddress" else None)
        ):
            label = (
                (data.get("target") or row.get("name", ""))
                if kind == "RemoveGroupAddress"
                else ""
            )
            yield Target("group_address", id, label=label)
    elif kind in OBJECT:
        if (
            id := link(data["link_id"])
            if kind == "SetComObjectSending"
            else data.get("com_object_id") or row.get("com_object_id")
        ):
            yield Target("com_object", id, label=data.get("target", ""))
    elif kind in {"ImportGroupAddresses", "CreateFunctionWithGroupAddresses"}:
        for id in data.get("ga_ids", data.get("group_address_ids", [])):
            if id:
                yield Target("group_address", id)
    elif kind == "SetFields":
        for key, id, _ in data["rows"]:
            if key in _MODELS.values():
                yield Target(key, id)
    elif (
        kind in {"SetComment", "SetCompletionStatus", "SetGroupDescription"}
        and data["kind"] in _MODELS.values()
    ):
        yield Target(data["kind"], data["element_id"])


class _Branch:
    """Identity boundaries encountered moving away from the undo cursor."""

    def __init__(self, redo: bool, link: Callable[[int], int | None]) -> None:
        self.redo = redo
        self.link = link
        self.gone: set[tuple[str, int]] = set()
        self.changed: set[int] = set()
        self.links: dict[int, int | None] = {}
        self.owners: dict[int, int] = {}

    def lookup(self, id: int) -> int | None:
        if id not in self.links:
            self.links[id] = self.link(id)
        return self.links[id]

    def removed(self, kind: str, d: dict[str, Any]) -> None:
        if kind in {
            "RemoveDevice",
            "RemoveSpace",
            "RemoveGroupAddress",
            "RemoveGroupRange",
        }:
            self.gone.add((_MODELS[kind[6:]], d["target_id"]))
        rows: list[dict[str, Any]] = []
        if kind.startswith("Remove") or kind == "UnlinkComObject":
            rows = d.get("rows", [])
        elif kind in {
            "ChangeDeviceApplication",
            "SyncDeviceComObjects",
            "UpdateDeviceApplication",
            "RebindDeviceComObjects",
        }:
            rows = (
                d.get("removed")
                or d.get("deleted_com_objects")
                or d.get("previous")
                or []
            )
        for row in rows:
            model = row.get("__model__", "ComObject")
            if model == "ComObjectLink":
                self.links[row["id"]] = row["com_object_id"]
            if model == "ComObject":
                if owner := row.get("device_id") or d.get("device_id"):
                    self.owners[row["id"]] = owner
                for id, _, _ in row.get("links", []):
                    self.links[id] = row["id"]
            if model in _MODELS:
                self.gone.add((_MODELS[model], row["id"]))

    def created(self, kind: str, d: dict[str, Any]) -> None:
        if kind == "LinkComObject":
            self.links[d["link_id"]] = d["com_object_id"]
        if kind == "ImportGroupAddresses":
            self.gone.update(
                ("group_address", g)
                for g, new in zip(d["ga_ids"], d["created_gas"], strict=True)
                if new
            )
        objects: list[int] = d.get("com_object_ids") or []
        if kind in {"SyncDeviceComObjects", "RebindDeviceComObjects"}:
            objects = d.get("added_ids", [])
        for id in objects:
            self.gone.add(("com_object", id))
            self.owners[id] = d["device_id"]

    def resolve(self, kind: str, d: dict[str, Any]) -> Iterator[Target]:
        if self.redo:
            self.created(kind, d)
        else:
            self.removed(kind, d)
        if kind in {"ChangeDeviceApplication", "UpdateDeviceApplication"}:
            self.changed.add(d["device_id"])
        for t in _targets(kind, d, self.lookup):
            key = ("device" if t.kind == "parameter" else t.kind, t.id)
            if self.redo and kind in {
                "AddDevice",
                "CreateSpace",
                "CreateGroupAddress",
                "CreateGroupRange",
            }:
                self.gone.add(key)
            t.removed = key in self.gone
            if t.kind == "parameter" and t.id in self.changed and not t.removed:
                t.removed = True
                t.fallback_device = t.id
            if t.kind == "com_object" and t.removed:
                owner = self.owners.get(t.id)
                if owner is not None and ("device", owner) not in self.gone:
                    t.fallback_device = owner
            if kind in {"SetDeviceName", "RenameSpace", "RenameGroupAddress"}:
                t.before, t.after = d.get("old_name"), d.get("name")
            yield t

    def targets(self, event: Event) -> tuple[Target, ...]:
        parts = list(_single_events(event.event_type, event.data))
        targets: list[Target] = []
        for kind, data in parts if self.redo else reversed(parts):
            batch = list(self.resolve(kind, data))
            targets.extend(batch if self.redo else reversed(batch))
        if not self.redo:
            targets.reverse()
        # A parameter edit can include automatic object and module updates.
        specific = {t.id for t in targets if t.kind == "parameter"}
        return tuple(
            {
                (t.kind, t.id, t.ref_id, t.removed): t
                for t in targets
                if t.kind != "device" or t.id not in specific
            }.values()
        )


def resolve_history(
    events: list[Event], style: GroupAddressStyle, link: Callable[[int], int | None]
) -> list[Step]:
    """Walk back from the cursor. A deleted row separates two uses of its id.
    Walk the redo branch forward instead: new rows there do not exist yet.
    """
    past, future = _Branch(False, link), _Branch(True, link)
    steps = [
        Step(
            e.id,
            _history_label(e.event_type, e.data, style),
            e.reverted,
            e.timestamp,
            e.origin,
            () if e.reverted else past.targets(e),
            e.data["rows"][0].get("space_type", "")
            if e.event_type == "RemoveSpace" and e.data.get("rows")
            else "",
        )
        for e in events
    ]
    for e, step in zip(reversed(events), reversed(steps), strict=True):
        if e.reverted:
            step.targets = future.targets(e)
    return steps
