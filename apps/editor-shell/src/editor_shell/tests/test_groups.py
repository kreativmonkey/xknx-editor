"""Editor groups keep one owner per tab and a shared layout."""

from dataclasses import replace
from typing import Any

import pytest
from editor_gui import web
from editor_gui.web.touch import ImGuiTouchUi, TouchGestures
from imgui_bundle import imgui

from editor_shell.groups import GroupLayout, Split
from editor_shell.shell import Shell
from editor_shell.tests.support import (
    Host,
    _native,
    center,
    click,
    context,
    data_dir,
    frame,
)

__all__ = ["context", "data_dir"]


def test_split_down_moves_the_tab_and_closing_it_collapses_the_group() -> None:
    layout = GroupLayout()
    first = layout.active
    layout.open("one", "One", pin=True)
    layout.open("two", "Two", pin=False)

    second = layout.split(first, "down", "two")

    assert [group.id for group in layout.leaves()] == [first, second]
    assert layout.active == second
    assert layout.owner("one") == first
    assert layout.owner("two") == second
    layout.close_tab("two")
    assert [group.id for group in layout.leaves()] == [first]
    assert layout.active == first


def test_previews_are_independent_and_reopening_focuses_their_owner() -> None:
    layout = GroupLayout()
    first = layout.active
    layout.open("one", "One", pin=False)
    second = layout.split(first, "down")
    layout.open("two", "Two", pin=False)
    third = layout.split(second, "down")
    layout.open("three", "Three", pin=False)
    layout.open("one", "One", pin=False)

    assert layout.active == first
    assert [group.strip.active for group in layout.leaves()] == ["one", "two", "three"]
    layout.move_tab("two", third, 0)
    assert [(tab.key, tab.pinned) for tab in layout.group(third).strip.tabs] == [
        ("two", True),
        ("three", False),
    ]
    assert layout.active == third
    assert [group.id for group in layout.leaves()] == [first, third]


def test_restore_prunes_removed_tabs_and_repairs_the_tree() -> None:
    layout = GroupLayout()
    first = layout.active
    layout.open("one", "One", pin=True)
    second = layout.split(first, "down")
    layout.open("two", "Two", pin=False)
    layout.split(second, "down")
    layout.open("three", "Three", pin=False)
    assert GroupLayout.from_json(layout.to_json()).to_json() == layout.to_json()

    restored = GroupLayout.from_json(
        layout.to_json(), lambda key, saved: saved if key != "three" else None
    )
    assert [group.id for group in restored.leaves()] == [first, second]
    assert restored.active == first


def test_group_history_and_workspace_restore(context: None) -> None:
    shell = Shell(Host())
    shell.open("catalog", pin=True)
    first = shell.groups.active
    second = shell.split_group(first, "down")
    shell.open("health", pin=True)
    shell.open("catalog")
    assert shell.groups.active == first
    shell.navigate("back")
    assert (shell.groups.active, shell.tabs.active) == (second, "panel:health")
    shell.navigate("forward")
    assert (shell.groups.active, shell.tabs.active) == (first, "panel:catalog")

    shell.set_workspace("diagnostics")
    assert len(shell.groups.leaves()) == 2
    shell.open("monitor")
    restored = Shell(Host())
    restored.set_workspace("planning")
    assert [group.strip.active for group in restored.groups.leaves()] == [
        "panel:monitor",
        "panel:health",
    ]
    assert restored.groups.active == first


def test_stacked_groups_switch_on_narrow_screens(context: None) -> None:
    shell = Shell(Host())
    shell.open("catalog", pin=True)
    first = shell.groups.active
    second = shell.split_group(first, "down")
    shell.open("health", pin=True)
    third = shell.split_group(second, "down")
    shell.open("monitor")
    frame(shell)
    assert shell.rects[f"group:{first}"][3] < shell.rects[f"group:{second}"][1]
    assert shell.rects[f"group:{second}"][3] < shell.rects[f"group:{third}"][1]
    for width in (800, 400):
        frame(shell, width)
        assert (
            f"group:{shell.groups.active}" in shell.rects
            and f"group:{second}" not in shell.rects
        )
        target = shell.rects[f"group_switch:{second}"]
        assert target[3] - target[1] >= 44
        click(shell, target, width)
        assert shell.groups.active == second
        shell.activate_group(third)


