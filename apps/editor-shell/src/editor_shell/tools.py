# The @mcp.tool decorator registers each tool via its side effect, not a direct call.
# pyright: reportUnusedFunction=false
"""Shell tools: the New interface's top bar, sidebar and editor tabs, as the user sees and uses
them (the workspace, the views of its sidebar, the open tabs). Available while the New interface
is shown (Settings > Interface, or ``--interface=new``)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal

from editor_gui.plugins.project.ui.group_addresses import range_ga_texts
from editor_mcp.context import McpContext, make_tool, require_project
from editor_mcp.tools.project import require_device
from fastmcp.exceptions import ToolError

from editor_shell import workspaces
from editor_shell.groups import Direction as SplitDirection
from editor_shell.views_ga.expansion import ExpansionAction, TreeLocation
from editor_shell.views_ga.group_tree import find_group_range
from editor_shell.views_ga.strings import S as PROJECT

if TYPE_CHECKING:
    from editor_gui.plugins.project.ui.spaces import SpacesPanel
    from fastmcp import FastMCP

    from editor_shell.shell import Shell
    from editor_shell.views_ga.group_value import GroupValueReads


def register(
    mcp: FastMCP,
    ctx: McpContext,
    target: Shell,
    reads: GroupValueReads,
    *,
    buildings: SpacesPanel | None = None,
) -> None:
    tool = make_tool(mcp, ctx)

    if buildings is not None:
        _register_buildings(mcp, ctx, buildings)

    @tool("read", open_world=True)
    def monitor_send_range_reads(group_range_id: int) -> dict[str, str | int]:
        """Read every address in a group range and its descendants as New's Read Values does.
        Available in the New interface with an open project. Pass group_range_id from
        project_list_group_ranges. Replaces pending reads and submits one at a time, at least
        100 ms apart, through the project read action, which can open a connection on demand.
        Returns {status: "queued", count} without waiting for replies or confirming delivery.
        Raises if the bus cannot be reached or the range is missing or empty."""

        def schedule() -> dict[str, str | int]:
            require_project(ctx)
            if not reads.connected():
                raise ToolError(PROJECT.GA_NOT_CONNECTED)
            node = find_group_range(
                ctx.api.project.get_group_range_tree(), group_range_id
            )
            if node is None:
                raise ToolError(f"no group range with id {group_range_id}")
            addresses = range_ga_texts(node)
            if not addresses:
                raise ToolError(f"no group addresses in range {group_range_id}")
            reads.schedule(addresses)
            return {"status": "queued", "count": len(addresses)}

        return ctx.run_locked(schedule)

    @tool("read")
    def shell_get() -> dict[str, Any]:
        """What the New interface's shell shows: {workspace (its id), workspaces: [{id,
        label}], views: [{id, label, group, kind (panel, native, split or action),
        disabled_reason (actions only: a message, or null), editor_panel (split views only: the
        panel beside the list in this workspace)}] (the workspace sidebar, in order),
        current_view (the view marked in the sidebar, '' for none), tabs: [{key, title,
        pinned}] (the active group's strip; a tab not pinned is its preview), active_tab (its key
        or null), navigation_pending (a request is waiting for an edit, a selection gesture,
        or a project transition), navigation_results (the last ten completed queued requests,
        in completion order: {request_id, status, reason?}, with status done, failed or cancelled,
        and a reason for failure or project-change cancellation), groups: {active (group id), root, serial, recent,
        hosted_panels}. recent lists
        previously focused group ids in descending recency. hosted_panels maps group ids to
        {panel, live}; live is false for a hosted tab whose shared panel is displayed in another
        group or whose group is hidden. Use shell_activate_group to edit in that group. The root and its descendants are
        leaves {id, tabs, active_tab} or splits {id, direction, ratio, children: [first, second]}.
        Ratio is the first pane's share of the space after the splitter. Below 1000 px only the
        active group is shown. can_go_back, can_go_forward (navigation history), form (wide, medium or narrow),
        sidebar_expanded (the wide left column is expanded), rail_labels (whether the left rail
        shows labels where it is visible), operations: {running, failed},
        operations_sheet (whether the responsive sheet is open), right_panels: [{id, label}],
        left_stack and right_stack: {panels, collapsed, auto_collapsed, folded, heights}.
        The panels list is retained when collapsed. auto_collapsed marks a column folded by
        the space budget that will reopen when the other column closes within that width range.
        Folded lists the folded ids and heights maps ids to their
        preferred logical-pixel heights. left_summaries maps visible non-tree views in the wide
        left column to their displayed summary or description. list_width and right_width
        are preferred logical-pixel widths. focus_mode is the session preference for hiding
        the side columns and top bar at 1000 px or wider. It takes effect again upon returning
        to that width.
        inspector: {visible, page
        (its id or null), pages (available page ids), width (preferred logical pixels)}}. Tab keys are
        panel:<name> for a panel, tree:<view-id> for a list tab, <kind>:<id> for a native object,
        and panel:<name>:<kind>:<id> for a panel opened for an object. With shell_open, a bare
        list id such as groupAddresses selects the side list and leaves the tabs unchanged.
        Use tree:groupAddresses to open that list as a tab. See shell_set_layout to
        change these layout preferences."""

        return ctx.run_on_ui(lambda: target.state())

    def expansion_state(target: Shell, tree: TreeLocation) -> dict[str, Any]:
        rows = target.group_address_tree(tree)
        expanded: list[int] = []
        collapsed: list[int] = []
        for row in rows.by_key.values():
            if row.group is not None and row.children:
                (collapsed if row.key in rows.closed else expanded).append(row.key[1])
        return {
            "tree": tree,
            "expanded_range_ids": expanded,
            "collapsed_range_ids": collapsed,
        }

    @tool("read")
    def shell_get_ga_tree_expansion(tree: TreeLocation) -> dict[str, Any]:
        """Read the live expansion of the New Group Addresses tree in the sidebar or
        editor tab (tree="sidebar" or "tab"). Returns {tree, expanded_range_ids,
        collapsed_range_ids} for ranges with children, including branches hidden by
        collapsed parents. A tree filter may temporarily reveal matching descendants."""

        def read() -> dict[str, Any]:
            require_project(ctx)
            return expansion_state(target, tree)

        return ctx.run_locked(read)

    @tool("write")
    def shell_set_ga_tree_expansion(
        tree: TreeLocation, action: ExpansionAction, group_range_id: int | None = None
    ) -> dict[str, Any]:
        """Set the live expansion of the New Group Addresses sidebar or editor tab
        (tree="sidebar" or "tab"). Use action="expand" or "collapse" with a
        group_range_id from project_list_group_ranges, or "expand_all" or
        "collapse_all" without an id. Each tree keeps its own expansion for the
        open project. Returns the state as shell_get_ga_tree_expansion. If the
        action waits for an active edit, returns the current state with request_id.
        Read shell_get.navigation_results for that request's final status."""

        def change() -> dict[str, Any]:
            require_project(ctx)
            request = target.set_group_address_tree_expansion(
                tree, action, group_range_id
            )
            state = expansion_state(target, tree)
            if request is not None:
                state["request_id"] = request
            return state

        return ctx.run_locked(change)

    @tool("write")
    def shell_set_workspace(workspace: str) -> dict[str, Any]:
        """Switch the shell to ``workspace`` (its id or its label, see shell_get: planning,
        commissioning, diagnostics, handover, all_panels), as the workspace switcher in the top
        bar does. The side columns restore their workspace layout. All workspaces share
        the same editor groups and tabs. The workspace choice is kept for the next
        start. Returns the state as shell_get."""

        def change() -> dict[str, Any]:
            ids = {w.label(): w.id for w in workspaces.WORKSPACES}
            target.set_workspace(ids.get(workspace, workspace))
            return target.state()

        return ctx.run_on_ui(change)

    @tool("write")
    def shell_set_inspector(
        visible: bool | None = None, page: str | None = None
    ) -> dict[str, Any]:
        """Show or hide the New shell inspector in this workspace, and optionally select a
        page from the active object's inspector.pages (see shell_get). An omitted argument
        keeps that preference. Visibility is saved separately for the docked pane and
        the responsive sheet. Showing the inspector on a wide screen adds it to the right
        stack. Returns the state as shell_get. If navigation_pending is true, read
        shell_get again after the active edit commits."""

        def change() -> dict[str, Any]:
            target.set_inspector(visible=visible, page=page)
            return target.state()

        return ctx.run_on_ui(change)

    @tool("write")
    def shell_navigate(direction: Literal["back", "forward"]) -> dict[str, Any]:
        """Return to the previous (back) or next (forward) location in this project's shell
        history, restoring the workspace, editor group, tab and selection while keeping the chosen list. Returns
        the current state as shell_get. If navigation_pending is true, read shell_get again
        after the active edit commits to see the destination."""

        def change() -> dict[str, Any]:
            target.navigate(direction)
            return target.state()

        return ctx.run_on_ui(change)

    @tool("write", open_world=True)
    def shell_open(key: str, pin: bool = False) -> dict[str, Any]:
        """Open ``key`` as a click in the sidebar or on a tab does:
        a view id (any workspace's, see shell_get views; a panel's view id is its name, e.g.
        catalog, editor, monitor), panel:<name>, or the key of an open tab. For Editor, Device,
        and Group Addresses, panel:<name>:<kind>:<id> opens the view for a specific object.
        Editor without a selected device shows the Devices list.
        The lists ``devices``, ``buildings`` and ``groupAddresses`` open beside the current
        editor without changing its tabs. Use ``ga:<id>`` (from
        project_list_group_addresses) or ``garange:<id>`` (from project_list_group_ranges)
        to open one of its objects, and ``panel:group_addresses`` for the Classic panel.
        Use tree:<view-id> to open a list view (for example tree:devices or tree:groupAddresses)
        as an editor tab. A new tab opens in the active group and by default replaces its preview.
        An existing tab takes focus in its own group. Use ``pin=True`` to keep
        the new tab or pin an existing preview. The key operations opens the right sidebar
        or responsive sheet and leaves the editor tab active. Activating an object's tab makes the object
        the selection the panels show. An action id opens its menu, dialog or monitor mode.
        Opening the Connection menu may discover gateways on the network. Returns the state
        as shell_get. A queued open also returns request_id. Match it to an entry in
        shell_get.navigation_results for the final status or reason. The destination is
        resolved when the queued request runs. If the destination requires a project and none is open, shows Welcome
        and returns the state with status "no_project_open" and an explanatory message."""

        def change() -> dict[str, Any]:
            opened = target.request_open(key, pin=pin)
            state = target.state()
            if opened is False:
                state.update(status="no_project_open", message="No project open")
            elif not isinstance(opened, bool):
                state["request_id"] = opened
            return state

        return ctx.run_on_ui(change)

    @tool("write")
    def shell_set_layout(
        sidebar_expanded: bool | None = None,
        list_width: float | None = None,
        left_panels: list[str] | None = None,
        right_panels: list[str] | None = None,
        left_collapsed: bool | None = None,
        right_collapsed: bool | None = None,
        right_width: float | None = None,
        focus_mode: bool | None = None,
        left_folded: list[str] | None = None,
        right_folded: list[str] | None = None,
        left_heights: dict[str, float] | None = None,
        right_heights: dict[str, float] | None = None,
        operations_sheet: bool | None = None,
        rail_labels: bool | None = None,
    ) -> dict[str, Any]:
        """Update the New shell layout. left_panels/right_panels replace the stack using
        ids from shell_get views/right_panels. An empty list collapses that side. Set
        left_collapsed/right_collapsed to close or reopen the retained stack; the older
        sidebar_expanded argument is the inverse of left_collapsed. At 1000-1399 px
        opening one stack collapses the other. Closing a stack restores its opposite
        if the budget collapsed it and the call leaves that side's visibility alone.
        The right side wins if both are opened in one call.
        Left/right_folded replace the folded ids; left/right_heights replace
        saved heights by panel id (minimum 120 logical pixels). Stack preferences are saved
        per workspace. list_width and right_width are saved globally in logical pixels and
        fitted to keep the editor at least 520 logical pixels wide. rail_labels sets a global preference for showing
        labels beside the left rail icons. The default before an explicit choice is to show labels
        from 1400 logical pixels. focus_mode hides
        both rails and columns at 1000 px or wider. operations_sheet opens/closes Operations
        below 1000 px.
        Omitted preferences keep their current values. Returns the state as shell_get.
        If navigation_pending is true, read shell_get again after the active edit commits."""

        def change() -> dict[str, Any]:
            target.set_layout(
                left_panels=left_panels,
                right_panels=right_panels,
                left_collapsed=(
                    not sidebar_expanded
                    if left_collapsed is None and sidebar_expanded is not None
                    else left_collapsed
                ),
                right_collapsed=right_collapsed,
                list_width=list_width,
                right_width=right_width,
                focus_mode=focus_mode,
                left_folded=left_folded,
                right_folded=right_folded,
                left_heights=left_heights,
                right_heights=right_heights,
                operations_sheet=operations_sheet,
                rail_labels=rail_labels,
            )
            return target.state()

        return ctx.run_on_ui(change)

    @tool("write")
    def shell_select_operation_device(
        node_id: int | None = None,
        device_address: str | None = None,
    ) -> dict[str, Any]:
        """Select the device of an entry returned by connection_operations, like clicking its
        name in Operations. Pass its node_id or device_address. The current editor tab stays
        active. Returns the state as shell_get."""

        def change() -> dict[str, Any]:
            device = require_device(ctx.api.project, node_id, device_address)
            plugin = ctx.api.operations
            if plugin is None or not any(
                item.node_id == device.node_id
                and item.generation == ctx.api.project.download_generation
                for item in (
                    *plugin.program_queue.active,
                    *plugin.program_queue.history,
                )
            ):
                raise ToolError("the device does not have an Operations entry")
            target.select_operation_device(device.node_id)
            return target.state()

        return ctx.run_locked(change)

    @tool("write")
    def shell_close_tab(key: str) -> dict[str, Any]:
        """Close the open tab ``key`` (see shell_get groups), as its close button does; the tab to
        its right (else to its left) becomes the active one if it was. An emptied group
        closes unless it is the last group. Returns the state as
        shell_get."""

        def change() -> dict[str, Any]:
            target.close(key)
            return target.state()

        return ctx.run_on_ui(change)

    @tool("write")
    def shell_move_tab(
        key: str, index: int, group: int | None = None
    ) -> dict[str, Any]:
        """Move the open tab key to the zero-based final index in group (a leaf id in
        shell_get groups), clamped to the strip's ends. Omit group to reorder in the current
        owner. Moving to a different group focuses it, closes an emptied source, and keeps
        both tabs if the destination already has a preview. Returns the state as shell_get."""

        def change() -> dict[str, Any]:
            target.move_tab(key, index, group)
            return target.state()

        return ctx.run_on_ui(change)

    @tool("write")
    def shell_split(
        group: int,
        direction: SplitDirection,
        key: str | None = None,
        before: bool = False,
    ) -> dict[str, Any]:
        """Split the leaf group id vertically (down) or horizontally (right). Set before
        to put the new side above or to the left. Optionally move the open tab key to
        that side; omitting key opens an empty group. The layout supports up to four
        groups, including nested splits. Returns the state as shell_get."""

        def change() -> dict[str, Any]:
            target.split_group(group, direction, key, before=before)
            return target.state()

        return ctx.run_on_ui(change)

    @tool("write")
    def shell_activate_group(group: int) -> dict[str, Any]:
        """Focus the editor group with this leaf id in shell_get groups. Its current tab
        determines the editor's selection, and new tabs open here. Returns shell_get."""

        def change() -> dict[str, Any]:
            target.activate_group(group)
            return target.state()

        return ctx.run_on_ui(change)

    @tool("write")
    def shell_close_group(group: int) -> dict[str, Any]:
        """Close the editor group with this leaf id in shell_get groups. Its tabs move to
        a neighbouring group. The last group stays open. Returns the state as shell_get."""

        def change() -> dict[str, Any]:
            target.close_group(group)
            return target.state()

        return ctx.run_on_ui(change)

    @tool("write")
    def shell_resize_group(split: int, ratio: float) -> dict[str, Any]:
        """Resize the editor split by its branch id in shell_get groups. Ratio is the
        first pane's share after the splitter, between 0 and 1. Displayed sizes respect
        the available space and minimum pane size. Returns the state as shell_get."""

        def change() -> dict[str, Any]:
            target.resize_group(split, ratio)
            return target.state()

        return ctx.run_on_ui(change)


def _register_buildings(mcp: FastMCP, ctx: McpContext, panel: SpacesPanel) -> None:
    tool = make_tool(mcp, ctx)

    @tool("read")
    def shell_get_building_tree_expansion() -> dict[str, bool]:
        """Read the New Buildings tree expansion by branch. Keys are buildings, trades,
        unassigned, space:<id>, trade:<id> and function:<id>. A true value means expanded.
        Includes branches under collapsed parents. Search can temporarily reveal matches."""

        def read() -> dict[str, bool]:
            require_project(ctx)
            return panel.expansion_state()

        return ctx.run_locked(read)

    @tool("write")
    def shell_set_building_tree_expansion(
        expanded: bool, branch: str | None = None
    ) -> dict[str, bool]:
        """Expand or collapse a Buildings branch from shell_get_building_tree_expansion.
        Omit branch to apply to every branch, as Expand All or Collapse All does.
        Returns the resulting state, saved for this project."""

        def change() -> dict[str, bool]:
            require_project(ctx)
            try:
                panel.set_tree_expansion(expanded, branch)
            except ValueError as exc:
                raise ToolError(str(exc)) from exc
            return panel.expansion_state()

        return ctx.run_locked(change)
