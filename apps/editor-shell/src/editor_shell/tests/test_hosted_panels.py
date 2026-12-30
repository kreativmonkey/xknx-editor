"""Exercise the hosted panels with a real project in a private data folder."""

from collections.abc import Callable
from dataclasses import replace
from typing import Any

import pytest
from imgui_bundle import imgui

from editor_shell.app import ShellApp
from editor_shell.host import MenuAction, PanelDefinition
from editor_shell.tests.demo import app as app
from editor_shell.tests.demo import linked_demo as linked_demo
from editor_shell.tests.support import click, frame
from editor_shell.tests.support import context as context
from editor_shell.tests.support import data_dir as data_dir
from xknxeditor.app.device_info import serial_to_project


def _wrap_panel(
    app: ShellApp,
    monkeypatch: pytest.MonkeyPatch,
    wrap: Callable[[PanelDefinition], Callable[[], None]],
) -> list[PanelDefinition]:
    panels = [
        replace(panel, render=wrap(panel), render_bound=None) for panel in app.panels()
    ]
    monkeypatch.setattr(app, "panels", lambda: panels)
    return panels


@pytest.mark.usefixtures("context")
@pytest.mark.parametrize("width", [1280, 400])
def test_every_panel_balances_the_hosted_id_stack(
    app: ShellApp,
    monkeypatch: pytest.MonkeyPatch,
    width: int,
    caplog: pytest.LogCaptureFixture,
) -> None:
    drawn: list[str] = []

    def check(name: str, render: Callable[[], None]) -> None:
        window = imgui.internal.get_current_window()
        assert window.flags & imgui.WindowFlags_.child_window
        ids = tuple(window.id_stack)
        depth = len(imgui.get_current_context().current_window_stack)
        render()
        assert len(imgui.get_current_context().current_window_stack) == depth
        assert imgui.internal.get_current_window().id_ == window.id_
        assert tuple(window.id_stack) == ids
        drawn.append(name)

    panels = _wrap_panel(
        app, monkeypatch, lambda panel: lambda: check(panel.name, panel.render)
    )
    app.shell.set_inspector(visible=False)
    app.project_service.selected_device = None
    frame(app.shell, width)
    for panel in panels:
        app.shell.set_expanded(False)
        if panel.name == "operations":
            continue
        if app.shell.tabs.active:
            app.shell.close(app.shell.tabs.active)
        drawn.clear()
        if panel.name == "editor":
            app.project_service.selected_device = app.project_service.devices[0]
        app.shell.open(
            panel.name
        ) if panel.name == "group_addresses" else app.shell.open_panel(panel.name)
        frame(app.shell, width)
        assert drawn == [panel.name]
    drawn.clear()
    app.shell.open("operations")
    frame(app.shell, width)
    assert drawn.count("operations") == 1
    assert "internal error" not in caplog.text


@pytest.mark.usefixtures("context")
@pytest.mark.parametrize("width", [1600, 800, 400])
def test_a_topology_row_selects_the_device_rendered_in_the_editor(
    app: ShellApp, monkeypatch: pytest.MonkeyPatch, width: int
) -> None:
    from editor_gui.plugins.project.ui import topology

    rows = []
    node = topology.tree_node

    def record(label: str, flags: int = 0) -> bool:
        opened = node(label, flags)
        if "##dev" in label:
            low, high = imgui.get_item_rect_min(), imgui.get_item_rect_max()
            rows.append((low.x, low.y, high.x, high.y))
        return opened

    monkeypatch.setattr(topology, "tree_node", record)
    app.project_service.selected_device = None
    shell = app.shell
    frame(shell, width)
    shell.open("devices")
    frame(shell, width)
    frame(shell, width)
    click(shell, rows[-1], width)
    for _ in range(3):
        frame(shell, width)
    device = app.project_service.devices[0]
    assert app.project_service.selected_device is device
    assert shell.tabs.active == f"panel:editor:device:{device.node_id}"
    assert not shell.tabs.tabs[0].pinned
    io = imgui.get_io()
    io.add_key_event(imgui.Key.enter, True)
    frame(shell, width)
    io.add_key_event(imgui.Key.enter, False)
    frame(shell, width)
    assert shell.tabs.tabs[0].pinned