@pytest.mark.parametrize("touch", [False, True])
def test_splitter_drag_and_keyboard(
    context: None, monkeypatch: pytest.MonkeyPatch, touch: bool
) -> None:
    monkeypatch.setattr(web, "_touch", [touch])
    shell = Shell(Host())
    shell.open("catalog")
    shell.split_group(shell.groups.active, "down")
    node = shell.groups.root
    assert isinstance(node, Split)
    io = imgui.get_io()
    io.config_flags |= imgui.ConfigFlags_.nav_enable_keyboard
    frame(shell)
    frame(shell)
    rect = shell.rects[f"group_splitter:{node.id}"]
    x, y = center(rect)
    assert rect[3] - rect[1] == (44 if touch else 8)
    if touch:
        gestures = TouchGestures(ImGuiTouchUi(io))
        gestures.handle({"p": "down", "x": x, "y": y}, 0)
        frame(shell)
        gestures.handle({"p": "move", "x": x, "y": y + 45}, 0.25)
        frame(shell)
        frame(shell)
        gestures.handle({"p": "up", "x": x, "y": y + 45}, 0.5)
    else:
        io.add_mouse_pos_event(x, y)
        frame(shell)
        io.add_mouse_button_event(0, True)
        frame(shell)
        io.add_mouse_pos_event(x, y + 45)
        frame(shell)
        io.add_mouse_button_event(0, False)
    frame(shell)
    after_drag = node.ratio
    assert after_drag > 0.5
    io.add_key_event(imgui.Key.up_arrow, True)
    frame(shell)
    io.add_key_event(imgui.Key.up_arrow, False)
    frame(shell)
    assert 0.5 < node.ratio < after_drag
    restored = Shell(Host())
    assert restored.state()["groups"]["root"]["ratio"] == node.ratio


def test_tab_moves_by_drag_and_by_context_menu(context: None) -> None:
    shell = Shell(Host())
    shell.open("catalog", pin=True)
    shell.open("tools", pin=True)
    first = shell.groups.active
    second = shell.split_group(first, "down")
    shell.open("health", pin=True)
    frame(shell)
    frame(shell)
    source = center(shell.groups.group(first).strip.geometry["panel:tools"].body)
    tx, ty = center(shell.tabs.geometry["panel:health"].body)
    _drag(shell, source, (tx + 65, ty))
    assert shell.groups.owner("panel:tools") == second
    frame(shell)
    click(shell, shell.tabs.geometry["panel:tools"].body, button=1)
    frame(shell)
    click(shell, shell.rects[f"group_move:{first}"])
    assert shell.groups.owner("panel:tools") == first


def _drag(shell: Shell, source: tuple[float, float], dest: tuple[float, float]) -> None:
    io = imgui.get_io()
    io.add_mouse_pos_event(*source)
    frame(shell)
    io.add_mouse_button_event(0, True)
    frame(shell)
    io.add_mouse_pos_event(*dest)
    frame(shell)
    frame(shell)
    io.add_mouse_button_event(0, False)
    frame(shell)
    frame(shell)


def test_shortcuts_only_cycle_and_close_in_the_active_group(context: None) -> None:
    shell = Shell(Host())
    shell.open("catalog", pin=True)
    first = shell.groups.active
    second = shell.split_group(first, "down")
    shell.open("health", pin=True)
    shell.open("tools", pin=True)
    io = imgui.get_io()
    io.config_flags |= imgui.ConfigFlags_.nav_enable_keyboard
    frame(shell)
    click(shell, shell.tabs.geometry["panel:tools"].body)

    for key, expected in (
        (imgui.Key.tab, "panel:health"),
        (imgui.Key.page_up, "panel:tools"),
        (imgui.Key.page_down, "panel:health"),
        (imgui.Key.w, "panel:tools"),
    ):
        io.add_key_event(imgui.Key.mod_ctrl, True)
        io.add_key_event(key, True)
        frame(shell)
        io.add_key_event(key, False)
        io.add_key_event(imgui.Key.mod_ctrl, False)
        frame(shell)
        assert (shell.groups.active, shell.tabs.active) == (second, expected)
        assert shell.groups.group(first).strip.active == "panel:catalog"


def test_a_list_opens_in_the_active_group_and_can_be_opened_as_a_tab(
    context: None,
) -> None:
    selection = ("group_address", "7")
    shell = Shell(Host(), natives=(_native(selection),))
    shell.open("catalog", pin=True)
    first = shell.groups.active
    second = shell.split_group(first, "down")
    shell.open("tree:devices", pin=True)
    shell.open_object(*selection, "Test", pin=False)
    assert shell.groups.group(first).strip.active == "panel:catalog"
    assert [t.key for t in shell.groups.group(second).strip.tabs] == [
        "tree:devices",
        "group_address:7",
    ]
    shell.activate_group(first)
    shell.open_object(*selection, "Test", pin=True)
    assert (shell.groups.active, shell.tabs.active) == (second, "group_address:7")


