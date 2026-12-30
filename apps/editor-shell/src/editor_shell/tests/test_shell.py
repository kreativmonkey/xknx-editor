"""The shell: workspaces and their sidebars, the views registry, hosted panels in tabs, focus
requests, the empty state, the layouts at 1000 and 600 px and what it keeps in the settings."""

from __future__ import annotations

from itertools import pairwise
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import editor_gui
import pytest
from editor_gui import web
from editor_gui.strings import get_locale, set_locale
from editor_gui.web.touch import ImGuiTouchUi, TouchGestures
from imgui_bundle import imgui

from editor_shell.focus import FocusRouter
from editor_shell.host import (
    FocusRequest,
    PanelDefinition,
)
from editor_shell.shell import Shell, workspaces
from editor_shell.strings import S
from editor_shell.tests.support import (
    PANEL_NAMES,
    Host,
    _native,
    center,
    click,
    frame,
    tap,
)
from editor_shell.tests.support import context as context
from editor_shell.tests.support import data_dir as data_dir
from editor_shell.views import (
    HostedPanel,
    panel_key,
    registry,
    split_key,
)
from editor_shell.widgets import shell_topbar
from editor_shell.widgets import sidebar as sidebar_module
from editor_shell.widgets import splitter as splitter_module
from xknxeditor.app import settings

Rect = tuple[float, float, float, float]


def test_every_panel_is_reachable_through_a_workspace_or_all_panels() -> None:
    host = Host()
    views = registry(host.panels(), ())
    reachable: set[str] = set()
    for workspace in workspaces.WORKSPACES:
        for group in workspaces.sidebar_groups(workspace, views):
            reachable.update(item.id for item in group.items)
    assert set(PANEL_NAMES) - {"operations"} <= reachable
    everything = workspaces.workspace(workspaces.ALL_PANELS)
    listed = {
        item.id
        for group in workspaces.sidebar_groups(everything, views)
        for item in group.items
    }
    assert listed == set(PANEL_NAMES) - {"operations"}


def test_the_workspaces_list_the_views_of_the_spec() -> None:
    views = registry(Host().panels(), ())

    def items(workspace_id: str) -> list[str]:
        workspace = workspaces.workspace(workspace_id)
        return [
            item.id
            for group in workspaces.sidebar_groups(workspace, views)
            for item in group.items
        ]

    assert items("planning") == [
        "devices",
        "group_addresses",
        "buildings",
        "bus_diagram",
        "mass_linker",
        "cockpit",
        "tools",
        "catalog",
        "health",
        "history",
    ]
    assert items("commissioning") == [
        "devices",
        "cockpit",
        "connection",
        "group_monitor",
        "health",
    ]
    assert items("diagnostics") == [
        "group_monitor",
        "bus_monitor",
        "timeline",
        "health",
        "devices",
        "recover",
    ]
    assert items("handover") == [
        "project_info",
        "export_signing",
        "backups",
        "keyring",
        "home_assistant",
    ]
    labels = [w.label() for w in workspaces.WORKSPACES]
    assert labels == [
        "Planning",
        "Commissioning",
        "Diagnostics & Service",
        "Handover",
        "All Panels",
    ]


def test_a_workspace_skips_views_the_app_does_not_have() -> None:
    views = registry(Host(("topology", "catalog")).panels(), ())
    planning = workspaces.workspace("planning")
    ids = [i.id for g in workspaces.sidebar_groups(planning, views) for i in g.items]
    assert ids == ["catalog"]
    # No group is left empty.
    assert all(g.items for g in workspaces.sidebar_groups(planning, views))


def test_an_unknown_workspace_falls_back_to_planning() -> None:
    assert workspaces.workspace("fancy").id == "planning"


def test_a_native_view_takes_the_place_of_the_panel_it_replaces() -> None:
    views = registry(Host().panels(), (_native(),))
    planning = workspaces.workspace("planning")
    ids = [i.id for g in workspaces.sidebar_groups(planning, views) for i in g.items]
    assert ids[1] == "ga_native"
    everything = workspaces.workspace(workspaces.ALL_PANELS)
    listed = [
        i.id for g in workspaces.sidebar_groups(everything, views) for i in g.items
    ]
    assert "group_addresses" not in listed and "ga_native" not in listed
    assert isinstance(views["topology"], HostedPanel)
    assert views["topology"].panel_name == "topology"


def test_tab_keys() -> None:
    assert panel_key("catalog") == "panel:catalog"
    assert split_key("panel:catalog") == ("panel", "catalog")
    assert split_key("group_address:12") == ("group_address", "12")


# --- the focus router --------------------------------------------------------


def test_the_focus_router_opens_the_panel_asked_for() -> None:
    opened: list[FocusRequest] = []
    router = FocusRouter(opened.append)
    request = FocusRequest("editor", ("device", "7"))
    router.route(request)
    assert opened == [request]


@pytest.mark.usefixtures("context")
def test_a_focus_request_opens_and_activates_its_tab() -> None:
    host = Host()
    shell = Shell(host)
    host.select("device", "7")
    host.requests = [FocusRequest("editor")]
    frame(shell)
    assert shell.tabs.active == panel_key("editor", ("device", "7"))
    host.requests = [FocusRequest("catalog"), FocusRequest("editor")]
    frame(shell)
    assert [(t.key, t.pinned) for t in shell.tabs.tabs] == [
        ("panel:editor:device:7", False)
    ]
    assert shell.tabs.active == "panel:editor:device:7"


@pytest.mark.usefixtures("context")
@pytest.mark.parametrize("gesture", ["double-click", "double-tap", "pin", "enter"])
def test_a_kept_preview_survives_the_next_selection(gesture: str) -> None:
    host = Host()
    shell = Shell(host)
    io = imgui.get_io()
    io.config_flags |= imgui.ConfigFlags_.nav_enable_keyboard
    width = 400 if gesture == "double-tap" else 1280
    web._touch[0] = gesture == "double-tap"  # pyright: ignore[reportPrivateUsage]
    host.select("device", "7")
    host.requests.append(FocusRequest("editor"))
    frame(shell, width)
    frame(shell, width)
    geometry = shell.tabs.geometry["panel:editor:device:7"]
    assert not shell.tabs.tabs[0].pinned
    if gesture == "double-tap":
        touch = TouchGestures(ImGuiTouchUi(io))
        tap(shell, touch, geometry.body, width)
        assert not shell.tabs.tabs[0].pinned
        tap(shell, touch, geometry.body, width)
    elif gesture == "double-click":
        click(shell, geometry.body)
        assert not shell.tabs.tabs[0].pinned
        click(shell, geometry.body)
    elif gesture == "pin":
        assert geometry.pin is not None
        click(shell, geometry.pin)
    else:
        click(shell, geometry.body)
        io.add_key_event(imgui.Key.enter, True)
        frame(shell)
        io.add_key_event(imgui.Key.enter, False)
        frame(shell)
    assert shell.tabs.tabs[0].pinned
    host.requests.append(FocusRequest("catalog"))
    frame(shell, width)
    assert [(tab.key, tab.pinned) for tab in shell.tabs.tabs] == [
        ("panel:editor:device:7", True),
        ("panel:catalog", False),
    ]


