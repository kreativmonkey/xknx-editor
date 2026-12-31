"""Building edits against a real project and its undo log."""

from pathlib import Path
from unittest.mock import patch

import pytest

from editor_concept import contract as c
from editor_concept.errors import ApiError
from editor_concept.model import Model
from editor_concept.model.tests.model_support import (
    APP,
    PRODUCT,
    add_room,
    copy_device,
    loaded,
    single,
    token,
)
from xknxeditor.app.plugins.project.device_names import NumberedNameTooLongError
from xknxeditor.prod.errors import ParseError
from xknxeditor.proj.core.medium import MediumError
from xknxeditor.proj.core.project_secrets import ProjectPasswordRequired
from xknxeditor.proj.core.service import (
    AdditionalAddressError,
    IndividualAddressInUseError,
)


def create(m: Model, parent: int | None, kind: c.SpaceType, name: str = "") -> int:
    return m.create_space(
        c.SpaceCreation(revision=m.revision, parent_id=parent, type=kind, name=name)
    )["space_id"]


def test_spaces(model: Model) -> None:
    m = model
    building = create(m, None, "Building", "  West  ")
    assert m.space(building)["name"] == "West"
    floor = create(m, building, "Floor")
    assert not m.space(floor)["holds_devices"]
    room = create(m, floor, "Room", "  ")
    assert m.space(room)["name"] == "New room"
    assert m.space(room)["holds_devices"]
    before = m.tree()["spaces"]
    board = create(m, room, "DistributionBoard")
    assert m.space(board)["child_types"] == []
    m.undo(m.revision)
    assert m.tree()["spaces"] == before
    m.redo(m.revision)
    assert m.space(board)["holds_devices"]


@pytest.mark.parametrize(
    ("locale", "label", "text"),
    [
        ("de", "Raum", "Ein Gebäudeteil dieses Typs"),
        ("fr", "Room", "A building part of this type"),
    ],
)
def test_space_refusals(
    model: Model, monkeypatch: pytest.MonkeyPatch, locale: str, label: str, text: str
) -> None:
    monkeypatch.setattr("xknxeditor.app.i18n._current_locale", locale)
    m = model
    root = m.tree()["spaces"][0]["id"]
    assert m.space(add_room(m))["type_label"] == label
    assert c.Choice(value="Room", label=label) in m.space(root)["child_types"]
    before = m.p.history()
    with pytest.raises(ApiError, match=text):
        create(m, root, "Building")
    with pytest.raises(ApiError) as err:
        create(m, -1, "Room")
    assert err.value.status == 404
    with pytest.raises(ApiError, match="255"):
        create(m, root, "Room", "x" * 256)
    assert m.p.history() == before


def linked(m: Model) -> int:
    node = loaded(m)[0]["device_id"]
    assert not m.p.set_device_space(node, add_room(m))
    m.apply(token(m.preview(single(m))))
    return node


def test_remove(model: Model) -> None:
    m = model
    node = linked(m)
    before = m.tree()["spaces"], m.group_addresses()
    history = m.p.history()
    edit = c.DeviceRemoval(revision=m.revision, confirm_lost_key=False)
    with pytest.raises(ApiError) as err:
        m.remove_device(-1, edit)
    assert err.value.status == 404
    with patch.object(m.p, "loaded_key_ids", return_value={node}):
        with pytest.raises(ApiError) as err:
            m.remove_device(node, edit)
        assert err.value.code == "loses_key"
        assert m.p.history() == history
        edit["confirm_lost_key"] = True
        m.remove_device(node, edit)
    assert node not in m.p.get_device_infos()
    assert m.group_addresses() != before[1]
    m.undo(m.revision)
    loaded(m)
    assert (m.tree()["spaces"], m.group_addresses()) == before


