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
@pytest.mark.parametrize("outcome", ["link", "stale", "secure"])
def test_drag_link(
    app: ShellApp, linked_demo: tuple[list[int], int], reverse: bool, outcome: str
) -> None:
    project = app.project_service
    nodes, _ = linked_demo
    device = project.find_device_by_node_id(nodes[0])
    assert device is not None
    obj = next(co for co in device.get_visible_com_objects() if co.db_id is not None)
    ga = project.create_group_address("3/1/1", "Lamp")
    assert ga is not None and obj.db_id is not None
    if outcome == "secure":
        project.set_project_password("test")
        assert project.set_element_security("group_address", ga, "On") is None
        assert project.com_object_link_error(obj.db_id, ga) is not None
    messages: list[str] = []
    links = LinkDrop(project, messages.append)

    def frame() -> None:
        imgui.new_frame()
        imgui.set_next_window_pos(imgui.ImVec2(0, 0))
        imgui.set_next_window_size(imgui.ImVec2(400, 200))
        imgui.begin("Link")
        imgui.button("Lamp", imgui.ImVec2(100, 50))
        links.address_source(ga, "3/1/1", "Lamp")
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
    if outcome == "stale":
        project.rename_group_address(ga, "Changed")
    before = project.cursor
    io.add_mouse_button_event(0, False)
    frame()
    frame()
    if outcome == "link":
        assert project.cursor == before + 1
        assert [link.com_object_id for link in project.get_assignments_for_ga(ga)] == [
            obj.db_id
        ]
        assert project.undo()
    else:
        assert project.cursor == before
    assert not project.get_assignments_for_ga(ga)
