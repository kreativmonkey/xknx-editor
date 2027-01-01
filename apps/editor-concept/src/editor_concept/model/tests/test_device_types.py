"""Only product metadata is needed to decorate a building tree."""

from dataclasses import replace

import pytest

from editor_concept.model import Model
from editor_concept.model.device_types import device_class
from editor_concept.model.views import Views
from xknxeditor.catalog.core.products import ProductSummary


@pytest.mark.parametrize("rail", [True, False, None])
def test_tree_mounting(
    model: Model, monkeypatch: pytest.MonkeyPatch, rail: bool | None
) -> None:
    catalog = model.p.catalog
    product = catalog.get_products()[0]
    calls: list[str] = []

    def lookup(ref: str) -> ProductSummary | None:
        calls.append(ref)
        return replace(product, is_rail_mounted=rail) if rail is not None else None

    monkeypatch.setattr(catalog, "find_product", lookup)
    monkeypatch.setattr(catalog, "get_application", lambda *_: pytest.fail("loaded"))
    tree = Views(model.p, model.revision).building.tree
    assert [n["is_rail_mounted"] for n in tree["unplaced"]] == [rail, rail]
    assert len(calls) == 1


@pytest.mark.parametrize(
    ("names", "expected"),
    [
        (("Glastaster mit Temperatursensor",), "button"),
        (("Push-button interface",), "unknown"),
        (("Motion Detector with sensor keys",), "presence"),
        (("Präsenzmelder",), "presence"),
        (("Schaltaktor 4-fach",), "switch"),
        (("Shutter actuator",), "blind"),
        (("DALI Gateway",), "dimmer"),
        (("Dimmaktor",), "dimmer"),
        (("Heizungsaktor",), "climate"),
        (("Weather station",), "weather"),
        (("IP Interface",), "system"),
        (("Switch actuator", "Blind actuator"), "unknown"),
        (("Universal actuator",), "unknown"),
        (("Schalt-/Jalousieaktor 16fach",), "unknown"),
        (("Switch/blind actuator 8-gang",), "unknown"),
        (("Jalousie-/Schaltaktor",), "unknown"),
        (("Rollladen-/Schaltaktor",), "unknown"),
        (("Switch/heating actuator",), "unknown"),
        (("Shutter/blind actuator",), "blind"),
        (("JRA/S4.230.2.1 Jal./Rol.Akt.man.4f,230V,REG",), "blind"),
        (("",), "unknown"),
    ],
)
def test_device_class(names: tuple[str, ...], expected: str) -> None:
    assert device_class(*names) == expected


def test_device_class_from_commands() -> None:
    assert device_class("Actuator", commands={"1.008"}) == "blind"
    assert device_class("Actuator", commands={"3.007", "1.001"}) == "dimmer"
    assert device_class("Actuator", commands={"1.001"}) == "unknown"
    assert device_class("Push button", commands={"1.008"}) == "button"
    assert device_class("Universal actuator", commands={"1.008"}) == "unknown"


def test_device_class_in_tree_and_card(model: Model) -> None:
    views = Views(model.p, model.revision)
    # A user label alone must never reclassify the button interface.
    leaf = views.building.tree["unplaced"][0]
    assert leaf["device_class"] == "unknown"
    assert views.card(leaf["id"])["device_class"] == "unknown"


@pytest.mark.parametrize("links_only", [False, True])
def test_retain_device_class(
    model: Model, monkeypatch: pytest.MonkeyPatch, links_only: bool
) -> None:
    previous = Views(model.p, model.revision)
    id = previous.building.tree["unplaced"][0]["id"]
    assert previous.prepare(id)
    previous.product_names[id] = ("Actuator",)
    point = previous.points[id][0]
    point["side"] = "load"
    point["objects"][0].update(
        role="command", can_receive=True, dpt="1.008", dpt_from_text=False
    )
    assert previous.card(id)["device_class"] == "blind"
    model.p.create_group_address("5/1/1", "New")
    if links_only:
        previous.link_edit = (model.p.revision, set())
    monkeypatch.setattr(model.p, "application_ready", lambda *_: pytest.fail("loaded"))
    current = Views(model.p, model.revision)
    current.retain(previous)
    assert id in current.points
    assert current.building.devices[id]["device_class"] == "blind"
