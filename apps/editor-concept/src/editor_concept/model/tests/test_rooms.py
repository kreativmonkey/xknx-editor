"""Evidence for the room served by a channel."""

import pytest

from editor_concept import contract as c
from editor_concept.model import Model
from editor_concept.model.tests.model_support import add_room, loaded, single, token
from xknxeditor.proj.core.space_rules import CABINET, CORRIDOR, STAIRWAY


def test_served_room(model: Model) -> None:
    m = model
    office = add_room(m, "Büro")
    hall = add_room(m)
    source = loaded(m)[0]["device_id"]
    m.apply(token(m.preview(single(m))))
    ga = m.group_addresses()[0]["id"]
    m.details(
        c.Details(revision=m.revision, kind="group_address", id=ga, name="Bürolicht")
    )

    def target() -> c.Point:
        return next(
            pt
            for pt in loaded(m)
            if pt["device_id"] != source and any(o["links"] for o in pt["objects"])
        )

    assert not target().get("serves")
    m.details(
        c.Details(
            revision=m.revision, kind="group_address", id=ga, name="Licht BÜRO-Süd"
        )
    )
    assert target().get("serves", []) == [dict(room=office, via="name", text="Büro")]
    fn = m.p.create_function(hall, "FT-1", "Light")
    assert fn
    m.p.add_function_group_address(fn, ga)
    assert target().get("serves", []) == [dict(room=hall, via="function", text="Hall")]
    m.details(c.Details(revision=m.revision, kind="device", id=source, space_id=office))
    assert loaded(m)[0].get("room_id") == office
    assert target().get("serves", []) == [dict(room=office, via="link", text="Büro")]
    m.undo(m.revision)
    assert target().get("serves", [])[0]["via"] == "function"


def test_room_tokens() -> None:
    from editor_concept.model.rooms import RoomNames

    names = RoomNames({1: ("Raum", "2.05"), 2: ("WC", "1"), 3: ("Office", "")})
    assert not names.find("WC 1 Channel 12.05 Offices")
    assert names.find("Raum") == {1: "Raum"}
    assert names.find("Licht 2.05") == {1: "2.05"}
    assert names.find("Office-West") == {3: "Office"}


def test_central_address(model: Model) -> None:
    from editor_concept.model.rooms import Rooms

    model.apply(token(model.preview(single(model))))
    source, _, listener, _ = loaded(model)
    rooms = Rooms()
    rooms.labels[3] = ("Studio", "")
    rooms.devices[source["device_id"]] = 3

    def evidence(n: int) -> list[c.RoomEvidence]:
        channels: list[c.Point] = [{**listener, "id": str(i)} for i in range(n)]
        board = rooms.annotate(
            {source["device_id"]: [source], listener["device_id"]: channels}
        )
        return board[listener["device_id"]][0].get("serves", [])

    assert evidence(5)
    assert not evidence(6)


@pytest.mark.parametrize("kind", [STAIRWAY, CORRIDOR])
def test_passage_and_cabinet(model: Model, kind: str) -> None:
    building = model.tree()["spaces"][0]["id"]
    passage = model.p.create_space(building, kind, "North")
    assert passage
    cabinet = model.p.create_space(passage, CABINET, "Panel")
    assert cabinet
    source = loaded(model)[0]["device_id"]
    model.apply(token(model.preview(single(model))))
    model.details(
        c.Details(revision=model.revision, kind="device", id=source, space_id=passage)
    )
    points = loaded(model)
    assert points[0].get("room_id") == passage
    assert points[2].get("serves") == [dict(room=passage, via="link", text="North")]
    model.details(
        c.Details(revision=model.revision, kind="device", id=source, space_id=cabinet)
    )
    points = loaded(model)
    assert points[0].get("room_id") is None
    controls = model.points(side="control", space=cabinet)
    assert controls
    assert model.points(side="control", space=passage) == controls
    assert model.points(side="control", space=building) == controls
    assert not points[2].get("serves")


@pytest.mark.parametrize("label", ["Flur", "Treppenhaus", "Corridor", "Büro"])
def test_name_must_identify_one_space(label: str) -> None:
    from editor_concept.model.rooms import RoomNames

    names = RoomNames({1: (label, "1.01")})
    assert names.find(f"Licht {label}") == {1: label}
    assert not names.find(f"{label}licht")
    names = RoomNames({1: (label, "1.01"), 2: (label.upper(), "2.01")})
    assert not names.find(f"Licht {label}")
    assert names.find(f"{label} 2.01") == {2: "2.01"}
