"""Catalog placement and atomic additions against the project undo log."""

from dataclasses import replace
from time import monotonic, sleep
from unittest.mock import patch

import pytest

from editor_concept import contract as c
from editor_concept.errors import ApiError
from editor_concept.model import Model
from editor_concept.model.tests.model_support import APP, add_room
from xknxeditor.prod import Application
from xknxeditor.proj.core.medium import MEDIUM_RF


def request(m: Model, count: int = 1) -> c.NewDevice:
    p = next(p for p in m.runtime.api.catalog.get_products() if p.application_id == APP)
    return c.NewDevice(
        product_ref_id=p.product_ref_id,
        hardware2program_ref_id=p.hardware2program_ref_id,
        revision=m.revision,
        space_id=None,
        segment_id=None,
        count=count,
        name="",
    )


def add(m: Model, edit: c.NewDevice) -> list[int]:
    prepared = m.prepare_devices(edit)
    if prepared.app:
        prepared.app.resolved()
    return m.add_devices(edit, prepared)["device_ids"]


@pytest.mark.parametrize("count", [1, 3])
def test_add(model: Model, count: int) -> None:
    m = model
    room = add_room(m)
    edit = request(m, count)
    edit.update(space_id=room, name="Switch")
    before = m.tree()["spaces"]
    place = m.placement(edit)
    line = next(
        entry for entry in place["lines"] if entry["segment_id"] == place["automatic"]
    )
    assert (line["prefix"], line["next_number"]) == ("1.1.", 3)
    ids = add(m, edit)
    assert len(ids) == count
    for n, node in enumerate(ids, 1):
        device = m.device(node)
        assert device["space_id"] == room
        assert device["card"]["address"] == f"1.1.{n + 2}"
        assert device["card"]["name"] == ("Switch" if count == 1 else f"Switch {n}")
    end = monotonic() + 10
    while not set(ids) <= {point["device_id"] for point in m.points()}:
        assert monotonic() < end
        m.poll()
        sleep(0.01)
    m.undo(m.revision)
    assert m.tree()["spaces"] == before
    m.redo(m.revision)
    assert all(m.device(i)["space_id"] == room for i in ids)


@pytest.mark.parametrize("fit", [0, 1])
def test_partial_line(model: Model, fit: int) -> None:
    m = model
    add_room(m)
    m.undo(m.revision)
    edit = request(m, 3)
    before = m.tree(), m.p.history()
    with (
        patch.object(
            m.p._svc,
            "next_free_individual_address_for_segment",
            side_effect=[3] * fit + [ValueError()],
        ),
        pytest.raises(ApiError, match=str(fit)) as error,
    ):
        add(m, edit)
    assert error.value.status == 422
    assert (m.tree(), m.p.history()) == before
    m.redo(m.revision)


def test_typed(model: Model) -> None:
    edit = request(model)
    edit["number"] = 255
    (node,) = add(model, edit)
    assert model.device(node)["card"]["address"] == "1.1.255"
    edit["revision"] = model.revision
    before = model.tree(), model.p.history()
    for number in [255, 0, 256, -1]:
        edit["number"] = number
        with pytest.raises(ApiError) as error:
            add(model, edit)
        assert error.value.status == 422
        assert (model.tree(), model.p.history()) == before


def test_line_section(model: Model) -> None:
    m = model
    line = next(
        entry
        for a in m.p.get_areas()
        if a.area_number == 1
        for entry in m.p.get_lines(a.id)
        if entry.line_number == 1
    )
    section = m.p.add_segment(line.id)
    choice = next(
        entry
        for entry in m.placement(request(m))["lines"]
        if entry["segment_id"] == section
    )
    assert choice["prefix"] == "1.1."
    assert choice["label"] == "1.1 additional line section (TP)"