@pytest.mark.parametrize("links", [True, False])
def test_copy(model: Model, links: bool) -> None:
    m = model
    node = linked(m)
    room = m.device(node)["space_id"]
    line = m.p.device_segments()[node]
    ids = copy_device(m, node, 3, links)
    assert len(ids) == 3
    address = m.group_address(m.group_addresses()[0]["id"])
    linked_ids = {p["device_id"] for p in address["participants"]}
    for i in ids:
        assert m.device(i)["space_id"] == room
        assert m.p.device_segments()[i] == line
        assert (i in linked_ids) == links
    m.undo(m.revision)
    assert len(m.p.device_segments()) == 2
    m.redo(m.revision)
    assert m.device(ids[0])["space_id"] == room


def test_without_line(model: Model) -> None:
    m = model
    node = loaded(m)[0]["device_id"]
    ref = f"{APP}_MD-1_M-100_MI-1_UP-3_R-6"
    m.edit_parameter(
        node,
        c.ParameterEdit(
            revision=m.revision, ref_id=ref, value="2", confirm_lost_links=False
        ),
    )
    m.p.unlink_device(node)
    (new,) = copy_device(m, node)
    assert new not in m.p.device_segments()
    device = m.p.find_device_by_node_id(new)
    assert device and device.get_param_value(ref) == "2"


def test_full_line(model: Model) -> None:
    m = model
    node = loaded(m)[0]["device_id"]
    before = m.tree(), m.p.history()
    with (
        patch.object(
            m.p._svc,
            "next_free_individual_address_for_segment",
            side_effect=[23, ValueError()],
        ),
        pytest.raises(ApiError, match="line"),
    ):
        copy_device(m, node, 2)
    assert m.p.history() == before[1]
    assert m.tree() == before[0]