@pytest.mark.usefixtures("context")
def test_history_buttons_and_shortcuts() -> None:
    from editor_shell.widgets import shell_topbar

    host = Host()
    shell = Shell(host)
    io = imgui.get_io()
    io.config_flags |= imgui.ConfigFlags_.nav_enable_keyboard
    shell.open("catalog")
    shell.open("health")
    frame(shell)
    frame(shell)
    assert shell.state()["can_go_back"] and not shell.state()["can_go_forward"]
    click(shell, shell_topbar.rects()["forward"])
    assert shell.tabs.active == "panel:health"
    click(shell, shell_topbar.rects()["back"])
    assert shell.tabs.active == "panel:catalog"

    io.add_key_event(imgui.Key.mod_alt, True)
    io.add_key_event(imgui.Key.right_arrow, True)
    frame(shell)
    io.add_key_event(imgui.Key.right_arrow, False)
    io.add_key_event(imgui.Key.mod_alt, False)
    frame(shell)
    assert shell.tabs.active == "panel:health"
    click(shell, shell_topbar.rects()["back"], button=3)
    assert shell.tabs.active == "panel:catalog"
    click(shell, shell_topbar.rects()["back"], button=3)
    assert not shell.state()["can_go_back"]
    assert shell.tabs.active == "panel:catalog"
    click(shell, shell_topbar.rects()["back"])
    assert shell.tabs.active == "panel:catalog"
    host.project_service.generation += 1
    frame(shell)
    assert not shell.state()["can_go_forward"]


@pytest.mark.usefixtures("context")
def test_navigation_controls_fit_a_touch_phone() -> None:
    from editor_shell.widgets import shell_topbar

    web._touch[0] = True  # pyright: ignore[reportPrivateUsage]
    shell = Shell(Host())
    frame(shell, 320)
    rects = shell_topbar.rects()
    for name in (
        "back",
        "forward",
        "nav",
        "workspace",
        "menu",
        "search",
        "pill",
        "settings",
    ):
        left, top, right, bottom = rects[name]
        assert 0 <= left < right <= 320
        assert right - left >= 44 and bottom - top >= 44
        for other in rects.keys() - {name}:
            x0, y0, x1, y1 = rects[other]
            assert right <= x0 or x1 <= left or bottom <= y0 or y1 <= top


