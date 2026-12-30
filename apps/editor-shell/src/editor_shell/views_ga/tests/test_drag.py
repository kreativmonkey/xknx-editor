"""Drive ImGui's actual payload delivery against persisted group objects."""

import pytest
from editor_shell.app import ShellApp
from editor_shell.tests.demo import app as app
from editor_shell.tests.demo import linked_demo as linked_demo
from editor_shell.tests.support import context as context
from editor_shell.tests.support import data_dir as data_dir
from editor_shell.views_ga.link_drop import LinkDrop
from imgui_bundle import imgui


@pytest.mark.usefixtures("context")
@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("outcome", ["link", "mismatch", "stale", "secure"])
def test_drag_link(
    app: ShellApp,
    linked_demo: tuple[list[int], int],
    reverse: bool,
    outcome: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = app.project_service
    nodes, shared = linked_demo
    device = project.find_device_by_node_id(nodes[0])
    assert device is not None
    obj = next(co for co in device.get_visible_com_objects() if co.db_id is not None)
    ga = (
        shared
        if outcome == "mismatch"
        else project.create_group_address("3/1/1", "Lamp")
    )
    assert ga is not None and obj.db_id is not None
    address = project.get_group_address(ga)
    assert address is not None
    if outcome == "mismatch":
        device = project.find_device_by_node_id(nodes[1])
        assert device is not None
        existing = {link.com_object_id for link in project.get_assignments_for_ga(ga)}
        obj = next(
            co
            for co in device.get_visible_com_objects()
            if co.db_id and co.db_id not in existing
        )
        project.set_group_address_dpt(ga, "9.001")
    initial = {link.com_object_id for link in project.get_assignments_for_ga(ga)}
    if outcome == "secure":
        project.set_project_password("test")
        assert project.set_element_security("group_address", ga, "On") is None
        assert project.com_object_link_error(obj.db_id, ga) is not None
    messages: list[str] = []
    links = LinkDrop(project, messages.append)
    wrapped = imgui.text_wrapped
    tooltip: list[str] = []

    def record(text: str) -> None:
        tooltip.append(text)
        wrapped(text)

    monkeypatch.setattr(imgui, "text_wrapped", record)

    def frame() -> None:
        imgui.new_frame()
        imgui.set_next_window_pos(imgui.ImVec2(0, 0))
        imgui.set_next_window_size(imgui.ImVec2(400, 200))
        imgui.begin("Link")
        imgui.button("Lamp", imgui.ImVec2(100, 50))
        links.address_source(ga, address.address, address.name)
        links.address_target(ga)
        imgui.same_line()
        imgui.button("Object", imgui.ImVec2(100, 50))
        links.drag_object(device, obj)
        if links.dragging:
            links.row(
                imgui.internal.ImRect(
                    imgui.get_item_rect_min(), imgui.get_item_rect_max()
                ),
                imgui.get_id("drop"),
                [obj],
            )
        imgui.end()
        imgui.render()

    io = imgui.get_io()
    frame()
    io.add_mouse_pos_event(155 if reverse else 55, 55)
    frame()
    io.add_mouse_button_event(0, True)
    frame()
    io.add_mouse_pos_event(55 if reverse else 155, 55)
    frame()
    frame()
    frame()
    if outcome == "mismatch":
        assert any("Temperature (9.001)" in line for line in tooltip)
        assert any("Kitchen switch" in line for line in tooltip)
        assert "The payload sizes differ." in tooltip
        assert (
            project.cursor
            and {link.com_object_id for link in project.get_assignments_for_ga(ga)}
            == initial
        )
    if outcome == "stale":
        project.rename_group_address(ga, "Changed")
    before = project.cursor
    io.add_mouse_button_event(0, False)
    frame()
    frame()
    if outcome in ("link", "mismatch"):
        assert project.cursor == before + 1
        assert {link.com_object_id for link in project.get_assignments_for_ga(ga)} == (
            initial | {obj.db_id}
        )
        assert project.undo()
    else:
        assert project.cursor == before
    assert {
        link.com_object_id for link in project.get_assignments_for_ga(ga)
    } == initial


def test_preview_describes_existing_links_and_type_changes(
    app: ShellApp, linked_demo: tuple[list[int], int]
) -> None:
    project = app.project_service
    nodes, ga = linked_demo
    device = project.find_device_by_node_id(nodes[0])
    assert device is not None
    existing = project.get_assignments_for_ga(ga)[0].com_object_id
    obj = next(co for co in device.com_objects if co.db_id == existing)
    assert obj.dpt.token == "DPST-1-1"
    same_size = project.create_group_address("1/0/2", "Blinds", "DPST-1-8")
    different_size = project.create_group_address("1/0/3", "Temperature", "DPST-9-1")
    empty = project.create_group_address("1/0/4", "Reserve")
    other = project.create_group_address("1/0/5", "Temperature", "DPST-9-1")
    another = project.create_group_address("1/0/6", "Temperature", "DPST-9-1")
    assert same_size and different_size and empty and other and another

    before = project.cursor
    preview = project.preview_com_object_link(existing, ga)
    assert preview is not None and preview.already_linked
    assert {part.device for part in preview.participants} == {
        "Kitchen switch",
        "Hall switch",
    }
    assert preview.datapoint_effect == "same_dpt"
    for target, effect in (
        (same_size, "same_size"),
        (different_size, "different_size"),
    ):
        preview = project.preview_com_object_link(existing, target)
        assert preview is not None and preview.datapoint_effect == effect
    preview = project.preview_com_object_link(existing, empty)
    assert preview is not None and preview.adopted_dpt == "DPST-1-1"
    assert preview.middle_group_dpt == "DPST-9-1"
    assert project.cursor == before
    assert project.link_com_object_to_ga(existing, empty)
    assert project.group_address_dpt(empty) == "DPST-1-1"
    assert project.undo()
    assert project.group_address_dpt(empty) is None


def test_link_toast_only_undoes_the_link(
    app: ShellApp, linked_demo: tuple[list[int], int]
) -> None:
    from editor_gui.widgets.toasts import Toasts

    project = app.project_service
    nodes, _ = linked_demo
    device = project.find_device_by_node_id(nodes[0])
    assert device is not None
    obj = next(co for co in device.get_visible_com_objects() if co.db_id is not None)
    ga = project.create_group_address("3/1/1", "Reserve")
    assert ga is not None and obj.db_id is not None
    toasts = Toasts()
    links = LinkDrop(project, None, toasts=toasts)
    assert links.link(obj.db_id, ga)
    toast = toasts.items[-1]
    assert "3/1/1 Reserve linked to Kitchen switch:" in toast.text
    assert "3/1/1 is now Switch (1.001)" in toast.text
    action = toast.undo
    assert action is not None and action.available() and action.run()
    assert not project.get_assignments_for_ga(ga)
    assert project.group_address_dpt(ga) is None
    assert links.link(obj.db_id, ga)
    action = toasts.items[-1].undo
    assert action is not None
    project.rename_group_address(ga, "Renamed")
    assert not action.available() and not action.run()
    assert project.get_assignments_for_ga(ga)