def test_missing_product(
    model: Model, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sqlite3
    from contextlib import closing
    from zipfile import ZipFile

    from xknxeditor.app import master_data
    from xknxeditor.app.runtime import RuntimeHooks, build_runtime
    from xknxeditor.prod import MasterData

    node = loaded(model)[0]["device_id"]
    path = tmp_path / "house.xknx"
    model.p.close()
    with ZipFile(PRODUCT) as archive:
        master = archive.read("knx_master.xml")
    monkeypatch.setattr(master_data, "master_xml_bytes", lambda: master)
    with closing(sqlite3.connect(path)) as db:
        db.execute("DELETE FROM product_data")
        db.commit()
    runtime = build_runtime(
        tmp_path / "empty.xknxcatalog", RuntimeHooks(), master=MasterData(None)
    )
    try:
        runtime.project.open(path)
        m = Model(runtime)
        assert not m.device(node)["card"]["loaded"]
        history = m.p.history()
        with pytest.raises(ApiError) as err:
            copy_device(m, node)
        assert err.value.status == 422
        assert m.p.history() == history
        m.remove_device(
            node, c.DeviceRemoval(revision=m.revision, confirm_lost_key=False)
        )
        assert node not in m.p.get_device_infos()
    finally:
        runtime.close()


@pytest.mark.parametrize(
    ("exc", "text"),
    [
        (MediumError("main_line_rf"), "main line"),
        (AdditionalAddressError("no_line", "error"), "on no line"),
        (IndividualAddressInUseError(), "already in use"),
        (NumberedNameTooLongError("x"), "too long"),
        (ProjectPasswordRequired(), "required"),
        (ParseError(), "product data"),
        (KeyError("gone"), "Item not found"),
    ],
)
def test_refusals(model: Model, exc: Exception, text: str) -> None:
    with (
        patch.object(model.p, "create_space", side_effect=exc),
        pytest.raises(ApiError, match=text) as error,
    ):
        create(model, None, "Building")
    assert error.value.status == (404 if isinstance(exc, KeyError) else 422)


@pytest.mark.parametrize("short", [True, False])
def test_incomplete_copy_rolls_back(model: Model, short: bool) -> None:
    m = model
    node = linked(m)
    m.p.set_project_name("Renamed")
    m.undo(m.revision)
    before = m.tree(), m.p.history()
    with (
        patch.object(m.p, "set_device_space", return_value="Room refused"),
        patch.object(m.p, "clone_device", wraps=m.p.clone_device) as clone,
    ):
        if short:
            clone.return_value = []
        with pytest.raises(ApiError, match="all copies" if short else "Room refused"):
            copy_device(m, node, 2)
    assert (m.tree(), m.p.history()) == before
    m.redo(m.revision)
    assert m.state()["project"] == "Renamed"


@pytest.mark.parametrize("security", [False, True])
def test_copy_service_refusal(model: Model, security: bool) -> None:
    from collections.abc import Generator
    from contextlib import contextmanager
    from unittest.mock import DEFAULT

    from xknxeditor.app.plugins.project.service_mixins.security import (
        SecurityTablesFull,
    )

    @contextmanager
    def full() -> Generator[None]:
        yield
        raise SecurityTablesFull("No room")

    node = loaded(model)[0]["device_id"]
    before = model.tree(), model.p.history()
    edit = c.DeviceCopy(revision=model.revision, count=2, include_links=False)
    failure = (
        patch.object(model.p, "whole_copy", full)
        if security
        else patch.object(
            model.p,
            "add_device",
            wraps=model.p.add_device,
            side_effect=[DEFAULT, ValueError("No room")],
        )
    )
    with failure, pytest.raises(ApiError, match="No room"):
        model.copy_device(node, edit)
    assert model.p.history() == before[1]
    assert model.tree() == before[0]
    assert len(model.copy_device(node, edit)["device_ids"]) == 2


def test_remove_space_tree(model: Model) -> None:
    m = model
    room = add_room(m)
    board = create(m, room, "DistributionBoard")
    m.apply(token(m.preview(single(m))))
    ga = m.group_addresses()[0]["id"]
    fn = m.p.create_function(room, "FT-1", "Light")
    assert fn
    m.p.add_function_group_address(fn, ga, "SwitchOnOff")
    devices = {pt["device_id"] for pt in loaded(m)}
    for device, place in zip(sorted(devices), (room, board), strict=True):
        assert not m.p.set_device_space(device, place)
    before = m.p.get_space_tree()
    revision = m.revision
    with pytest.raises(ApiError) as err:
        m.remove_space(-1, revision)
    assert err.value.status == 404
    with pytest.raises(ApiError) as err:
        m.remove_space(room, revision - 1)
    assert err.value.code == "stale"
    assert m.revision == revision
    m.remove_space(room, revision)
    assert not m.p.functions_of_group_address(ga)
    assert all(m.device(device)["space_id"] is None for device in devices)
    m.undo(m.revision)
    assert m.p.get_space_tree() == before
    assert m.p.functions_of_group_address(ga)


def test_retype_roundtrip(model: Model, tmp_path: Path) -> None:
    import sqlite3
    from contextlib import closing

    from xknxeditor.proj import export_knxproj, import_knxproj

    m = model
    p = m.p
    add_room(m, "First")
    room = add_room(m, "North")
    add_room(m, "Last")
    board = create(m, room, "DistributionBoard", "Cabinet")
    p.set_space_number(room, "3")
    p.set_space_usage(room, "SU-4")
    p.set_space_description(room, "Description")
    p.set_comment("space", room, "Note")
    p.set_completion_status("space", room, "Tested")
    p.set_space_default_line(room, p.line_choices()[0][0])
    m.apply(token(m.preview(single(m))))
    ga = m.group_addresses()[0]["id"]
    fn = p.create_function(room, "FT-1", "Light")
    assert fn
    p.add_function_group_address(fn, ga, "SwitchOnOff")
    for device, place in zip(
        sorted({pt["device_id"] for pt in loaded(m)}), (room, board), strict=True
    ):
        assert not p.set_device_space(device, place)
    path = tmp_path / "house.xknx"

    def snapshot(file: Path) -> dict[str, list[tuple[object, ...]]]:
        with closing(sqlite3.connect(file)) as db:
            return {
                name: db.execute(f'SELECT * FROM "{name}" ORDER BY rowid').fetchall()
                for (name,) in db.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )
                if name not in ("events", "project_times")
            }

    before = snapshot(path)
    assert not p.set_space_type(room, "Corridor")
    after = snapshot(path)
    assert after["spaces"] != before["spaces"]
    for row in before["spaces"]:
        if row[0] == room:
            assert (
                tuple("Corridor" if x == "Room" else x for x in row) in after["spaces"]
            )
        else:
            assert row in after["spaces"]
    assert {**after, "spaces": before["spaces"]} == before
    m.undo(m.revision)
    assert snapshot(path) == before
    m.redo(m.revision)
    assert snapshot(path) == after
    archive = tmp_path / "house.knxproj"
    export_knxproj(path, archive)
    restored = tmp_path / "restored.xknx"
    import_knxproj(archive, restored)
    with closing(sqlite3.connect(restored)) as db:
        assert db.execute(
            "SELECT space_type,number,usage,description,comment,completion_status,default_line_id IS NOT NULL FROM spaces WHERE name='North'"
        ).fetchone() == ("Corridor", "3", "SU-4", "Description", "Note", "Tested", 1)
        assert db.execute(
            "SELECT s.name, d.name FROM spaces s JOIN devices d ON s.id=d.space_id ORDER BY s.name"
        ).fetchall() == [("Cabinet", "Bedroom switch"), ("North", "Kitchen switch")]
        assert db.execute(
            "SELECT s.name, f.name, a.role FROM spaces s JOIN functions f ON s.id=f.space_id "
            "JOIN function_group_addresses a ON a.function_id=f.id "
            "JOIN group_addresses g ON a.group_address_id=g.id"
        ).fetchall() == [("North", "Light", "SwitchOnOff")]
        assert db.execute(
            'SELECT name FROM spaces WHERE parent_id=(SELECT id FROM spaces WHERE name="House") ORDER BY "order"'
        ).fetchall() == [("First",), ("North",), ("Last",)]