@pytest.mark.usefixtures("context")
def test_an_edit_keeps_the_active_preview_but_history_does_not(app: ShellApp) -> None:
    project, shell = app.project_service, app.shell
    ga = project.create_group_address("1/0/1", "Before")
    assert ga is not None
    created = project.cursor
    project.rename_group_address(ga, "Before history")
    step = project.cursor
    shell.open_object("group_address", str(ga), "Before", pin=False)
    frame(shell)
    assert project.undo()
    frame(shell)
    assert project.redo()
    frame(shell)
    project.jump_to(created)
    frame(shell)
    project.jump_to(step)
    frame(shell)
    assert not shell.tabs.tabs[0].pinned
    project.rename_group_address(ga, "After")
    frame(shell)
    assert shell.tabs.tabs[0].pinned
    another = project.create_group_address("1/0/2", "Another")
    assert another is not None
    shell.open_object("group_address", str(another), "Another", pin=False)
    assert [(tab.key, tab.pinned) for tab in shell.tabs.tabs] == [
        (f"group_address:{ga}", True),
        (f"group_address:{another}", False),
    ]


@pytest.mark.usefixtures("context")
def test_download_completion_leaves_the_new_preview_unpinned(app: ShellApp) -> None:
    project, shell = app.project_service, app.shell
    device = project.devices[0]
    ga = project.create_group_address("1/0/1", "Unrelated address")
    assert ga is not None
    shell.open("editor")
    shell.open(f"ga:{ga}")
    frame(shell)
    assert shell.tabs.tabs[-1].key == f"ga:{ga}"
    assert not shell.tabs.tabs[-1].pinned
    revision = project.revision
    project.record_download(device.node_id, "full")
    project.record_factory_reset(device)
    with project.one_undo_step():
        pass
    frame(shell)
    assert project.revision > revision
    assert not shell.tabs.tabs[-1].pinned
    project.set_device_commissioning(
        device.node_id, serial_number=serial_to_project(bytes.fromhex("00FA12345678"))
    )
    frame(shell)
    assert shell.tabs.tabs[-1].pinned


@pytest.mark.usefixtures("context")
def test_bound_editor_keeps_device_when_operation_changes_selection(
    app: ShellApp, linked_demo: tuple[list[int], int], monkeypatch: pytest.MonkeyPatch
) -> None:
    nodes, _ = linked_demo
    app.shell.open(f"panel:editor:device:{nodes[0]}")
    frame(app.shell)
    seen: list[int] = []
    panel = app._project_plugin._configure_panel
    monkeypatch.setattr(
        panel, "_render_title_row", lambda device: seen.append(device.node_id)
    )
    app.shell.select_operation_device(nodes[1])
    frame(app.shell)
    assert app.selection() == ("device", str(nodes[1]))
    assert seen == [nodes[0]]
    assert app.shell.tabs.active == f"panel:editor:device:{nodes[0]}"


def test_live_summary_tracks_history_and_address_count(app: ShellApp) -> None:
    summaries = {p.name: p.summary for p in app.panels()}
    before = summaries["project_info"]()
    assert summaries["health"]()
    assert summaries["monitor"]() == app.shell_action_summary("group_monitor")
    before_timeline = summaries["timeline"]()
    ga = app.project_service.create_group_address("2/2/2", "Summary")
    assert ga is not None
    assert summaries["project_info"]() != before
    assert summaries["timeline"]() != before_timeline
    assert summaries["history"]() == app.project_service.history()[0].display_text
    assert app.project_service.undo()
    assert summaries["project_info"]() == before


