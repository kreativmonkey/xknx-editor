"""Removing addresses preserves every project table through undo and redo."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from editor_concept import contract as c
from editor_concept.errors import ApiError
from editor_concept.model import Model
from editor_concept.model.tests.model_support import add_room, single


def snapshot(path: Path) -> dict[str, list[tuple[object, ...]]]:
    with closing(sqlite3.connect(path)) as db:
        return {
            name: db.execute(f'SELECT * FROM "{name}" ORDER BY rowid').fetchall()
            for (name,) in db.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
            if name not in ("events", "project_times")
        }


@pytest.mark.parametrize("bulk", [False, True])
def test_remove_addresses(model: Model, tmp_path: Path, bulk: bool) -> None:
    m, p = model, model.p
    path = tmp_path / "house.xknx"
    link = single(m)
    ga = p.create_group_address("3/1/1", "Lamp", dpt="DPST-1-1")
    other = p.create_group_address("3/1/2", "Blinds")
    kept = p.create_group_address("3/1/3", "Hall")
    assert ga and other and kept
    m.details(
        c.Details(
            revision=m.revision,
            kind="group_address",
            id=ga,
            description="Light",
            comment="Note",
        )
    )
    p.set_group_address_security(ga, "Off")
    p.set_group_address_central(other, True)
    source = link["sources"][0]
    assert p.link_com_object_to_ga(source, ga, True)
    assert p.link_com_object_to_ga(source, kept)
    assert p.link_com_object_to_ga(link["targets"][0], ga)
    fn = p.create_function(add_room(m), "FT-1", "Hall light")
    assert fn
    p.add_function_group_address(fn, ga, "SwitchOnOff")
    p.add_function_group_address(fn, other, "SwitchOnOff")
    before = snapshot(path)
    ids = [ga, other] if bulk else [ga]
    rows = {g["id"]: g for g in m.group_addresses()}
    assert rows[other]["links"] == 0 and rows[other]["uses"]
    assert rows[ga]["links"] == 2 and rows[ga]["uses"]
    assert not rows[kept]["uses"]
    assert len(m.group_address(ga)["range_ids"]) == 2
    with pytest.raises(ApiError):
        m.remove_addresses([ga, 999999], m.revision)
    assert snapshot(path) == before
    revision = m.revision
    m.remove_addresses(ids, revision)
    after = snapshot(path)
    assert not any(p.has_group_address(i) for i in ids)
    assert p.get_assignments_for_ga(kept)[0].is_sending
    with pytest.raises(ApiError, match=r".+"):
        m.remove_addresses([kept], revision)
    m.undo(m.revision)
    assert snapshot(path) == before
    m.redo(m.revision)
    assert snapshot(path) == after


def test_only_empty_ranges(model: Model, tmp_path: Path) -> None:
    m = model
    parent = m.p.create_group_range(None, "Main", 3)
    assert parent
    child = m.p.create_group_range(parent, "Floor", 1)
    assert child
    with pytest.raises(ApiError):
        m.remove_range(parent, m.revision)
    ga = m.p.create_group_address("3/1/5", "A")
    assert ga
    with pytest.raises(ApiError):
        m.remove_range(child, m.revision)
    m.remove_addresses([ga], m.revision)
    path = tmp_path / "house.xknx"
    before = snapshot(path)
    m.remove_range(child, m.revision)
    after = snapshot(path)
    assert before != after
    m.undo(m.revision)
    assert snapshot(path) == before
    m.redo(m.revision)
    assert snapshot(path) == after


def test_removed_history_destinations(model: Model) -> None:
    m, p = model, model.p
    a = p.create_group_address("3/1/1", "Switch")
    b = p.create_group_address("3/1/2", "Blinds")
    folder = p.create_group_range(None, "Outside", 4)
    room = add_room(m)
    board = p.create_space(room, "DistributionBoard", "Fuses")
    assert a and b and board and folder
    m.remove_addresses([a, b], m.revision)
    m.remove_range(folder, m.revision)
    m.remove_space(board, m.revision)
    m.remove_space(room, m.revision)
    history = m.history(m.revision)
    hall, cabinet, empty, bulk = history.steps[:4]
    for step in (hall, cabinet, empty, bulk):
        assert history.destination(step.id, 0) == {"removed": True}
    assert "Room" in history.row(hall)["label"]
    assert "Cabinet" in history.row(cabinet)["label"]
    assert "Switch" in bulk.targets[0].label
    assert "Blinds" in bulk.targets[1].label
    for _ in range(4):
        m.undo(m.revision)
    history = m.history(m.revision)
    assert history.destination(empty.id, 0) == {
        "kind": "groups",
        "range": folder,
        "revealRange": True,
    }
    assert history.destination(cabinet.id, 0) == {"kind": "space", "id": board}
    assert history.destination(hall.id, 0) == {"kind": "space", "id": room}
    assert history.destination(bulk.id, 1) == {"kind": "groups", "id": b}