def test_retype_and_move(model: Model) -> None:
    m = model
    building = create(m, None, "Building")
    room = create(m, building, "Room")
    floor = create(m, building, "Floor")
    before = m.p.get_space_tree()
    m.details(
        c.Details(
            revision=m.revision,
            kind="space",
            id=room,
            name="Landing",
            space_type="Corridor",
            parent_id=floor,
        )
    )
    assert m.space(room)["path"][-2:] == [m.space(floor)["name"], "Landing"]
    assert m.space(room)["type"] == "Corridor"
    m.undo(m.revision)
    assert m.p.get_space_tree() == before
    with pytest.raises(ApiError):
        m.details(
            c.Details(
                revision=m.revision,
                kind="space",
                id=room,
                space_type="Stairway",
                parent_id=floor,
            )
        )
    assert m.p.get_space_tree() == before


@pytest.mark.parametrize(
    "kind",
    [
        "Building",
        "BuildingPart",
        "Floor",
        "Room",
        "Stairway",
        "Corridor",
        "DistributionBoard",
    ],
)
def test_space_type_rules(model: Model, kind: c.SpaceType) -> None:
    from xknxeditor.proj.core.space_rules import SPACE_TYPES, child_types

    m = model
    building = m.tree()["spaces"][0]["id"]
    parent = (
        None
        if kind == "Building"
        else add_room(m)
        if kind == "DistributionBoard"
        else building
    )
    node = create(m, parent, kind)
    before = m.p.get_space_tree()
    for candidate in SPACE_TYPES:
        allowed = child_types(m.space(parent)["type"] if parent else None)
        reason = m.p.set_space_type(node, candidate)
        if candidate in allowed:
            assert not reason
            assert m.space(node)["type"] == candidate
            if candidate != kind:
                m.undo(m.revision)
        else:
            assert reason
        assert m.p.get_space_tree() == before


def test_retype_checks_contents(model: Model) -> None:
    room = add_room(model)
    device = loaded(model)[0]["device_id"]
    assert not model.p.set_device_space(device, room)
    assert model.p.set_space_type(room, "Floor")
    assert not model.p.set_device_space(device, None)
    create(model, room, "DistributionBoard")
    assert model.p.set_space_type(room, "Floor")
    assert model.space(room)["type"] == "Room"