def test_mixed_two_by_two_layout_round_trips_and_respects_the_limit(
    context: None,
) -> None:
    shell = Shell(Host())
    top_left = shell.groups.active
    shell.open("catalog")
    bottom_left = shell.split_group(top_left, "down")
    shell.open("health")
    top_right = shell.split_group(top_left, "right")
    shell.open("history")
    bottom_right = shell.split_group(bottom_left, "right")
    shell.open("tools")
    frame(shell, 1600)
    rects = shell.rects
    tl, tr, bl, br = (
        rects[f"group:{g}"] for g in (top_left, top_right, bottom_left, bottom_right)
    )
    assert tl[0] == bl[0] and tr[0] == br[0] and tl[2] < tr[0]
    assert tl[1] == tr[1] and bl[1] == br[1] and tl[3] < bl[1]
    assert (
        GroupLayout.from_json(shell.groups.to_json()).to_json()
        == shell.groups.to_json()
    )
    with pytest.raises(ValueError, match="at most four"):
        shell.split_group(bottom_left, "right")


@pytest.mark.parametrize(
    ("edge", "direction", "before"),
    [
        ("bottom", "down", False),
        ("top", "down", True),
        ("right", "right", False),
        ("left", "right", True),
    ],
)
def test_tab_drops_split_at_the_nearest_editor_edge(
    context: None, edge: str, direction: str, before: bool
) -> None:
    shell = Shell(Host())
    shell.open("catalog", pin=True)
    shell.open("health", pin=True)
    first = shell.groups.active
    frame(shell)
    frame(shell)
    source = center(shell.tabs.geometry["panel:health"].body)
    body = shell.rects[f"group_body:{first}"]
    x, y = center(body)
    targets = {
        "bottom": (x, body[3] - 12),
        "top": (x, body[1] + 12),
        "right": (body[2] - 12, y),
        "left": (body[0] + 12, y),
    }
    _drag(shell, source, targets[edge])
    split = shell.state()["groups"]["root"]
    assert split["direction"] == direction
    assert split["children"][0 if before else 1]["active_tab"] == "panel:health"
    assert split["children"][1 if before else 0]["active_tab"] == "panel:catalog"


