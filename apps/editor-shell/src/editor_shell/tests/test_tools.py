"""MCP tools for the New interface's shell: what it shows (workspace, sidebar, tabs) read, and
changed with the methods the shell uses. Classic does not register these tools."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from editor_mcp.server import build_server
from editor_mcp.tests.server_support import _build_ctx, _data
from fastmcp import Client
from fastmcp.exceptions import ToolError
from imgui_bundle import imgui

from editor_shell.app import ShellApp
from editor_shell.shell import Shell
from editor_shell.tests.demo import app as app
from editor_shell.tests.support import Host, context, data_dir, frame
from editor_shell.tools import register
from editor_shell.views import group_addresses_view
from editor_shell.views_ga import tree as ga_tree
from editor_shell.views_ga.group_value import GroupValueReads
from xknxeditor.app import settings

__all__ = ["context", "data_dir"]


@pytest.fixture
def shell(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Shell:
    monkeypatch.setattr(settings, "config_dir", lambda: tmp_path)
    return Shell(Host())


def _server(tmp_path: Path, shell: Shell | None) -> Any:
    ctx = _build_ctx(tmp_path)
    if shell is not None:
        ctx.register_tools = lambda m, c: register(
            m, c, shell, GroupValueReads(lambda: False, lambda _: None)
        )
    return build_server(ctx)


async def test_shell_get_tells_workspace_views_and_tabs(
    tmp_path: Path, shell: Shell
) -> None:
    shell.open("catalog")
    async with Client(_server(tmp_path, shell)) as client:
        state = await _data(client, "shell_get")
    assert state["workspace"] == "planning"
    assert [v["id"] for v in state["views"]][:2] == ["devices", "group_addresses"]
    assert state["sidebar_expanded"] is True
    assert state["list_width"] == 280.0
    assert state["operations"] == {"running": 0, "failed": 0}
    assert state["tabs"] == [
        {"key": "panel:catalog", "title": "Catalog", "pinned": False}
    ]
    assert state["active_tab"] == "panel:catalog"


async def test_shell_open_reports_no_project_and_keeps_the_pinned_monitor(
    tmp_path: Path, shell: Shell, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(shell.host, "project_open", lambda: False)
    async with Client(_server(tmp_path, shell)) as client:
        original = await _data(client, "shell_open", key="bus_monitor", pin=True)
        for key in ("devices", "panel:editor", "panel:editor:device:42"):
            result = await _data(client, "shell_open", key=key, pin=True)
            assert result["status"] == "no_project_open"
            assert result["message"] == "No project open"
            assert result["active_tab"] is None
            assert result["tabs"] == original["tabs"]
            assert (await _data(client, "shell_get"))["active_tab"] is None
            reopened = await _data(client, "shell_open", key="panel:monitor")
            assert reopened["active_tab"] == "panel:monitor"


async def test_shell_opens_new_group_address_tabs_and_retains_the_classic_panel(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "config_dir", lambda: tmp_path)
    ctx = _build_ctx(tmp_path)
    host = Host()
    view = group_addresses_view(ctx.api.project, lambda _reason: None)
    shell = Shell(host, natives=(view,))
    if shell is not None:
        ctx.register_tools = lambda m, c: register(
            m, c, shell, GroupValueReads(lambda: False, lambda _: None)
        )
    async with Client(build_server(ctx)) as client:
        views = (await _data(client, "shell_get"))["views"]
        assert any(v["id"] == "groupAddresses" and v["kind"] == "native" for v in views)
        assert all(v["id"] != "group_addresses" for v in views)
        state = await _data(client, "shell_open", key="ga:1")
        assert state["tabs"] == [{"key": "ga:1", "title": "1", "pinned": False}]
        state = await _data(client, "shell_open", key="ga:1", pin=True)
        assert state["tabs"][0]["pinned"] is True
        beside = await _data(client, "shell_open", key="groupAddresses")
        assert beside["left_stack"]["panels"] == ["groupAddresses"]
        assert beside["tabs"] == state["tabs"]
        assert beside["active_tab"] == "ga:1"
        for key in ("ga:2", "garange:1"):
            state = await _data(client, "shell_open", key=key, pin=False)
        assert [tab["key"] for tab in state["tabs"]] == ["ga:1", "garange:1"]
        state = await _data(client, "shell_set_workspace", workspace="all_panels")
        assert any(
            v["id"] == "group_addresses" and v["kind"] == "panel"
            for v in state["views"]
        )
        state = await _data(client, "shell_open", key="panel:group_addresses")
        assert state["active_tab"] == "panel:group_addresses"
        assert state["current_view"] == "group_addresses"


async def test_mcp_controls_both_live_group_address_trees(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, context: None
) -> None:
    monkeypatch.setattr(settings, "config_dir", lambda: tmp_path)
    settings.save_settings("app", {"ga_tree_expand": "collapsed"})
    ctx = _build_ctx(tmp_path)
    host = Host()
    monkeypatch.setattr(host, "project_service", ctx.api.project)
    view = group_addresses_view(ctx.api.project, lambda _reason: None)
    shell = Shell(host, natives=(view,))
    if shell is not None:
        ctx.register_tools = lambda m, c: register(
            m, c, shell, GroupValueReads(lambda: False, lambda _: None)
        )
    drawn: list[tuple[str, float]] = []
    draw_row = ga_tree.address_tree_row

    def record(*args: Any, **kwargs: Any) -> Any:
        drawn.append((args[1], imgui.get_cursor_screen_pos().x))
        return draw_row(*args, **kwargs)

    def visible() -> tuple[list[str], list[str]]:
        drawn.clear()
        frame(shell, 1600)
        edge = shell.rects["left_column"][2]
        return (
            [address for address, x in drawn if x < edge],
            [address for address, x in drawn if x >= edge],
        )

    monkeypatch.setattr(ga_tree, "address_tree_row", record)
    async with Client(build_server(ctx)) as client:
        await _data(client, "project_new", path=str(tmp_path / "p.xknx"))
        await _data(
            client, "project_create_group_address", address="1/2/3", name="Hall"
        )
        ranges = (await _data(client, "project_list_group_ranges"))["items"]
        main, middle = [entry["id"] for entry in ranges]
        await _data(client, "shell_open", key="groupAddresses")
        await _data(client, "shell_open", key="tree:groupAddresses", pin=True)
        assert (await _data(client, "shell_get_ga_tree_expansion", tree="tab")) == {
            "tree": "tab",
            "expanded_range_ids": [],
            "collapsed_range_ids": [main, middle],
        }
        await _data(
            client, "shell_set_ga_tree_expansion", tree="tab", action="expand_all"
        )
        frame(shell, 1600)
        assert visible() == (["1"], ["1", "1/2", "1/2/3"])

        for tree, action, branch, expected in (
            ("sidebar", "expand", main, (["1", "1/2"], ["1", "1/2", "1/2/3"])),
            ("tab", "collapse", middle, (["1", "1/2"], ["1", "1/2"])),
            ("sidebar", "expand_all", None, (["1", "1/2", "1/2/3"], ["1", "1/2"])),
            ("sidebar", "collapse_all", None, (["1"], ["1", "1/2"])),
        ):
            state = await _data(
                client,
                "shell_set_ga_tree_expansion",
                tree=tree,
                action=action,
                group_range_id=branch,
            )
            assert state == await _data(
                client, "shell_get_ga_tree_expansion", tree=tree
            )
            assert visible() == expected

        with pytest.raises(ToolError, match="no group range with id 999"):
            await client.call_tool(
                "shell_set_ga_tree_expansion",
                {
                    "tree": "tab",
                    "action": "expand",
                    "group_range_id": 999,
                },
            )


async def test_range_tool_queues_paced_reads(tmp_path: Path, shell: Shell) -> None:
    ctx = _build_ctx(tmp_path)
    sent: list[str] = []
    now = 0.0
    reads = GroupValueReads(lambda: True, sent.append, clock=lambda: now)
    ctx.register_tools = lambda m, c: register(m, c, shell, reads)
    project = ctx.api.project
    project.new(tmp_path / "range.xknx")
    project.create_group_address("1/1/1", "Hall")
    project.create_group_address("1/2/2", "Lamp")
    group = project.get_group_range_tree()[0]
    async with Client(build_server(ctx)) as client:
        result = await _data(
            client, "monitor_send_range_reads", group_range_id=group.id
        )
        assert result == {"status": "queued", "count": 2}
        assert not sent
        reads.pump()
        reads.pump()
        assert sent == ["1/1/1"]
        now = 0.1
        reads.pump()
        assert sent == ["1/1/1", "1/2/2"]


async def test_shell_set_workspace_switches_and_keeps_it(
    tmp_path: Path, shell: Shell
) -> None:
    async with Client(_server(tmp_path, shell)) as client:
        state = await _data(client, "shell_set_workspace", workspace="diagnostics")
        assert state["workspace"] == "diagnostics"
        assert state["views"][0]["id"] == "group_monitor"
        assert (
            next(v for v in state["views"] if v["id"] == "devices")["editor_panel"]
            == "editor"
        )
        state = await _data(client, "shell_set_workspace", workspace="commissioning")
        assert state["views"][0]["editor_panel"] == "device"
        # By its label, too.
        state = await _data(client, "shell_set_workspace", workspace="All Panels")
        assert state["workspace"] == "all_panels"
        with pytest.raises(Exception, match="no workspace"):
            await client.call_tool("shell_set_workspace", {"workspace": "fancy"})
    assert settings.load_settings("app")["shell_workspace"] == "all_panels"


async def test_shell_set_layout_uses_persisted_shell_preferences(
    tmp_path: Path, shell: Shell
) -> None:
    async with Client(_server(tmp_path, shell)) as client:
        state = await _data(
            client, "shell_set_layout", sidebar_expanded=False, rail_labels=False
        )
        assert state["sidebar_expanded"] is False and state["list_width"] == 280.0
        assert state["rail_labels"] is False
        state = await _data(client, "shell_set_layout", list_width=900)
        assert state["sidebar_expanded"] is False and state["list_width"] == 520.0
        assert state == await _data(client, "shell_get")
    restored = Shell(Host())
    assert (restored.expanded, restored.list_width) == (False, 520.0)
    assert restored.state()["rail_labels"] is False


@pytest.mark.usefixtures("context")
async def test_shell_get_reports_budget_collapse_and_layout_restores_it(
    tmp_path: Path, shell: Shell
) -> None:
    frame(shell)
    async with Client(_server(tmp_path, shell)) as client:
        await _data(
            client, "shell_set_layout", left_collapsed=False, right_collapsed=True
        )
        await _data(client, "shell_set_layout", right_panels=["operations"])
        state = await _data(client, "shell_get")
        assert state["left_stack"]["auto_collapsed"] is True
        assert state["right_stack"]["auto_collapsed"] is False
        state = await _data(client, "shell_set_layout", right_collapsed=True)
        assert state["left_stack"]["collapsed"] is False
        assert state["left_stack"]["auto_collapsed"] is False

        await _data(client, "shell_set_layout", right_collapsed=False)
        await _data(client, "shell_set_layout", left_collapsed=True)
        state = await _data(client, "shell_set_layout", right_collapsed=True)
        assert state["left_stack"]["collapsed"] is True
        assert state["left_stack"]["auto_collapsed"] is False


async def test_shell_set_layout_can_edit_the_wide_stack_under_responsive_navigation(
    tmp_path: Path, shell: Shell
) -> None:
    shell.form = "narrow"
    async with Client(_server(tmp_path, shell)) as client:
        state = await _data(
            client,
            "shell_set_layout",
            left_panels=["devices", "catalog"],
        )
        assert state["left_stack"]["panels"] == ["devices", "catalog"]
        state = await _data(client, "shell_open", key="health")
        assert state["active_tab"] == "panel:health"
        assert state["left_stack"]["panels"] == ["devices", "catalog"]
    assert Shell(Host()).state()["left_stack"] == state["left_stack"]


async def test_shell_get_reports_visible_left_cards(
    tmp_path: Path, shell: Shell
) -> None:
    shell.form = "wide"
    shell.set_workspace("all_panels")
    async with Client(_server(tmp_path, shell)) as client:
        state = await _data(
            client,
            "shell_set_layout",
            left_panels=["logger", "project_log"],
            left_folded=["project_log"],
        )
        assert state["left_summaries"] == {
            "logger": "Review application messages and errors."
        }
        shell.form = "medium"
        assert (await _data(client, "shell_get"))["left_summaries"] == {}


async def test_shell_layout_sets_both_stacks_and_focus(
    tmp_path: Path, shell: Shell
) -> None:
    async with Client(_server(tmp_path, shell)) as client:
        state = await _data(
            client,
            "shell_set_layout",
            left_panels=["devices", "catalog"],
            left_folded=["catalog"],
            left_heights={"devices": 28},
            right_panels=["inspector", "operations"],
            right_width=322,
            focus_mode=True,
        )
        assert state == await _data(client, "shell_get")
        assert state["focus_mode"] and state["right_width"] == 322
        assert state["left_stack"]["folded"] == ["catalog"]
        assert state["left_stack"]["heights"] == {"devices": 120}
        assert state["right_stack"]["panels"] == ["inspector", "operations"]
        with pytest.raises(Exception, match="unknown right panels"):
            await client.call_tool(
                "shell_set_layout", {"right_panels": ["catalog"], "list_width": 400}
            )
        assert await _data(client, "shell_get") == state
        await _data(client, "shell_set_layout", focus_mode=False, right_collapsed=True)
        await _data(client, "shell_open", key="devices")
        state = await _data(client, "shell_open", key="operations")
        assert state["active_tab"] is None
        assert state["right_stack"]["panels"] == ["operations"]


async def test_shell_inspector_reports_and_updates_the_active_object_pages(
    tmp_path: Path, shell: Shell
) -> None:
    shell.host.select("device", "7")
    shell.open("devices")
    async with Client(_server(tmp_path, shell)) as client:
        state = await _data(client, "shell_get")
        assert state["inspector"] == {
            "visible": True,
            "page": "device",
            "pages": ["device", "manufacturer", "comment"],
            "width": 320,
        }
        changed = await _data(
            client, "shell_set_inspector", visible=False, page="manufacturer"
        )
        assert changed["inspector"]["page"] == "manufacturer"
        assert not changed["inspector"]["visible"]
        with pytest.raises(Exception, match="no inspector page"):
            await client.call_tool(
                "shell_set_inspector", {"page": "none", "visible": True}
            )
        reread = await _data(client, "shell_get")
        assert reread["inspector"] == changed["inspector"]
        restored = await _data(client, "shell_set_inspector", visible=True)
        assert restored["inspector"]["visible"]
        assert restored["inspector"]["page"] == "manufacturer"


async def test_shell_actions_share_availability_and_tab_behavior(
    tmp_path: Path, shell: Shell
) -> None:
    async with Client(_server(tmp_path, shell)) as client:
        state = await _data(client, "shell_set_workspace", workspace="handover")
        actions = {v["id"]: v for v in state["views"] if v["kind"] == "action"}
        assert actions.keys() == {
            "export_signing",
            "backups",
            "keyring",
            "home_assistant",
        }
        assert actions["home_assistant"]["disabled_reason"]
        with pytest.raises(Exception, match="Available inside Home Assistant"):
            await client.call_tool("shell_open", {"key": "home_assistant"})
        state = await _data(client, "shell_open", key="backups")
        assert state["tabs"] == []
        await _data(client, "shell_set_workspace", workspace="diagnostics")
        for action in ("bus_monitor", "group_monitor"):
            state = await _data(client, "shell_open", key=action)
            assert state["current_view"] == action
            assert state["active_tab"] == "panel:monitor"
            assert len(state["tabs"]) == 1
            state = await _data(client, "shell_set_workspace", workspace="planning")
            assert state["current_view"] == ""
            await _data(client, "shell_set_workspace", workspace="diagnostics")
            assert (await _data(client, "shell_get"))["current_view"] == action
    assert isinstance(shell.host, Host)
    assert shell.host.calls == ["backups", "bus_monitor", "group_monitor"]


async def test_shell_open_opens_a_view_or_a_tab_and_shell_close_tab_closes_it(
    tmp_path: Path, shell: Shell
) -> None:
    async with Client(_server(tmp_path, shell)) as client:
        await _data(client, "shell_open", key="catalog")
        state = await _data(client, "shell_open", key="health")
        assert [(t["key"], t["pinned"]) for t in state["tabs"]] == [
            ("panel:health", False),
        ]
        state = await _data(client, "shell_open", key="panel:health", pin=True)
        assert state["tabs"][0]["pinned"]
        state = await _data(client, "shell_open", key="panel:editor:device:1", pin=True)
        assert [(t["key"], t["pinned"]) for t in state["tabs"]] == [
            ("panel:health", True),
            ("panel:editor:device:1", True),
        ]
        assert state["active_tab"] == "panel:editor:device:1"
        state = await _data(client, "shell_open", key="panel:health")
        assert state["active_tab"] == "panel:health"
        state = await _data(client, "shell_close_tab", key="panel:health")
        assert [t["key"] for t in state["tabs"]] == ["panel:editor:device:1"]
        with pytest.raises(Exception, match="no view or tab"):
            await client.call_tool("shell_open", {"key": "fancy"})
        with pytest.raises(Exception, match="no tab"):
            await client.call_tool("shell_close_tab", {"key": "panel:health"})


async def test_no_shell_tools_without_registration(tmp_path: Path) -> None:
    async with Client(_server(tmp_path, None)) as client:
        names = {tool.name for tool in await client.list_tools()}
        assert not any(name.startswith("shell_") for name in names)
        assert "monitor_send_range_reads" not in names


async def test_mcp_navigates_to_a_closed_tab(tmp_path: Path, shell: Shell) -> None:
    async with Client(_server(tmp_path, shell)) as client:
        await _data(client, "shell_open", key="catalog", pin=True)
        await _data(client, "shell_open", key="health")
        await _data(client, "shell_close_tab", key="panel:catalog")
        back = await _data(client, "shell_navigate", direction="back")
        assert back["active_tab"] == "panel:catalog" and back["can_go_forward"]
        forward = await _data(client, "shell_navigate", direction="forward")
        assert forward["active_tab"] == "panel:health" and not forward["can_go_forward"]


async def test_the_shell_tools_state_what_they_do(tmp_path: Path, shell: Shell) -> None:
    async with Client(_server(tmp_path, shell)) as client:
        tools = {t.name: t for t in await client.list_tools()}
    assert tools["shell_get"].annotations is not None
    assert tools["shell_get"].annotations.read_only_hint
    expansion = tools["shell_get_ga_tree_expansion"].annotations
    assert expansion is not None and expansion.read_only_hint
    for name in (
        "shell_set_workspace",
        "shell_set_layout",
        "shell_set_inspector",
        "shell_select_operation_device",
        "shell_open",
        "shell_close_tab",
        "shell_navigate",
        "shell_move_tab",
        "shell_set_ga_tree_expansion",
    ):
        hints = tools[name].annotations
        assert hints is not None
        assert not hints.read_only_hint and not hints.destructive_hint, name


async def test_mcp_moves_a_tab_in_strip_order(tmp_path: Path, shell: Shell) -> None:
    async with Client(_server(tmp_path, shell)) as client:
        for key in ("catalog", "health", "history"):
            await _data(client, "shell_open", key=key, pin=True)
        moved = await _data(client, "shell_move_tab", key="panel:history", index=0)
        assert [tab["key"] for tab in moved["tabs"]] == [
            "panel:history",
            "panel:catalog",
            "panel:health",
        ]
        assert moved["active_tab"] == "panel:history"
        assert moved["tabs"] == (await _data(client, "shell_get"))["tabs"]


async def test_mcp_opens_an_editor_preview_for_a_device(
    tmp_path: Path, shell: Shell
) -> None:
    async with Client(_server(tmp_path, shell)) as client:
        await _data(client, "shell_open", key="devices", pin=True)
        first = "panel:editor:device:1"
        second = "panel:editor:device:2"
        await _data(client, "shell_open", key=first, pin=False)
        await _data(client, "shell_open", key=first, pin=True)
        opened = await _data(client, "shell_open", key=second, pin=False)
        assert [(tab["key"], tab["pinned"]) for tab in opened["tabs"]] == [
            (first, True),
            (second, False),
        ]
        await _data(client, "shell_open", key=first)
    assert shell.host.selection() == ("device", "1")


async def test_mcp_cannot_activate_a_deleted_device_tab(
    tmp_path: Path,
    shell: Shell,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first = "panel:editor:device:1"
    second = "panel:editor:device:2"
    async with Client(_server(tmp_path, shell)) as client:
        await _data(client, "shell_open", key=first)
        await _data(client, "shell_open", key=second)
        monkeypatch.setattr(
            shell.host, "selection_exists", lambda _kind, ref: ref != "1"
        )
        with pytest.raises(Exception, match="no view or tab"):
            await _data(client, "shell_open", key=first)
        state = await _data(client, "shell_get")
    assert state["active_tab"] == second
    assert [tab["key"] for tab in state["tabs"]] == [second]
    assert shell.host.selection() == ("device", "2")


async def test_shell_group_tools(tmp_path: Path, shell: Shell) -> None:
    async with Client(_server(tmp_path, shell)) as client:
        await _data(client, "shell_open", key="catalog", pin=True)
        await _data(client, "shell_open", key="health")
        before = await _data(client, "shell_get")
        first = before["groups"]["active"]
        split = await _data(client, "shell_split", group=first, direction="down")
        second = split["groups"]["active"]
        root = split["groups"]["root"]
        assert root["direction"] == "down"
        resized = await _data(client, "shell_resize_group", split=root["id"], ratio=0.6)
        assert resized["groups"]["root"]["ratio"] == 0.6
        moved = await _data(
            client, "shell_move_tab", key="panel:health", group=second, index=0
        )
        assert moved["active_tab"] == "panel:health"
        active = await _data(client, "shell_activate_group", group=first)
        assert active["active_tab"] == "panel:catalog"
        closed = await _data(client, "shell_close_group", group=second)
        assert [tab["key"] for tab in closed["tabs"]] == [
            "panel:catalog",
            "panel:health",
        ]


async def test_shell_split_right_before(tmp_path: Path, shell: Shell) -> None:
    async with Client(_server(tmp_path, shell)) as client:
        await _data(client, "shell_open", key="catalog", pin=True)
        await _data(client, "shell_open", key="health")
        state = await _data(
            client,
            "shell_split",
            group=1,
            direction="right",
            key="panel:health",
            before=True,
        )
        root = state["groups"]["root"]
        assert root["direction"] == "right"
        assert [child["active_tab"] for child in root["children"]] == [
            "panel:health",
            "panel:catalog",
        ]
        assert state["groups"]["active"] == root["children"][0]["id"]


async def test_mcp_reports_the_live_hosted_group_and_can_switch_it(
    tmp_path: Path, shell: Shell
) -> None:
    async with Client(_server(tmp_path, shell)) as client:
        await _data(client, "shell_open", key="panel:editor:device:1")
        upper = (await _data(client, "shell_get"))["groups"]["active"]
        lower = (await _data(client, "shell_split", group=upper, direction="down"))[
            "groups"
        ]["active"]
        await _data(client, "shell_open", key="panel:editor:device:2")
        third = (await _data(client, "shell_split", group=lower, direction="right"))[
            "groups"
        ]["active"]
        state = await _data(client, "shell_open", key="catalog")
        assert state["groups"]["hosted_panels"] == {
            str(upper): {"panel": "editor", "live": False},
            str(lower): {"panel": "editor", "live": True},
            str(third): {"panel": "catalog", "live": True},
        }
        state = await _data(client, "shell_activate_group", group=upper)
        assert state["groups"]["hosted_panels"][str(upper)]["live"]
        assert not state["groups"]["hosted_panels"][str(lower)]["live"]


async def test_app_registers_operation_selection_only_for_the_current_project(
    app: ShellApp,
) -> None:
    from xknxeditor.app.plugins.project.program_queue import OperationState, QueueItem

    ctx = app._mcp._context()
    ctx.run_on_ui = lambda fn, **_: fn()
    ctx.tool_discovery = lambda: "all"
    project = app.project_service
    device = project.devices[0]
    project.selected_device = None
    item = QueueItem(
        device.node_id,
        device.individual_address,
        device.name,
        None,
        state=OperationState.FINISHED,
    )
    item.generation = project.download_generation
    app._project_plugin.program_queue._history.append(item)
    app.shell.open("catalog")
    async with Client(build_server(ctx)) as client:
        state = await _data(
            client,
            "shell_select_operation_device",
            device_address=device.individual_address,
        )
        assert state["active_tab"] == "panel:catalog"
        assert app.selection() == ("device", str(device.node_id))
        from editor_mcp.tests.server_support import _hold_project_lock

        with _hold_project_lock(ctx), pytest.raises(ToolError, match="project busy"):
            await _data(client, "shell_select_operation_device", node_id=device.node_id)
        item.generation -= 1
        with pytest.raises(ToolError, match="does not have an Operations entry"):
            await _data(client, "shell_select_operation_device", node_id=device.node_id)


async def test_mcp_reads_and_changes_building_tree_expansion(app: ShellApp) -> None:
    ctx = app._mcp._context()
    ctx.run_on_ui = lambda fn, **_: fn()
    ctx.tool_discovery = lambda: "all"
    project = app.project_service
    building = project.get_space_tree()[0].id
    floor = project.create_space(building, "Floor", "Ground floor")
    assert floor is not None
    branch = f"space:{floor}"
    async with Client(build_server(ctx)) as client:
        before = await _data(client, "shell_get_building_tree_expansion")
        assert before[branch]
        collapsed = await _data(
            client, "shell_set_building_tree_expansion", expanded=False
        )
        assert not any(collapsed.values())
        changed = await _data(
            client, "shell_set_building_tree_expansion", expanded=True, branch=branch
        )
        assert changed[branch] and not changed["buildings"]
        with pytest.raises(ToolError, match="No building tree branch"):
            await _data(
                client,
                "shell_set_building_tree_expansion",
                expanded=True,
                branch="space:999",
            )
        assert await _data(client, "shell_get_building_tree_expansion") == changed


async def test_shell_get_describes_list_tab_keys(tmp_path: Path, shell: Shell) -> None:
    async with Client(_server(tmp_path, shell)) as client:
        tools = await client.list_tools()
        description = next(
            tool.description for tool in tools if tool.name == "shell_get"
        )
        beside = await _data(client, "shell_open", key="buildings")
        assert beside["left_stack"]["panels"] == ["buildings"]
        assert beside["tabs"] == []
        tab = await _data(client, "shell_open", key="tree:buildings")
        assert tab["active_tab"] == "tree:buildings"
        assert description and "tree:<view-id>" in description