def test_medium(model: Model, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("xknxeditor.app.i18n._current_locale", "de")
    monkeypatch.setattr(
        model.runtime.api.catalog, "program_media", lambda _: ({MEDIUM_RF}, False)
    )
    edit = request(model)
    place = model.placement(edit)
    why = next(
        entry for entry in place["lines"] if entry["segment_id"] == place["automatic"]
    )["refusal"]
    assert "Linie" in why
    with pytest.raises(ApiError, match="Linie"):
        add(model, edit)


def test_without_line(model: Model) -> None:
    for area in model.p.get_areas():
        model.p.remove_area(area.id)
    edit = request(model)
    place = model.placement(edit)
    assert place["automatic"] is None and not place["lines"]
    edit["number"] = 12
    before = model.p.history()
    with pytest.raises(ApiError, match="line"):
        add(model, edit)
    assert model.p.history() == before
    del edit["number"]
    (node,) = add(model, edit)
    assert not model.device(node)["card"]["address"]
    model.remove_device(
        node, c.DeviceRemoval(revision=model.revision, confirm_lost_key=False)
    )


def test_without_application(model: Model) -> None:
    catalog = model.runtime.api.catalog
    edit = request(model)
    p = next(p for p in catalog.get_products() if p.application_id == APP)
    with patch.object(
        catalog,
        "get_products",
        return_value=[replace(p, application_id=None, application_version=None)],
    ):
        assert model.placement(edit)["secure"] == "no"
        (node,) = add(model, edit)
        assert model.device(node)["card"]["address"] == "1.1.3"
        model.remove_device(
            node, c.DeviceRemoval(revision=model.revision, confirm_lost_key=False)
        )


def test_secure(model: Model) -> None:
    app = model.runtime.api.catalog.get_application(APP)
    assert app
    edit = request(model)
    lazy = model.prepare_devices(edit).app
    assert lazy
    lazy.resolved()
    assert lazy.version == app.version
    secure = replace(app.facts, is_secure_enabled=True)
    with patch.object(Application, "available_facts", return_value=secure):
        assert model.placement(edit)["secure"] == "no_password"
        model.p.set_project_password("test")
        assert model.placement(edit)["secure"] == "yes"


def test_invalid_target(model: Model) -> None:
    edit = request(model)
    before = model.tree(), model.p.history()
    for space, status in [(-1, 404), (model.tree()["spaces"][0]["id"], 422)]:
        edit["space_id"] = space
        with pytest.raises(ApiError) as error:
            add(model, edit)
        assert error.value.status == status
    edit["space_id"] = None
    edit["segment_id"] = -1
    with pytest.raises(ApiError) as error:
        add(model, edit)
    assert error.value.status == 404
    assert (model.tree(), model.p.history()) == before


def test_bad_count(model: Model) -> None:
    before = model.tree(), model.p.history()
    for n in (0, 21, 2):
        edit = request(model, n)
        if n == 2:
            edit["number"] = 42
        with pytest.raises(ApiError) as error:
            add(model, edit)
        assert error.value.status == 422
    assert (model.tree(), model.p.history()) == before


def test_missing_additional_addresses(model: Model) -> None:
    for area in model.p.get_areas():
        model.p.remove_area(area.id)
    edit = request(model)
    item = model.prepare_devices(edit)
    assert item.app
    item.app.resolved()
    facts = replace(item.app.facts, additional_addresses_count=2)
    with patch.object(Application, "available_facts", return_value=facts):
        result = model.add_devices(edit, item)
    assert result["notes"][0]["severity"] == "warning"
    assert "0 of 2" in result["notes"][0]["text"]


def test_section_medium(model: Model, monkeypatch: pytest.MonkeyPatch) -> None:
    line = next(
        line
        for area in model.p.get_areas()
        if area.area_number == 1
        for line in model.p.get_lines(area.id)
        if line.line_number == 1
    )
    section = model.p.add_segment(line.id)
    monkeypatch.setattr(
        model.runtime.api.catalog, "program_media", lambda _: ({MEDIUM_RF}, False)
    )
    edit = request(model)
    edit["segment_id"] = section
    choice = next(
        entry
        for entry in model.placement(edit)["lines"]
        if entry["segment_id"] == section
    )
    assert "line" in choice["refusal"] and "segment" not in choice["refusal"]
    with pytest.raises(ApiError, match="line"):
        add(model, edit)