def test_navigation_history_skips_a_deleted_preview(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    host = Host()
    shell = Shell(host, natives=(_native(),))
    for ref in ("1", "2", "3"):
        shell.open_object("group_address", ref, ref, pin=False)
    monkeypatch.setattr(host, "selection_exists", lambda _kind, ref: ref != "2")
    shell.navigate("back")
    assert [(tab.key, tab.pinned) for tab in shell.tabs.tabs] == [
        ("group_address:1", False)
    ]
    assert host.selection() == ("group_address", "1")
    shell.navigate("forward")
    assert shell.tabs.active == "group_address:3"


def test_navigation_history_retains_50_locations(data_dir: Path) -> None:
    shell = Shell(Host(), natives=(_native(),))
    for index in range(51):
        shell.open_object("group_address", str(index), str(index), pin=False)
    shell.open_object("group_address", "50", "50", pin=False)
    for _ in range(49):
        shell.navigate("back")
    assert shell.tabs.active == "group_address:1"
    assert not shell.state()["can_go_back"]


def test_history_restores_the_concrete_monitor_mode(data_dir: Path) -> None:
    host = Host()
    shell = Shell(host)
    shell.set_workspace("diagnostics")
    shell.open("catalog")
    shell.open("group_monitor")
    shell.open("bus_monitor")
    shell.navigate("back")
    assert shell.tabs.active == "panel:monitor"
    assert shell.state()["current_view"] == "group_monitor"
    shell.navigate("forward")
    assert shell.state()["current_view"] == "bus_monitor"


def test_history_reports_no_destination_when_all_ancestors_are_deleted(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    host = Host()
    host.is_open = False
    shell = Shell(host, natives=(_native(),))
    shell.state()
    host.is_open = True
    for ref in ("1", "2", "3"):
        shell.open_object("group_address", ref, ref, pin=False)
    monkeypatch.setattr(host, "selection_exists", lambda _kind, ref: ref == "3")
    assert not shell.state()["can_go_back"]
    shell.navigate("back")
    assert shell.tabs.active == "group_address:3"


@pytest.mark.usefixtures("context")
@pytest.mark.parametrize("native_mac", [False, True])
def test_tab_shortcuts_follow_strip_order_and_respect_text_entry(
    monkeypatch: pytest.MonkeyPatch,
    native_mac: bool,
) -> None:
    host = Host()
    input_rect: Rect | None = None

    def render() -> None:
        nonlocal input_rect
        imgui.input_text("Name", "")
        low, high = imgui.get_item_rect_min(), imgui.get_item_rect_max()
        input_rect = low.x, low.y, high.x, high.y

    panels = [
        PanelDefinition(panel.name, panel.label, panel.dock, render)
        if panel.name == "catalog"
        else panel
        for panel in host.panels()
    ]
    monkeypatch.setattr(host, "panels", lambda: panels)
    shell = Shell(host)
    io = imgui.get_io()
    io.config_flags |= imgui.ConfigFlags_.nav_enable_keyboard
    io.config_mac_osx_behaviors = native_mac
    modifier = imgui.Key.mod_super if native_mac else imgui.Key.mod_ctrl
    for key in ("catalog", "health", "history"):
        shell.open(key, pin=True)
    shell.move_tab("panel:history", 0)
    frame(shell)
    frame(shell)
    click(shell, shell.tabs.geometry["panel:history"].body)

    def chord(key: imgui.Key, *, shift: bool = False) -> None:
        keys = [modifier, imgui.Key.mod_shift, key] if shift else [modifier, key]
        for entry in keys:
            io.add_key_event(entry, True)
        frame(shell)
        for entry in reversed(keys):
            io.add_key_event(entry, False)
        frame(shell)

    chord(imgui.Key.tab)
    assert shell.tabs.active == "panel:catalog"
    chord(imgui.Key.tab, shift=True)
    assert shell.tabs.active == "panel:history"
    chord(imgui.Key.page_up)
    assert shell.tabs.active == "panel:health"
    chord(imgui.Key.page_down)
    assert shell.tabs.active == "panel:history"
    chord(imgui.Key.w)
    assert [tab.key for tab in shell.tabs.tabs] == ["panel:catalog", "panel:health"]
    assert shell.tabs.active == "panel:catalog"
    assert input_rect is not None
    click(shell, input_rect)
    frame(shell)
    assert io.want_text_input
    chord(imgui.Key.w)
    assert shell.tabs.active == "panel:catalog"


@pytest.mark.usefixtures("context")
@pytest.mark.parametrize(
    ("keys", "mouse"),
    [
        ((imgui.Key.mod_ctrl, imgui.Key.tab), None),
        ((imgui.Key.mod_ctrl, imgui.Key.mod_shift, imgui.Key.tab), None),
        ((imgui.Key.mod_ctrl, imgui.Key.page_up), None),
        ((imgui.Key.mod_ctrl, imgui.Key.page_down), None),
        ((imgui.Key.mod_alt, imgui.Key.left_arrow), None),
        ((imgui.Key.mod_alt, imgui.Key.right_arrow), None),
        ((imgui.Key.mod_ctrl, imgui.Key.w), None),
        ((), 3),
        ((), 4),
    ],
    ids=[
        "next-tab",
        "previous-tab",
        "page-up",
        "page-down",
        "alt-left",
        "alt-right",
        "close",
        "mouse-x1",
        "mouse-x2",
    ],
)
def test_shell_shortcuts_leave_active_text_input_alone(
    monkeypatch: pytest.MonkeyPatch, keys: tuple[imgui.Key, ...], mouse: int | None
) -> None:
    host = Host()
    input_rect: Rect | None = None

    def render() -> None:
        nonlocal input_rect
        imgui.input_text("Name", "Two words")
        low, high = imgui.get_item_rect_min(), imgui.get_item_rect_max()
        input_rect = low.x, low.y, high.x, high.y

    panels = [
        PanelDefinition(panel.name, panel.label, panel.dock, render)
        if panel.name == "catalog"
        else panel
        for panel in host.panels()
    ]
    monkeypatch.setattr(host, "panels", lambda: panels)
    shell = Shell(host)
    io = imgui.get_io()
    io.config_flags |= imgui.ConfigFlags_.nav_enable_keyboard
    for name in ("health", "catalog", "history"):
        shell.open(name)
    shell.navigate("back")
    frame(shell)
    frame(shell)
    assert input_rect is not None
    click(shell, input_rect)
    frame(shell)
    assert io.want_text_input
    state = shell.state()
    assert state["active_tab"] == "panel:catalog"
    assert state["can_go_back"] and state["can_go_forward"]

    if mouse is not None:
        click(shell, input_rect, button=mouse)
    else:
        for key in keys:
            io.add_key_event(key, True)
        frame(shell)
        for key in reversed(keys):
            io.add_key_event(key, False)
        frame(shell)
    assert shell.state() == state
    assert io.want_text_input


# --- hosting panels ----------------------------------------------------------


@pytest.mark.usefixtures("context")
def test_sidebar_views_replace_one_preview_and_stay_in_history() -> None:
    shell = Shell(Host())
    shell.set_workspace("all_panels")
    frame(shell, height=950)
    views = ("logger", "monitor", "health", "comment", "catalog")
    for view in views:
        click(shell, shell.rects[f"left_rail:{view}"], height=950)
        assert [(tab.key, tab.pinned) for tab in shell.tabs.tabs] == [
            (panel_key(view), False)
        ]
    for direction, destinations in (
        ("back", reversed(views[:-1])),
        ("forward", iter(views[1:])),
    ):
        for view in destinations:
            shell.navigate(direction)
            assert shell.tabs.active == panel_key(view)
            assert [(tab.key, tab.pinned) for tab in shell.tabs.tabs] == [
                (panel_key(view), False)
            ]


@pytest.mark.usefixtures("context")
@pytest.mark.parametrize("width", [1280, 400], ids=["mouse", "touch"])
def test_double_activation_of_sidebar_entry_keeps_its_preview(width: int) -> None:
    from editor_shell.widgets import shell_topbar

    shell = Shell(Host())
    web._touch[0] = width == 400  # pyright: ignore[reportPrivateUsage]
    frame(shell, width)
    if width == 400:
        touch = TouchGestures(ImGuiTouchUi(imgui.get_io()))
        tap(shell, touch, shell_topbar.rects()["nav"], width)
        row = sidebar_module.item_rects()["catalog"]
        tap(shell, touch, row, width)
        assert not shell.tabs.tabs[0].pinned
        tap(shell, touch, row, width)
        assert not shell.nav_open
    else:
        row = shell.rects["left_rail:catalog"]
        click(shell, row, width)
        assert not shell.tabs.tabs[0].pinned
        click(shell, row, width)
    assert [(tab.key, tab.pinned) for tab in shell.tabs.tabs] == [
        ("panel:catalog", True)
    ]


@pytest.mark.usefixtures("context")
def test_native_sidebar_view_keeps_the_hosted_preview() -> None:
    shell = Shell(Host(), natives=(_native(),))
    frame(shell)
    click(shell, shell.rects["left_rail:catalog"])
    click(shell, shell.rects["left_rail:ga_native"])
    assert [(tab.key, tab.pinned) for tab in shell.tabs.tabs] == [
        ("panel:catalog", False)
    ]
    frame(shell)
    assert "list" in shell.rects
    assert shell.state()["left_stack"]["panels"] == ["ga_native"]


@pytest.mark.usefixtures("context")
def test_a_hosted_panel_is_drawn_in_a_child_of_the_shell() -> None:
    host = Host()
    shell = Shell(host)
    frame(shell)
    click(shell, shell.rects["left_rail:catalog"])
    assert shell.tabs.active == "panel:catalog"
    host.drawn.clear()
    frame(shell)
    assert [entry[0] for entry in host.drawn] == ["topology", "catalog"]
    name, window, flags = host.drawn[-1]
    assert name == "catalog"
    assert window.startswith("###shell/")
    assert flags & imgui.WindowFlags_.child_window
    # Only the active tab's panel is drawn.
    shell.open(panel_key("editor", ("device", "7")))
    host.drawn.clear()
    frame(shell)
    assert host.drawn[-1][0] == "editor"


@pytest.mark.usefixtures("context")
def test_inspector_hosts_device_properties_with_one_page_row(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    host = Host()
    host.select("device", "7")
    shell = Shell(host)
    shell.open("panel:editor:device:7")
    buttons: dict[str, Rect] = {}
    button = imgui.button

    def record(label: str, size: imgui.ImVec2 | None = None) -> bool:
        pressed = button(label) if size is None else button(label, size)
        if "###inspector_" in label:
            low, high = imgui.get_item_rect_min(), imgui.get_item_rect_max()
            buttons[label.partition("###inspector_")[2]] = (
                low.x,
                low.y,
                high.x,
                high.y,
            )
        return pressed

    monkeypatch.setattr(imgui, "button", record)
    frame(shell, 1600)
    assert [entry[0] for entry in host.drawn] == ["topology", "editor", "device"]
    assert list(buttons) == ["device", "manufacturer", "comment"]
    assert len({rect[1] for rect in buttons.values()}) == 1
    click(shell, buttons["manufacturer"], 1600)
    host.drawn.clear()
    frame(shell, 1600)
    assert [entry[0] for entry in host.drawn] == ["topology", "editor", "manufacturer"]

    shell.set_workspace("commissioning")
    shell.activate_device(7, pin=False)
    frame(shell, 1600)
    assert shell.tabs.active == "panel:device:device:7"
    assert shell.state()["inspector"]["pages"] == ("manufacturer", "comment")


@pytest.mark.usefixtures("context")
def test_inspector_uses_the_same_bound_object_as_the_editor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    host = Host()
    shell = Shell(host)
    shell.open_panel("editor", selection=("device", "7"), pin=True)
    host.select("device", "8")
    seen: list[tuple[str | None, tuple[str, str] | None]] = []
    prop = next(panel for panel in host.panels() if panel.name == "device")

    def render_bound(selection: tuple[str, str]) -> bool:
        seen.append((shell.tabs.active, selection))
        return False

    monkeypatch.setattr(prop, "render_bound", render_bound)
    selected = host.selected.copy()
    frame(shell, 1600)
    assert seen == [("panel:editor:device:7", ("device", "7"))]
    assert host.selected == selected
    assert host.selection() == ("device", "8")
    frame(shell, 1600)
    assert seen[-1] == ("panel:editor:device:8", ("device", "8"))


@pytest.mark.usefixtures("context")
def test_inspector_for_a_space_reuses_the_existing_details_panel() -> None:
    host = Host()
    host.select("space", "2")
    shell = Shell(host)
    shell.open("buildings")
    frame(shell, 1600)
    assert [entry[0] for entry in host.drawn] == ["buildings", "device"]
    assert shell.state()["inspector"]["pages"] == ("device", "comment")
    panel_ids = {"device", "manufacturer", "comment"}
    for workspace in workspaces.WORKSPACES:
        shown = {
            item.id
            for group in workspaces.sidebar_groups(workspace, shell.views())
            for item in group.items
        }
        assert shown & panel_ids == (
            panel_ids if workspace.id == "all_panels" else set()
        )


@pytest.mark.usefixtures("context")
def test_inspector_visibility_is_persisted_per_workspace() -> None:
    shell = Shell(Host())
    shell.open("catalog")
    assert shell.state()["inspector"]["visible"]
    shell.set_inspector(visible=False)
    shell.set_workspace("diagnostics")
    shell.set_inspector(visible=True)
    assert shell.state()["inspector"]["visible"]
    shell.set_workspace("planning")
    assert not shell.state()["inspector"]["visible"]
    restored = Shell(Host())
    assert not restored.state()["inspector"]["visible"]
    restored.set_workspace("diagnostics")
    assert restored.state()["inspector"]["visible"]


@pytest.mark.usefixtures("context")
def test_inspector_opens_as_a_narrow_full_screen_sheet() -> None:
    shell = Shell(Host())
    shell.open("catalog")
    frame(shell, 400)
    assert not shell.state()["inspector"]["visible"]
    shell.set_inspector(visible=True)
    frame(shell, 400)
    sheet = next(
        window
        for window in imgui.get_current_context().windows
        if window.active and window.name == "###xknx_inspector_sheet"
    )
    assert sheet.pos.x == 0 and sheet.size.x == 400
    state = shell.state()["inspector"]
    assert state["visible"] and state["page"] is None


@pytest.mark.usefixtures("context")
def test_a_panel_tab_is_one_tab_across_workspaces() -> None:
    host = Host()
    shell = Shell(host)
    shell.open("health")
    shell.set_workspace("diagnostics")
    shell.open("health")
    assert [t.key for t in shell.tabs.tabs] == ["panel:health"]
    assert not shell.tabs.tabs[0].pinned


@pytest.mark.usefixtures("context")
def test_switching_back_to_a_workspace_keeps_the_current_preview() -> None:
    shell = Shell(Host())
    shell.open("catalog")
    shell.set_workspace("diagnostics")
    shell.open("health")
    shell.set_workspace("planning")
    assert shell.tabs.active == "panel:health"
    assert shell.view == "health"
    shell.set_workspace("diagnostics")
    assert shell.view == "health"
    assert [(tab.key, tab.pinned) for tab in shell.tabs.tabs] == [
        ("panel:health", False)
    ]


@pytest.mark.usefixtures("context")
def test_sidebar_tracks_the_visible_monitor_tab_across_workspaces(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from editor_gui.plugins.monitor.ui import MonitorPanel

    import editor_shell.shell as shell_module
    from editor_shell.app import ShellApp
    from xknxeditor.app.plugins.connection.service import ConnectionService
    from xknxeditor.app.plugins.monitor.formatting import ProjectIndex
    from xknxeditor.app.plugins.monitor.service import MonitorKind, MonitorService

    connection = ConnectionService()
    panel = MonitorPanel(MonitorService(connection), connection, list, ProjectIndex)

    class MonitorHost(Host):
        _monitor_plugin = SimpleNamespace(panel=panel)
        monitor_destination = ShellApp.monitor_destination

    host = MonitorHost()
    next(p for p in host.panels() if p.name == "monitor").render = panel.render
    bus_tab: Rect | None = None
    begin_tab_item = imgui.begin_tab_item
    marked: list[str] = []
    sidebar = shell_module.sidebar

    def record_tab(label: str, *args: Any, **kwargs: Any) -> tuple[bool, bool]:
        nonlocal bus_tab
        result = begin_tab_item(label, *args, **kwargs)
        if label.endswith("###mon_tab_bus"):
            low, high = imgui.get_item_rect_min(), imgui.get_item_rect_max()
            bus_tab = (low.x, low.y, high.x, high.y)
        return result

    def record_sidebar(groups: Any, current: str, *args: Any, **kwargs: Any) -> Any:
        marked.append(current)
        return sidebar(groups, current, *args, **kwargs)

    monkeypatch.setattr(imgui, "begin_tab_item", record_tab)
    monkeypatch.setattr(shell_module, "sidebar", record_sidebar)
    shell = Shell(host)
    shell.set_workspace("diagnostics")
    shell.open("monitor")
    frame(shell, 800)
    frame(shell, 800)
    assert marked[-1] == "group_monitor"
    assert bus_tab is not None
    click(shell, bus_tab, 800)
    frame(shell, 800)
    assert panel.current_tab == MonitorKind.BUS.value
    assert shell.state()["current_view"] == marked[-1] == "bus_monitor"
    shell.set_workspace("planning")
    frame(shell, 800)
    assert shell.state()["current_view"] == marked[-1] == ""
    shell.set_workspace("diagnostics")
    frame(shell, 800)
    assert shell.state()["current_view"] == marked[-1] == "bus_monitor"


@pytest.mark.usefixtures("context")
def test_a_failing_hosted_panel_is_reported(caplog: pytest.LogCaptureFixture) -> None:
    from editor_gui.draw_guard import guarded

    host = Host()
    host.failing.add("catalog")
    panel = next(p for p in host.panels() if p.name == "catalog")
    panel.render = guarded("panel catalog", panel.render)
    shell = Shell(host)
    shell.open("catalog")
    frame(shell)
    frame(shell)
    assert any(getattr(r, "where", "") == "panel catalog" for r in caplog.records)


@pytest.mark.usefixtures("context")
def test_activating_an_object_tab_selects_its_object() -> None:
    host = Host()
    shell = Shell(host, natives=(_native(),))
    shell.open_object("group_address", "12", "Light", pin=True)
    assert host.selected == [("group_address", "12")]
    shell.open(panel_key("catalog"))
    frame(shell)
    host.selected.clear()
    click(shell, shell.tabs.geometry["group_address:12"].body)
    assert shell.tabs.active == "group_address:12"
    assert host.selected == [("group_address", "12")]


@pytest.mark.usefixtures("context")
def test_activating_a_panel_tab_marks_its_view_in_the_sidebar() -> None:
    shell = Shell(Host())
    shell.open("catalog", pin=True)
    shell.open("health")
    frame(shell)
    click(shell, shell.tabs.geometry["panel:catalog"].body)
    assert shell.view == "catalog"


# --- the empty state ---------------------------------------------------------


@pytest.mark.usefixtures("context")
def test_closing_the_project_closes_the_tabs_and_shows_the_empty_state() -> None:
    host = Host()
    shell = Shell(host)
    shell.open("catalog")
    shell.open("health")
    frame(shell)
    host.is_open = False
    host.project_service.generation += 1
    frame(shell)
    assert shell.tabs.tabs == []
    assert "open" in shell.rects and "new" in shell.rects
    host.drawn.clear()
    click(shell, shell.rects["open"])
    click(shell, shell.rects["new"])
    assert host.calls[-2:] == ["open", "new"]
    assert host.drawn == []


@pytest.mark.usefixtures("context")
def test_opening_from_empty_routes_editor_focus_after_reset() -> None:
    host = Host()
    host.is_open = False
    shell = Shell(host)
    frame(shell)
    host.is_open = True
    host.project_service.generation += 1
    host.select("device", "7")
    host.requests.append(FocusRequest("editor"))
    frame(shell)
    assert shell.tabs.active == "panel:editor:device:7"
    assert host.drawn[-1][0] == "editor"


@pytest.mark.usefixtures("context")
def test_reopening_the_same_path_drops_old_tabs() -> None:
    host = Host()
    shell = Shell(host)
    shell.open("catalog")
    frame(shell)
    host.project_service.generation += 1
    frame(shell)
    assert shell.tabs.tabs == []
    assert shell.view == ""


@pytest.mark.usefixtures("context")
def test_empty_state_opens_and_renders_recover_without_a_project() -> None:
    host = Host()
    host.is_open = False
    shell = Shell(host)
    frame(shell)
    click(shell, shell.rects["recover"])
    frame(shell)
    assert host.calls == ["recover"]
    assert shell.tabs.active == "panel:recover"
    assert host.drawn[-1][0] == "recover"
    host.operations = (1, 0)
    frame(shell)
    click(shell, shell.rects["right_rail:operations"])
    frame(shell)
    assert shell.tabs.active == "panel:recover"
    assert host.drawn[-1][0] == "operations"
    host.operations = (0, 0)
    shell.set_layout(right_collapsed=True)
    shell.close("panel:recover")
    frame(shell)
    assert {"new", "open", "recover"} <= shell.rects.keys()


@pytest.mark.usefixtures("context")
def test_phone_empty_actions_fit_and_search_opens_palette() -> None:
    from editor_shell.widgets import shell_topbar

    web._touch[0] = True  # pyright: ignore[reportPrivateUsage]
    host = Host()
    host.is_open = False
    host.status = ("Connection failed", "error")
    shell = Shell(host)
    frame(shell, 320)
    touch = TouchGestures(ImGuiTouchUi(imgui.get_io()))

    for action in ("open", "new", "recover"):
        left, top, right, bottom = shell.rects[action]
        assert 0 <= left < right <= 320
        assert bottom - top >= 44
    search = shell_topbar.rects()["search"]
    assert search[2] - search[0] >= 44
    tap(shell, touch, search, 320)
    assert host.calls == ["palette"]
    tap(shell, touch, shell.rects["recover"], 320)
    assert host.calls == ["palette", "recover"]
    tab = shell.tabs.geometry["panel:recover"]
    assert tab.body[1] >= max(rect[3] for rect in shell_topbar.rects().values())


# --- the layouts -------------------------------------------------------------


@pytest.mark.usefixtures("context")
def test_the_form_follows_exact_widths_in_both_directions() -> None:
    shell = Shell(Host())
    sizes = ((599, "narrow"), (600, "medium"), (999, "medium"), (1000, "wide"))
    for width, expected in (*sizes, *reversed(sizes)):
        frame(shell, width)
        assert shell.form == expected


@pytest.mark.usefixtures("context")
def test_wide_shows_the_activity_rail() -> None:
    shell = Shell(Host())
    frame(shell)
    left, top, right, bottom = shell.rects["left_rail:catalog"]
    assert right - left == bottom - top == 44


@pytest.mark.usefixtures("context")
def test_medium_shows_icons_whose_label_a_long_press_shows() -> None:
    shell = Shell(Host())
    frame(shell, 800)
    left, _top, right, _bottom = sidebar_module.item_rects()["catalog"]
    assert right - left < 60
    click(shell, sidebar_module.item_rects()["catalog"], 800, button=1)
    assert sidebar_module.last_tooltip() == "Catalog"


@pytest.mark.usefixtures("context")
def test_compact_rail_has_separate_44_pixel_touch_targets() -> None:
    web._touch[0] = True  # pyright: ignore[reportPrivateUsage]
    shell = Shell(Host())
    frame(shell, 800)
    rectangles = sorted(sidebar_module.item_rects().values(), key=lambda rect: rect[1])
    for left, top, right, bottom in rectangles:
        assert right - left >= 44 and bottom - top >= 44
        assert right < shell.rects["editor"][0]
    for upper, lower in pairwise(rectangles):
        assert upper[3] <= lower[1]


@pytest.mark.usefixtures("context")
def test_medium_navigation_drawer_shows_reasons_and_opens_actions_by_touch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    web._touch[0] = True  # pyright: ignore[reportPrivateUsage]
    host = Host()
    shell = Shell(host)
    shell.set_workspace("handover")
    reason_drawn = False
    text_disabled = imgui.text_disabled

    def record_reason(text: str) -> None:
        nonlocal reason_drawn
        text_disabled(text)
        if text == S.SHELL_HOME_ASSISTANT_UNAVAILABLE:
            clip = imgui.internal.get_current_window().clip_rect
            low, high = imgui.get_item_rect_min(), imgui.get_item_rect_max()
            reason_drawn = (
                clip.min.x <= low.x < high.x <= clip.max.x
                and clip.min.y <= low.y < high.y <= clip.max.y
            )

    monkeypatch.setattr(imgui, "text_disabled", record_reason)
    frame(shell, 800)
    touch = TouchGestures(ImGuiTouchUi(imgui.get_io()))
    tap(shell, touch, sidebar_module.item_rects()["#toggle"], 800)
    assert shell.nav_open
    assert "#toggle" not in sidebar_module.item_rects()
    assert reason_drawn
    tap(shell, touch, sidebar_module.item_rects()["home_assistant"], 800)
    assert shell.nav_open and host.calls == []
    left, _, right, _ = sidebar_module.item_rects()["backups"]
    assert right - left > 200
    tap(shell, touch, sidebar_module.item_rects()["backups"], 800)
    assert host.calls == ["backups"]
    left, _, right, _ = sidebar_module.item_rects()["backups"]
    assert not shell.nav_open and right - left < 60
    assert shell.expanded


@pytest.mark.usefixtures("context")
def test_narrow_puts_the_navigation_into_a_drawer() -> None:
    from editor_shell.widgets import shell_topbar

    shell = Shell(Host())
    frame(shell, 400)
    assert sidebar_module.item_rects() == {}
    click(shell, shell_topbar.rects()["nav"], 400)
    assert shell.nav_open
    assert "catalog" in sidebar_module.item_rects()
    click(shell, sidebar_module.item_rects()["catalog"], 400)
    io = imgui.get_io()
    io.delta_time = io.mouse_double_click_time + 0.01
    frame(shell, 400)
    assert not shell.nav_open
    assert shell.tabs.active == "panel:catalog"


@pytest.mark.usefixtures("context")
def test_wide_shows_the_list_of_a_native_view_with_a_splitter() -> None:
    shell = Shell(Host(), natives=(_native(),))
    shell.set_inspector(visible=False)
    shell.open("ga_native")
    frame(shell)
    frame(shell)
    assert "list" in shell.rects
    left, _top, right, _bottom = shell.rects["list"]
    assert abs((right - left) - shell.list_width) < 2
    split_left, _t, split_right, _b = splitter_module.last_rect()
    assert split_right - split_left == 44
    assert split_left == right


@pytest.mark.usefixtures("context")
def test_list_width_is_clamped_for_drawing_and_saved_only_after_a_drag() -> None:
    shell = Shell(Host(), natives=(_native(),))
    shell.set_inspector(visible=False)
    shell.open("ga_native")
    shell.set_list_width(520)
    frame(shell, 1800)
    frame(shell, 1000)
    left, _, right, _ = shell.rects["list"]
    assert right - left < 520
    assert shell.list_width == settings.load_settings("app")["shell_list_width"] == 520
    frame(shell, 1800)
    left, _, right, _ = shell.rects["list"]
    assert right - left == 520
    x, y = center(splitter_module.last_rect())
    io = imgui.get_io()
    io.add_mouse_pos_event(x, y)
    frame(shell, 1800)
    io.add_mouse_button_event(0, True)
    frame(shell, 1800)
    io.add_mouse_pos_event(x - 40, y)
    frame(shell, 1800)
    assert settings.load_settings("app")["shell_list_width"] == 520
    io.add_mouse_button_event(0, False)
    frame(shell, 1800)
    assert shell.list_width == settings.load_settings("app")["shell_list_width"] == 480


@pytest.mark.usefixtures("context")
def test_medium_shows_the_list_as_a_drawer() -> None:
    shell = Shell(Host(), natives=(_native(("group_address", "7")),))
    shell.open("ga_native")
    frame(shell, 800)
    assert "list" not in shell.rects
    click(shell, shell.rects["list_button"], 800)
    assert shell.list_open and "list" in shell.rects
    # The scrim beside the drawer closes it.
    click(shell, shell.rects["scrim"], 800)
    assert not shell.list_open


@pytest.mark.usefixtures("context")
def test_narrow_drills_down_from_the_list_to_the_editor_and_back() -> None:
    shell = Shell(Host(), natives=(_native(("group_address", "7")),))
    shell.open("ga_native")
    frame(shell, 400)
    assert "list" in shell.rects and not shell.stacked
    assert not shell.tabs.geometry
    open_rect = shell.rects["list"]
    io = imgui.get_io()
    # The list's "open" button sits at its top left.
    target = (open_rect[0] + 20, open_rect[1] + 30)
    io.add_mouse_pos_event(*target)
    frame(shell, 400)
    io.add_mouse_button_event(0, True)
    frame(shell, 400)
    io.add_mouse_button_event(0, False)
    frame(shell, 400)
    assert shell.stacked and shell.tabs.active == "group_address:7"
    frame(shell, 400)
    assert "list" not in shell.rects
    click(shell, shell.rects["back"], 400)
    frame(shell, 400)
    assert not shell.stacked and "list" in shell.rects


# --- what is kept ------------------------------------------------------------


@pytest.mark.usefixtures("context")
def test_the_workspace_sidebar_and_list_width_are_kept() -> None:
    shell = Shell(Host())
    shell.set_workspace("handover")
    frame(shell)
    click(shell, shell.rects["left_rail_toggle"])
    shell.set_list_width(321.0)
    data = settings.load_settings("app")
    assert data["shell_workspace"] == "handover"
    assert data["shell_stacks"]["handover"]["left"]["collapsed"]
    assert data["shell_list_width"] == 321.0
    again = Shell(Host())
    assert again.workspace == "handover"
    assert not again.expanded
    assert again.list_width == 321.0
    # Tabs are not kept.
    assert again.tabs.tabs == []


@pytest.mark.usefixtures("context")
def test_choosing_a_workspace_in_the_top_bar() -> None:
    from editor_shell.widgets import shell_topbar

    shell = Shell(Host())
    frame(shell)
    click(shell, shell_topbar.rects()["workspace"])
    click(shell, shell_topbar.rects()["workspace:Handover"])
    assert shell.workspace == "handover"


@pytest.mark.usefixtures("context")
def test_the_top_bar_reaches_the_app() -> None:
    from editor_shell.widgets import shell_topbar

    host = Host()
    shell = Shell(host)
    frame(shell)
    click(shell, shell_topbar.rects()["settings"])
    click(shell, shell_topbar.rects()["search"])
    assert host.calls == ["settings", "palette"]
    click(shell, shell_topbar.rects()["menu"])
    frame(shell)
    assert "menu" in host.calls


def test_the_state_tells_workspace_views_and_tabs(data_dir: Path) -> None:
    shell = Shell(Host())
    shell.open("catalog")
    state: dict[str, Any] = shell.state()
    assert state["workspace"] == "planning"
    assert {"id": "all_panels", "label": "All Panels"} in state["workspaces"]
    assert state["views"][0] == {
        "id": "devices",
        "label": "Devices",
        "group": S.SHELL_GROUP_PROJECT,
        "kind": "split",
        "editor_panel": "editor",
    }
    assert state["tabs"] == [
        {"key": "panel:catalog", "title": "Catalog", "pinned": False}
    ]
    assert state["active_tab"] == "panel:catalog"


def test_opening_something_unknown_is_refused(data_dir: Path) -> None:
    shell = Shell(Host())
    with pytest.raises(ValueError, match="fancy"):
        shell.open("fancy")
    with pytest.raises(ValueError, match="fancy"):
        shell.set_workspace("fancy")


@pytest.mark.usefixtures("context")
@pytest.mark.parametrize("gesture", ["click", "enter", "space", "touch"])
def test_the_connection_pill_opens_the_connection_menu(
    monkeypatch: pytest.MonkeyPatch, gesture: str
) -> None:
    from editor_shell.widgets import shell_topbar

    host = Host()
    shell = Shell(host)
    width = 320 if gesture == "touch" else 1280
    web._touch[0] = gesture == "touch"  # pyright: ignore[reportPrivateUsage]
    io = imgui.get_io()
    io.config_flags |= imgui.ConfigFlags_.nav_enable_keyboard
    shell.open("catalog")
    frame(shell, width)
    if gesture == "click":
        click(shell, shell_topbar.rects()["pill"], width)
    elif gesture == "touch":
        touch = TouchGestures(ImGuiTouchUi(io))
        tap(shell, touch, shell_topbar.rects()["pill"], width)
    else:
        button = imgui.invisible_button
        focus = True
        focused = False

        def focus_pill(label: str, size: imgui.ImVec2, flags: int = 0) -> bool:
            nonlocal focus, focused
            if focus and label == "##top_pill":
                imgui.internal.focus_window(imgui.internal.get_current_window())
                imgui.set_keyboard_focus_here()
                focus = False
            pressed = button(label, size, flags)
            if label == "##top_pill":
                focused = imgui.is_item_focused()
            return pressed

        monkeypatch.setattr(imgui, "invisible_button", focus_pill)
        frame(shell, width)
        frame(shell, width)
        assert focused
        key = imgui.Key.enter if gesture == "enter" else imgui.Key.space
        io.add_key_event(key, True)
        frame(shell, width)
        io.add_key_event(key, False)
        frame(shell, width)
    assert "connection" in host.calls
    assert [(tab.key, tab.pinned) for tab in shell.tabs.tabs] == [
        ("panel:catalog", False)
    ]


@pytest.mark.usefixtures("context")
def test_russian_operations_preserve_the_connection_touch_target_at_635(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from editor_gui.plugins.connection.strings import S as CONNECTION

    fonts = Path(editor_gui.__file__).parent / "assets" / "fonts"
    imgui.get_io().fonts.add_font_from_file_ttf(str(fonts / "XKNXSans-Regular.ttf"), 14)
    previous_locale = get_locale()
    set_locale("ru")
    try:
        monkeypatch.setattr(web, "_touch", [True])
        host = Host()
        host.status = (CONNECTION.GW_ERROR, "error")
        shell = Shell(host)
        shell.set_workspace("commissioning")
        frame(shell, 635)
        before = shell_topbar.rects()["pill"]
        host.operations = (1, 1)
        frame(shell, 635)
        rects = shell_topbar.rects()
        left, top, right, bottom = rects["pill"]
        assert right - left >= max(44, before[2] - before[0])
        assert bottom - top >= 44
        assert rects["search"][2] <= left
        assert rects["operations"][0] >= right or rects["operations"][1] >= bottom
        assert rects["operations"][2] <= 635
        assert S.SHELL_OPERATIONS_RUNNING(1) != S.SHELL_OPERATIONS_RUNNING(2)
    finally:
        set_locale(previous_locale)


@pytest.mark.usefixtures("context")
def test_sidebar_menu_and_disabled_reason_are_visible(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    host = Host()
    shell = Shell(host)
    shell.set_workspace("handover")
    reasons: list[str] = []
    tooltip = imgui.set_tooltip

    def record(text: str) -> None:
        reasons.append(text)
        tooltip(text)

    monkeypatch.setattr(imgui, "set_tooltip", record)
    frame(shell)
    click(shell, shell.rects["left_rail:home_assistant"])
    assert any(S.SHELL_HOME_ASSISTANT_UNAVAILABLE in text for text in reasons)
    assert host.calls == []
    click(shell, shell.rects["left_rail:keyring"])
    assert host.calls == ["keyring"]
    assert not shell.tabs.tabs


def test_the_view_cache_follows_language_and_available_panels(data_dir: Path) -> None:
    host = Host()
    shell = Shell(host)
    views, groups = shell.views(), shell.sidebar_groups()
    assert shell.views() is views and shell.sidebar_groups() is groups
    previous = get_locale()
    try:
        set_locale("de")
        assert shell.views() is not views
        assert shell.sidebar_groups() is not groups
        assert shell.views()["devices"].label == "Geräte"
    finally:
        set_locale(previous)
    host._panels = [p for p in host.panels() if p.name != "topology"]  # pyright: ignore[reportPrivateUsage]
    assert "devices" not in shell.views()
    assert all(
        item.id != "devices" for group in shell.sidebar_groups() for item in group.items
    )
    with pytest.raises(ValueError, match="nothing"):
        shell.close("panel:nothing")


@pytest.mark.parametrize("loading", [False, True])
def test_open_project_history_is_baseline_for_preview(loading: bool) -> None:
    host = Host()
    project = host.project_service
    shell = Shell(host)
    shell.open("catalog")
    project.generation += 1
    project.history = lambda: [
        SimpleNamespace(id=1, timestamp=None, reverted=False, download=False)
    ]
    project.loading = loading
    shell.state()
    project.loading = False
    shell.open("catalog")
    project.revision += 1
    shell.state()
    assert not shell.tabs.tabs[-1].pinned


@pytest.mark.usefixtures("context")
def test_lists_and_object_history_are_independent() -> None:
    shell = Shell(Host(), natives=(_native(),))
    frame(shell, 1600)
    shell.open("panel:editor:device:1")
    click(shell, shell.rects["left_rail:ga_native"], 1600)
    assert [(t.key, t.pinned) for t in shell.tabs.tabs] == [
        ("panel:editor:device:1", False)
    ]
    shell.open("tree:ga_native", pin=True)
    shell.open("tree:ga_native", pin=True)
    assert len(shell.tabs.tabs) == 2
    shell.open("buildings")
    shell.activate("panel:editor:device:1")
    shell.navigate("back")
    assert shell.tabs.active == "tree:ga_native"
    assert shell.state()["left_stack"]["panels"] == ["buildings"]
    assert shell.state()["current_view"] == "buildings"
    shell.navigate("forward")
    assert shell.tabs.active == "panel:editor:device:1"
    assert shell.state()["left_stack"]["panels"] == ["buildings"]
    assert shell.state()["current_view"] == "buildings"


@pytest.mark.usefixtures("context")
def test_pin_a_preview_tab_after_a_slow_frame() -> None:
    shell = Shell(Host())
    shell.open("panel:editor:device:7")
    imgui.get_io().delta_time = 0.07
    frame(shell)
    tab = shell.tabs.geometry["panel:editor:device:7"]
    click(shell, tab.body)
    for _ in range(3):
        frame(shell)
    click(shell, tab.body)
    assert shell.tabs.tabs[0].pinned


@pytest.mark.usefixtures("context")
def test_legacy_layout_opens_only_real_tabs() -> None:
    from editor_shell.groups import GroupLayout

    host = Host()
    old = GroupLayout()
    old.open("ga_native", "Group Addresses", pin=True)
    old.open("panel:editor", "Editor", pin=True)
    old.split(1, "right")
    old.open("panel:editor:device:7", "Editor", pin=True)
    settings.save_settings(
        "app",
        {
            "shell_editor_groups": {
                str(host.project_service.path): {"planning": old.to_json()}
            },
            "shell_stacks": {"planning": {"left": {"panels": ["catalog"]}}},
        },
    )
    shell = Shell(host, natives=(_native(),))
    frame(shell, 1600)
    assert shell.state()["left_stack"]["panels"] == ["devices"]
    assert shell.state()["current_view"] == "devices"
    assert [t.title for g in shell.groups.leaves() for t in g.strip.tabs] == ["7"]


def test_alongside_hint_uses_the_browsers_modifier(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(web, "active_hub", SimpleNamespace(client_mac=True))
    assert S.SHELL_STACK_HINT.startswith("Cmd+")


@pytest.mark.usefixtures("context")
def test_editor_without_a_selection_offers_devices_without_an_empty_tab() -> None:
    shell = Shell(Host())
    shell.open("catalog")
    shell.open("editor")
    assert [tab.key for tab in shell.tabs.tabs] == ["panel:catalog"]
    assert shell.state()["left_stack"]["panels"] == ["devices"]


@pytest.mark.usefixtures("context")
def test_rail_labels_default_by_width_and_the_override_survives_restart() -> None:
    shell = Shell(Host())

    def rail_width() -> float:
        left, _, right, _ = shell.rects["left_rail"]
        return right - left

    frame(shell, 1399)
    assert rail_width() == 52
    frame(shell, 1400)
    assert rail_width() > 52
    click(shell, shell.rects["left_rail_labels"], 1400)
    frame(shell, 1400)
    assert rail_width() == 52
    shell = Shell(Host())
    frame(shell, 1500)
    assert rail_width() == 52
    click(shell, shell.rects["left_rail_labels"], 1500)
    shell = Shell(Host())
    frame(shell, 1280)
    assert rail_width() > 52