def test_pane_keeps_the_hosted_subtab_after_focus_moves(
    context: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    host = Host()
    second_tab = (0.0, 0.0, 0.0, 0.0)
    showing_objects = False

    def render() -> None:
        nonlocal second_tab, showing_objects
        if imgui.begin_tab_bar("editor_detail"):
            if imgui.begin_tab_item("Parameters")[0]:
                imgui.end_tab_item()
            showing_objects = imgui.begin_tab_item("Group Objects")[0]
            low, high = imgui.get_item_rect_min(), imgui.get_item_rect_max()
            second_tab = (low.x, low.y, high.x, high.y)
            if showing_objects:
                imgui.end_tab_item()
            imgui.end_tab_bar()

    panels = [
        replace(panel, render=render) if panel.name == "editor" else panel
        for panel in host.panels()
    ]
    monkeypatch.setattr(host, "panels", lambda: panels)
    shell = Shell(host)
    shell.open("catalog")
    first = shell.groups.active
    shell.split_group(first, "down")
    shell.open_panel("editor", selection=("device", "1"), pin=True)
    frame(shell)
    frame(shell)
    click(shell, second_tab)
    frame(shell)
    assert showing_objects
    shell.activate_group(first)
    frame(shell)
    frame(shell)
    assert showing_objects


@pytest.mark.parametrize(
    ("first", "second"), [("device", "editor"), ("editor", "device")]
)
def test_device_panel_alias_focuses_the_existing_group(
    context: None, first: str, second: str
) -> None:
    shell = Shell(Host())
    owner = shell.groups.active
    shell.open_panel(first, selection=("device", "7"))
    other = shell.split_group(owner, "down")
    shell.open_panel(second, selection=("device", "7"), pin=True)
    assert shell.groups.active == owner
    assert [(tab.key, tab.pinned) for tab in shell.tabs.tabs] == [
        (f"panel:{first}:device:7", True)
    ]
    assert shell.groups.group(other).strip.tabs == []


def test_history_skips_the_closed_empty_group(context: None) -> None:
    shell = Shell(Host())
    shell.open("catalog", pin=True)
    group = shell.groups.active
    closed = shell.split_group(group, "down")
    shell.close_group(closed)
    shell.navigate("back")
    assert shell.groups.active == group
    assert shell.tabs.active == "panel:catalog"
    shell.navigate("forward")
    assert shell.tabs.active == "panel:catalog"


def test_short_viewport_keeps_the_saved_split_ratio(context: None) -> None:
    shell = Shell(Host())
    shell.open("catalog")
    shell.split_group(shell.groups.active, "down")
    node = shell.groups.root
    assert isinstance(node, Split)
    shell.resize_group(node.id, 0.3)
    frame(shell, 1280, 281)
    frame(shell, 1280, 700)
    assert node.ratio == 0.3
    assert Shell(Host()).state()["groups"]["root"]["ratio"] == 0.3


def test_idle_frames_do_not_serialize_the_group_layout(
    context: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    shell = Shell(Host())
    shell.open("catalog")
    shell.split_group(shell.groups.active, "down")
    frame(shell)
    calls = 0
    encode = GroupLayout.to_json

    def record(layout: GroupLayout) -> dict[str, Any]:
        nonlocal calls
        calls += 1
        return encode(layout)

    monkeypatch.setattr(GroupLayout, "to_json", record)
    for _ in range(4):
        frame(shell)
    assert calls == 0
    shell.open("health", pin=True)
    assert calls == 1


def test_history_reopens_a_bound_alias_in_its_existing_group(context: None) -> None:
    shell = Shell(Host())
    shell.open("catalog", pin=True)
    first = shell.groups.active
    shell.open_panel("device", selection=("device", "7"), pin=True)
    second = shell.split_group(first, "down")
    shell.open("health", pin=True)
    shell.close("panel:device:device:7")
    shell.open_panel("editor", selection=("device", "7"), pin=True)
    for _ in range(3):
        shell.navigate("back")
    assert shell.groups.active == second
    assert shell.tabs.active == "panel:editor:device:7"
    assert shell.groups.owner("panel:device:device:7") is None


def test_clicking_the_placeholder_groups_tab_activates_that_group(
    context: None,
) -> None:
    shell = Shell(Host())
    first = shell.groups.active
    shell.open_panel("editor", selection=("device", "1"))
    shell.split_group(first, "down")
    shell.open_panel("editor", selection=("device", "2"))
    frame(shell)
    frame(shell)
    assert f"group_placeholder:{first}" in shell.rects
    click(shell, shell.groups.group(first).strip.geometry["panel:editor:device:1"].body)
    frame(shell)
    frame(shell)
    assert shell.groups.active == first
    assert shell.tabs.active == "panel:editor:device:1"


def test_split_tabs_follow_workspace_changes(context: None) -> None:
    shell = Shell(Host())
    shell.open("catalog", pin=True)
    shell.split_group(shell.groups.active, "right")
    shell.open("health")
    saved = shell.groups.to_json()
    shell.set_workspace("handover")
    assert shell.groups.to_json() == saved
    shell.open("history")
    shell.set_workspace("planning")
    assert [g.strip.active for g in shell.groups.leaves()] == [
        "panel:catalog",
        "panel:history",
    ]


@pytest.mark.parametrize("restore", ["restart", "workspace"])
def test_split_restore_keeps_the_chosen_list(context: None, restore: str) -> None:
    host = Host()
    shell = Shell(host)
    frame(shell, 1600)
    shell.open("buildings")
    shell.open("panel:editor:device:1", pin=True)
    shell.split_group(1, "right")
    shell.open("panel:editor:device:2", pin=True)
    frame(shell, 1600)
    if restore == "restart":
        shell = Shell(host)
    else:
        shell.set_workspace("handover")
        shell.open("devices")
        shell.set_workspace("planning")
    frame(shell, 1600)
    assert len(shell.groups.leaves()) == 2
    assert shell.state()["left_stack"]["panels"] == ["buildings"]
    assert shell.state()["current_view"] == "buildings"
    frame(shell, 800)
    assert "list_button" in shell.rects
    click(shell, shell.rects["list_button"], 800)
    frame(shell, 800)
    assert "buildings" in [name for name, _, _ in host.drawn[-2:]]


def test_replacing_the_stack_updates_the_list_for_object_tabs(context: None) -> None:
    shell = Shell(Host())
    shell.open("devices")
    shell.open("panel:editor:device:1", pin=True)
    shell.set_layout(left_panels=["buildings"])
    frame(shell, 800)
    assert shell.state()["current_view"] == "buildings"
    assert "list_button" in shell.rects


def test_restored_stack_keeps_the_chosen_list_until_folded(context: None) -> None:
    shell = Shell(Host())
    shell.open("buildings")
    shell.set_layout(left_panels=["devices", "buildings"])
    shell.open("panel:editor:device:1", pin=True)
    frame(shell, 1600)
    restored = Shell(Host())
    frame(restored, 1600)
    assert restored.state()["current_view"] == "buildings"
    click(restored, restored.rects["left_fold:buildings"], 1600)
    assert restored.state()["current_view"] == "devices"


def test_rail_click_breaks_preview_tab_double_click(context: None) -> None:
    shell = Shell(Host())
    frame(shell, 1600)
    key = "panel:editor:device:1"
    shell.open(key)
    frame(shell, 1600)
    click(shell, shell.tabs.geometry[key].body, 1600)
    click(shell, shell.rects["left_rail:buildings"], 1600)
    click(shell, shell.tabs.geometry[key].body, 1600)
    assert not shell.tabs.tabs[0].pinned
