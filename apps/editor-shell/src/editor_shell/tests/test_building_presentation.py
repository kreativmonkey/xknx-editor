from dataclasses import replace

import pytest
from editor_gui.plugins.project.ui.building_expansion import BuildingExpansion

from editor_shell.app import ShellApp
from editor_shell.tests.demo import app as app
from xknxeditor.app.plugins.project.service_mixins.views import BuildingsView
from xknxeditor.proj.core.service import SpaceDeviceInfo


def test_buildings_open_floors_and_collapse_rooms_in_large_projects(
    app: ShellApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = app.project_service
    building = project.get_space_tree()[0]
    floor = project.create_space(building.id, "Floor", "Ground floor")
    assert floor is not None
    room = project.create_space(floor, "Room", "Kitchen")
    assert room is not None
    device = SpaceDeviceInfo(0, "Switch", "", "", "Switch actuator", "", "")
    floor_view = replace(
        building,
        children=[
            replace(
                building,
                id=floor,
                space_type="Floor",
                children=[
                    replace(
                        building,
                        id=room,
                        space_type="Room",
                        devices=[replace(device, id=n) for n in range(240)],
                    )
                ],
            )
        ],
    )
    panel = app._project_plugin._spaces_panel  # pyright: ignore[reportPrivateUsage]
    view = BuildingsView([floor_view])
    monkeypatch.setattr(panel, "_get_buildings_view", lambda: view)
    assert panel.expansion_state()[f"space:{floor}"]
    assert not panel.expansion_state()[f"space:{room}"]
    panel.set_tree_expansion(True, f"space:{room}")
    assert panel.expansion_state()[f"space:{room}"]
    panel.set_tree_expansion(False)
    assert not any(panel.expansion_state().values())
    panel.set_tree_expansion(True)
    assert all(panel.expansion_state().values())

    panel.expansion = BuildingExpansion(lambda: project.path)
    assert all(panel.expansion_state().values())


@pytest.mark.parametrize(
    ("names", "kind"),
    [
        (("MDT Schaltaktor 12-fach", ""), "switch"),
        (("Mini Presence Detector", ""), "presence"),
        (("Controller", "IP-Router"), "system"),
        (("Switch/blind actuator", ""), "unknown"),
        (("Push Button Interface", ""), "unknown"),
        (("Family 140", "HW rev 2"), "unknown"),
    ],
)
def test_building_icons_use_unambiguous_catalog_kinds(
    names: tuple[str, str], kind: str
) -> None:
    from xknxeditor.app.device_types import device_class

    assert device_class(*names) == kind