@pytest.mark.usefixtures("context")
def test_operation_button_uses_the_current_project_only(
    app: ShellApp, linked_demo: tuple[list[int], int], monkeypatch: pytest.MonkeyPatch
) -> None:
    from xknxeditor.app.plugins.project.program_queue import QueueItem

    nodes, _ = linked_demo
    app.shell.open(f"panel:editor:device:{nodes[0]}")
    frame(app.shell)
    target = QueueItem(nodes[1], "1.1.2", "Hall", None)
    target.generation = app.project_service.download_generation
    draw = app._project_plugin._program_queue_panel.draw_device
    assert draw is not None
    monkeypatch.setattr("editor_shell.app.literal_text_button", lambda *_: True)
    imgui.new_frame()
    imgui.begin("Queue")
    draw(target, target.name)
    assert app.selection() == ("device", str(nodes[1]))
    app.select("device", str(nodes[0]))
    target.generation -= 1
    draw(target, target.name)
    imgui.end()
    imgui.render()
    assert app.selection() == ("device", str(nodes[0]))
    assert app.shell.tabs.active == f"panel:editor:device:{nodes[0]}"


@pytest.mark.usefixtures("context")
@pytest.mark.parametrize("view", ["devices", "buildings"])
@pytest.mark.parametrize("delay", [0, 0.016, 0.07])
def test_three_device_double_clicks_keep_three_editors(
    app: ShellApp,
    linked_demo: tuple[list[int], int],
    monkeypatch: pytest.MonkeyPatch,
    view: str,
    delay: float,
) -> None:
    from editor_gui.plugins.project.ui import spaces, topology

    from editor_shell.tests.support import Rect

    rows: dict[str, Rect] = {}

    def capture(label: str) -> None:
        if ("##dev" if view == "devices" else "##spdev") in label:
            low, high = imgui.get_item_rect_min(), imgui.get_item_rect_max()
            rows[label] = (low.x, low.y, high.x, high.y)

    node, selectable = topology.tree_node, spaces.row_selectable

    def tree(label: str, flags: int = 0) -> bool:
        opened = node(label, flags)
        capture(label)
        return opened

    def space(label: str, selected: bool, flags: int = 0) -> tuple[bool, bool]:
        result = selectable(label, selected, flags)
        capture(label)
        return result

    monkeypatch.setattr(topology, "tree_node", tree)
    monkeypatch.setattr(spaces, "row_selectable", space)
    shell = app.shell
    app.project_service.selected_device = None
    if view == "buildings":
        project = app.project_service
        building = project.create_space(None, "Building", "House")
        room = project.create_space(building, "Room", "Kitchen")
        assert room is not None
        for device in project.devices:
            project.set_device_space(device.node_id, room)
    imgui.get_io().delta_time = delay or 0.07
    frame(shell, 1600)
    if view == "buildings":
        click(shell, shell.rects["left_rail:buildings"], 1600)
    for _ in range(3):
        frame(shell, 1600)
    assert len(rows) == 3
    if not delay:
        # A browser can deliver both presses before the next frame.
        from editor_shell.tests.support import center

        io = imgui.get_io()
        for rect in rows.values():
            io.add_mouse_pos_event(*center(rect))
            for down in (True, False, True, False):
                io.add_mouse_button_event(0, down)
        for _ in range(24):
            frame(shell, 1600)
        assert len(shell.tabs.tabs) == 3
        assert all(tab.pinned for tab in shell.tabs.tabs)
        return
    for count, label in enumerate(list(rows), 1):
        click(shell, rows[label], 1600)
        for _ in range(3):
            frame(shell, 1600)
        assert len(shell.tabs.tabs) == count
        preview = shell.tabs.tabs[-1]
        assert not preview.pinned and preview.key.startswith("panel:editor:device:")
        assert preview.title != "Editor"
        click(shell, rows[label], 1600)
        for _ in range(3):
            frame(shell, 1600)
        assert preview.pinned
        assert shell.state()["left_stack"]["panels"] == [view]


