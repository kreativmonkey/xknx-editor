"""Public destinations of undo steps. Never serialize event payloads."""

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any

from xknxeditor.app.plugins.project.history import HistoryEntry
from xknxeditor.proj.core.addressing import GroupAddressStyle
from xknxeditor.proj.core.event_store import HistoryEntry as Event

from .history_labels import _history_label, _single_events

DEVICE = set(
    [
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
    ]
)
SPACE = set(
    [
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
    ]
)
GROUP = set(
    [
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
    ]
)
OBJECT = set(
    [
        "LinkComObject",
        "UnlinkComObject",
        "SetComObjectFlag",
        "SetComObjectDatapointType",
        "SetComObjectPriority",
        "SetComObjectDescription",
        "SetComObjectSending",
    ]
)
SPECIAL = set(
    [
        "Composite",
        "SetParameter",
        "SetComment",
        "SetCompletionStatus",
        "SetGroupDescription",
        "SetFields",
        "ImportGroupAddresses",
        "CreateFunctionWithGroupAddresses",
    ]
)
# No corresponding page in the editor.
NO_TARGET = set(
    [
        "AddInstallation",
        "CreateArea",
        "CreateLine",
        "CreateSegment",
        "SetSegmentDomainAddress",
        "SetSegmentBusAccess",
        "SetInstallationAttribute",
        "RenameSegment",
        "SetSegmentMedium",
        "SetGroupRangeSecurity",
        "SetGroupRangeWrittenByAnotherProgram",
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
        "SetGroupRangeAddress",
        "MoveGroupRange",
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
        "CreateGroupRange",
        "RenameGroupRange",
        "RemoveGroupRange",
    ]
)


@dataclass
class Target:
    kind: str
    id: int
    ref_id: str | None = None
    removed: bool = False
    before: str | None = None
    after: str | None = None
    label: str = ""


@dataclass
class Step(HistoryEntry):
    targets: tuple[Target, ...] = ()


_MODELS = {
    "Device": "device",
    "Space": "space",
    "GroupAddress": "group_address",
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
        if id := data.get("device_id") or row.get("device_id") or target:
            yield Target("device", id)
    elif kind in SPACE:
        if id := data.get("space_id") or target:
            yield Target("space", id)
    elif kind in GROUP:
        if (
            id := data.get("ga_id")
            or data.get("group_address_id")
            or row.get("group_address_id")
            or target
        ):
            yield Target("group_address", id)
    elif kind in OBJECT:
        if (
            id := link(data["link_id"])
            if kind == "SetComObjectSending"
            else data.get("com_object_id") or row.get("com_object_id")
        ):
            yield Target("com_object", id)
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


def resolve_history(
    events: list[Event], style: GroupAddressStyle, link: Callable[[int], int | None]
) -> list[Step]:
    """Walk back from the cursor. A deleted row separates two uses of its id.
    Walk the redo branch forward instead: new rows there do not exist yet.
    """
    steps = [
        Step(
            e.id,
            _history_label(e.event_type, e.data, style),
            e.reverted,
            e.timestamp,
            e.origin,
        )
        for e in events
    ]
    for redo in (False, True):
        gone: set[tuple[str, int]] = set()
        changed: set[int] = set()
        links: dict[int, int] = {}

        def lookup(id: int, links: dict[int, int] = links) -> int | None:
            return links[id] if id in links else link(id)

        for e, step in (
            zip(events, steps, strict=True)
            if not redo
            else zip(reversed(events), reversed(steps), strict=True)
        ):
            if e.reverted != redo:
                continue
            targets: list[Target] = []
            parts = list(_single_events(e.event_type, e.data))
            for kind, data in parts if redo else reversed(parts):
                if not redo:
                    row: dict[str, Any]
                    for row in (
                        data.get("rows", ())
                        if kind.startswith("Remove") or kind == "UnlinkComObject"
                        else ()
                    ):
                        if model := _MODELS.get(row["__model__"]):
                            gone.add((model, row["id"]))
                        if row["__model__"] == "ComObjectLink":
                            links[row["id"]] = row["com_object_id"]
                    if kind in {"RemoveDevice", "RemoveSpace", "RemoveGroupAddress"}:
                        gone.add((_MODELS[kind[6:]], data["target_id"]))
                    if kind in {
                        "ChangeDeviceApplication",
                        "SyncDeviceComObjects",
                        "UpdateDeviceApplication",
                        "RebindDeviceComObjects",
                    }:
                        for row in (
                            data.get("removed", [])
                            or data.get("deleted_com_objects", [])
                            or data.get("previous", [])
                        ):
                            if row.get("__model__", "ComObject") == "ComObject":
                                gone.add(("com_object", row["id"]))
                if kind in {"ChangeDeviceApplication", "UpdateDeviceApplication"}:
                    changed.add(data["device_id"])
                if redo:
                    if kind == "LinkComObject":
                        links[data["link_id"]] = data["com_object_id"]
                    id: int
                    if kind == "ImportGroupAddresses":
                        gone.update(
                            ("group_address", g)
                            for g, new in zip(
                                data["ga_ids"], data["created_gas"], strict=True
                            )
                            if new
                        )
                    for id in data.get("com_object_ids") or (
                        data.get("added_ids", ())
                        if kind in {"SyncDeviceComObjects", "RebindDeviceComObjects"}
                        else ()
                    ):
                        gone.add(("com_object", id))
                batch = list(_targets(kind, data, lookup))
                for t in batch:
                    key = ("device" if t.kind == "parameter" else t.kind, t.id)
                    if redo and kind in {
                        "AddDevice",
                        "CreateSpace",
                        "CreateGroupAddress",
                    }:
                        gone.add(key)
                    t.removed = key in gone
                    if t.kind == "parameter" and t.id in changed:
                        t.kind = "device"
                        t.ref_id = None
                    if kind in {"SetDeviceName", "RenameSpace", "RenameGroupAddress"}:
                        t.before, t.after = data.get("old_name"), data.get("name")
                targets.extend(batch if redo else reversed(batch))
            if not redo:
                targets.reverse()
            specific = {t.id for t in targets if t.kind == "parameter"}
            step.targets = tuple(
                {
                    (t.kind, t.id, t.ref_id, t.removed): t
                    for t in targets
                    if t.kind != "device" or t.id not in specific
                }.values()
            )
    return steps
