from typing import Any

from xknxeditor.app.plugins.project.service_mixins import history_targets as h
from xknxeditor.proj.core.addressing import GroupAddressStyle
from xknxeditor.proj.core.event_store import HistoryEntry
from xknxeditor.proj.core.events import EVENT_TYPES


def test_all_events():
    assert (
        set(EVENT_TYPES)
        == h.DEVICE | h.SPACE | h.GROUP | h.OBJECT | h.SPECIAL | h.NO_TARGET
    )


def resolve(*events: tuple[str, dict[str, Any]], redo: bool = False):
    return h.resolve_history(
        [
            HistoryEntry(i, k, d, redo)
            for i, (k, d) in reversed(list(enumerate(events)))
        ],
        GroupAddressStyle.THREE_LEVEL,
        lambda _: 8,
    )


def test_targets():
    events = [
        {
            "type": "SetParameter",
            "data": {"device_id": 1, "ref_id": "P", "old_value": "2", "value": "3"},
        },
        {"type": "SyncDeviceComObjects", "data": {"device_id": 1}},
        {"type": "CreateSpace", "data": {"space_id": 2}},
        {"type": "ImportGroupAddresses", "data": {"ga_ids": [4, 5]}},
        {"type": "LinkComObject", "data": {"com_object_id": 6}},
        {"type": "SetComObjectSending", "data": {"link_id": 9}},
        {
            "type": "SetFields",
            "data": {"rows": [["device", 7, {"tool_key": "secret"}]]},
        },
        {"type": "SetComment", "data": {"kind": "group_address", "element_id": 10}},
        {
            "type": "SetDeviceSecureCommissioning",
            "data": {"device_id": 11, "tool_key": "secret", "old_tool_key": "secret"},
        },
        {
            "type": "SetGroupAddressSecurity",
            "data": {"group_address_id": 12, "security_key": "secret"},
        },
    ]
    (step,) = resolve(("Composite", {"events": events, "label": "Bulk"}))
    assert [(t.kind, t.id) for t in step.targets] == [
        ("parameter", 1),
        ("space", 2),
        ("group_address", 4),
        ("group_address", 5),
        ("com_object", 6),
        ("com_object", 8),
        ("device", 7),
        ("group_address", 10),
        ("device", 11),
        ("group_address", 12),
    ]
    assert (step.targets[0].before, step.targets[0].after) == ("2", "3")
    assert "secret" not in repr(step)


def test_reuse():
    edit = ("SetDeviceName", {"device_id": 1, "name": "A"})
    removal = (
        "RemoveLine",
        {"target_id": 3, "rows": [{"__model__": "Device", "id": 1}]},
    )
    add = ("AddDevice", {"device_id": 1})
    assert [s.targets[0].removed for s in resolve(edit, removal, add) if s.targets] == [
        False,
        True,
    ]
    assert [
        s.targets[0].removed
        for s in resolve(edit, removal, add, redo=True)
        if s.targets
    ] == [True, False]


def test_unlinked():
    unlink = (
        "UnlinkComObject",
        {
            "target_id": 2,
            "rows": [{"__model__": "ComObjectLink", "id": 2, "com_object_id": 4}],
        },
    )
    assert [
        s.targets[0].id
        for s in resolve(("SetComObjectSending", {"link_id": 2}), unlink)
    ] == [4, 4]


def test_object_replaced_but_device_survives():
    link = ("LinkComObject", {"com_object_id": 2})
    sync = (
        "SyncDeviceComObjects",
        {"device_id": 4, "removed": [{"id": 2, "links": [[7, 1, True]]}]},
    )
    _, earlier = resolve(link, sync)
    assert earlier.targets[0].removed and earlier.targets[0].fallback_device == 4
    _, _, earlier = resolve(link, sync, ("RemoveDevice", {"target_id": 4}))
    assert earlier.targets[0].removed and earlier.targets[0].fallback_device is None


def test_group_range_reuse() -> None:
    create = ("CreateGroupRange", {"range_id": 7, "name": "First"})
    delete = ("RemoveGroupRange", {"target_id": 7, "target": "First"})
    second = ("CreateGroupRange", {"range_id": 7, "name": "Second"})
    assert [s.targets[0].removed for s in resolve(create, delete, second)] == [
        False,
        True,
        True,
    ]
    assert [s.targets[0].removed for s in resolve(delete, second, redo=True)] == [
        True,
        False,
    ]