@pytest.mark.usefixtures("context")
def test_show_addresses_beside_leaves_the_device_open(
    app: ShellApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    from typing import Any

    from editor_shell.tests.support import Rect

    shell = app.shell
    tabs: list[Rect] = []
    buttons: list[Rect] = []
    begin_tab, button = imgui.begin_tab_item, imgui.button

    def rect() -> Rect:
        low, high = imgui.get_item_rect_min(), imgui.get_item_rect_max()
        return (low.x, low.y, high.x, high.y)

    def record_tab(label: str, *args: Any, **kwargs: Any) -> tuple[bool, bool]:
        result = begin_tab(label, *args, **kwargs)
        if label.endswith("###editor_tab_gos"):
            tabs.append(rect())
        return result

    def record_button(label: str, *args: Any, **kwargs: Any) -> bool:
        pressed = button(label, *args, **kwargs)
        if label == "Show Addresses Beside":
            buttons.append(rect())
        return pressed

    monkeypatch.setattr(imgui, "begin_tab_item", record_tab)
    monkeypatch.setattr(imgui, "button", record_button)
    shell.open("editor")
    for _ in range(3):
        frame(shell, 1600)
    click(shell, tabs[-1], 1600)
    frame(shell, 1600)
    assert buttons
    before = shell.state()["tabs"]
    click(shell, buttons[-1], 1600)
    buttons.clear()
    frame(shell, 1600)
    assert not buttons
    assert shell.state()["left_stack"]["panels"] == ["groupAddresses"]
    assert shell.state()["tabs"] == before


@pytest.mark.usefixtures("context")
@pytest.mark.parametrize("width", [400, 1600])
def test_connection_popup_is_below_the_top_bar_and_opens_connection_settings(
    app: ShellApp,
    monkeypatch: pytest.MonkeyPatch,
    width: int,
) -> None:
    from editor_gui.plugins.connection.strings import S as Connection

    from editor_shell.widgets import shell_topbar

    shell = app.shell
    button = imgui.button
    render_menu = app.render_shell_menu
    popup: list[tuple[float, float]] = []
    notice: list[tuple[float, float, float, float]] = []
    pages: list[str] = []

    def record_menu(action: MenuAction) -> None:
        pos, size = imgui.get_window_pos(), imgui.get_window_size()
        popup.append((pos.x + size.x, pos.y))
        render_menu(action)

    def record_button(label: str, *args: Any) -> bool:
        pressed = button(label, *args)
        if (
            " ".join(label.partition("###")[0].split())
            == Connection.STATUS_WRITES_BLOCKED_HINT
        ):
            low, high = imgui.get_item_rect_min(), imgui.get_item_rect_max()
            notice.append((low.x, low.y, high.x, high.y))
        return pressed

    monkeypatch.setattr(app, "render_shell_menu", record_menu)
    monkeypatch.setattr(imgui, "button", record_button)
    plugin = app._connection_plugin  # pyright: ignore[reportPrivateUsage]
    monkeypatch.setattr(plugin, "_render_gateway_picker", lambda: None)
    window = app._settings_window  # pyright: ignore[reportPrivateUsage]
    monkeypatch.setattr(window, "open", pages.append)
    app.block_bus_writes_this_start()
    frame(shell, width)
    click(shell, shell_topbar.rects()["pill"], width)
    for _ in range(3):
        frame(shell, width)
    right, top = popup[-1]
    assert width - 12 <= right <= width
    assert top >= max(rect[3] for rect in shell_topbar.rects().values())
    assert notice
    click(shell, notice[-1], width)
    assert pages == ["connection"]
    frame(shell, width)
    assert not imgui.get_current_context().open_popup_stack


@pytest.mark.usefixtures("context")
def test_narrow_inspector_keeps_the_device_fields_readable(
    app: ShellApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    from editor_gui.plugins.project.ui.configure import ConfigurePanel

    from xknxeditor.app.device import Device

    widths: list[float] = []

    def address(panel: ConfigurePanel, device: Device) -> None:
        widths.append(imgui.get_content_region_avail().x)

    monkeypatch.setattr(ConfigurePanel, "_address_input", address)
    render = next(p.render_bound for p in app.panels() if p.name == "device")
    assert render is not None
    imgui.get_style().font_size_base = 16
    imgui.get_style().font_scale_main = 1.25
    imgui.new_frame()
    imgui.set_next_window_size(imgui.ImVec2(300, 680))
    imgui.begin("Inspector")
    render(("device", str(app.project_service.devices[0].node_id)))
    imgui.end()
    imgui.render()
    assert widths and widths[0] > 260


@pytest.mark.usefixtures("context")
def test_long_programming_scope_stays_inside_a_phone_panel(
    app: ShellApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    from editor_gui.plugins.project.ui import configure

    remaining: list[float] = []

    def combo(label: str, current: int, choices: list[str]) -> tuple[bool, int]:
        remaining.append(imgui.get_content_region_avail().x - imgui.calc_item_width())
        return False, current

    monkeypatch.setattr(configure.ConfigurePanel, "_scope_combo_width", lambda _: 380.0)
    monkeypatch.setattr(configure, "combo", combo)
    imgui.new_frame()
    imgui.set_next_window_size(imgui.ImVec2(380, 600))
    imgui.begin("Phone")
    panel = app._project_plugin._configure_panel  # pyright: ignore[reportPrivateUsage]
    panel.render_programming(app.project_service.devices[0])
    imgui.end()
    imgui.render()
    assert remaining and min(remaining) >= 0


@pytest.mark.usefixtures("context")
def test_edit_target_labels_fit_a_narrow_split(
    app: ShellApp, linked_demo: tuple[list[int], int]
) -> None:
    imgui.get_style().font_size_base = 16
    imgui.new_frame()
    imgui.set_next_window_size(imgui.ImVec2(240, 680))
    imgui.begin("Split")
    available = imgui.get_content_region_avail().x
    panel = app._project_plugin._configure_panel  # pyright: ignore[reportPrivateUsage]
    imgui.begin_group()
    panel._render_edit_targets(app.project_service.devices[0], [])  # pyright: ignore[reportPrivateUsage]
    imgui.end_group()
    width = imgui.get_item_rect_size().x
    imgui.end()
    imgui.render()
    assert 0 < width <= available


@pytest.mark.usefixtures("context")
@pytest.mark.parametrize("interruption", ["switch_lists", "reopen_project"])
def test_interrupted_device_clicks_leave_a_preview(
    app: ShellApp, monkeypatch: pytest.MonkeyPatch, interruption: str
) -> None:
    from editor_gui.plugins.project.ui import topology

    from editor_shell.tests.support import Rect

    rows: list[Rect] = []
    node = topology.tree_node

    def tree(label: str, flags: int = 0) -> bool:
        opened = node(label, flags)
        if "##dev" in label:
            low, high = imgui.get_item_rect_min(), imgui.get_item_rect_max()
            rows.append((low.x, low.y, high.x, high.y))
        return opened

    monkeypatch.setattr(topology, "tree_node", tree)
    shell = app.shell
    app.project_service.selected_device = None
    for _ in range(3):
        frame(shell, 1600)
    click(shell, rows[-1], 1600)
    frame(shell, 1600)
    assert len(shell.tabs.tabs) == 1
    original = shell.tabs.tabs[0]
    assert not original.pinned
    if interruption == "reopen_project":
        project = app.project_service
        path = project.path
        assert path is not None
        project.close()
        project.open(path)
    else:
        click(shell, shell.rects["left_rail:buildings"], 1600)
        click(shell, shell.rects["left_rail:devices"], 1600)
    rows.clear()
    for _ in range(3):
        frame(shell, 1600)
    click(shell, rows[-1], 1600)
    frame(shell, 1600)
    assert len(shell.tabs.tabs) == 1
    assert shell.tabs.tabs[0].key == original.key
    assert not shell.tabs.tabs[0].pinned
