"""The workspaces of the shell and the views their sidebars list, in groups.

The four task workspaces follow the redesign's workspace table. "All Panels" lists
every hosted panel without a native replacement."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from editor_shell.strings import S
from editor_shell.views import HostedPanel, HostedSplit, NativeView, View, replacements
from editor_shell.widgets.sidebar import SidebarGroup, SidebarItem

ALL_PANELS = "all_panels"


@dataclass(frozen=True)
class Workspace:
    id: str
    label: Callable[[], str]
    # (group label, view ids); a panel a native view replaces stands for that view.
    groups: tuple[tuple[Callable[[], str], tuple[str, ...]], ...] = ()


def _project() -> str:
    return S.SHELL_GROUP_PROJECT


def _catalog() -> str:
    return S.SHELL_GROUP_CATALOG


def _bus() -> str:
    return S.SHELL_GROUP_BUS


def _check() -> str:
    return S.SHELL_GROUP_CHECK


WORKSPACES: tuple[Workspace, ...] = (
    Workspace(
        "planning",
        lambda: S.SHELL_WORKSPACE_PLANNING,
        (
            (
                _project,
                (
                    "devices",
                    "group_addresses",
                    "buildings",
                    "bus_diagram",
                    "mass_linker",
                    "cockpit",
                    "tools",
                ),
            ),
            (_catalog, ("catalog",)),
            (_check, ("health", "history")),
        ),
    ),
    Workspace(
        "commissioning",
        lambda: S.SHELL_WORKSPACE_COMMISSIONING,
        (
            (_project, ("devices", "cockpit")),
            (_bus, ("connection", "group_monitor")),
            (_check, ("health",)),
        ),
    ),
    Workspace(
        "diagnostics",
        lambda: S.SHELL_WORKSPACE_DIAGNOSTICS,
        (
            (_bus, ("group_monitor", "bus_monitor", "timeline")),
            (_check, ("health",)),
            (_project, ("devices", "recover")),
        ),
    ),
    Workspace(
        "handover",
        lambda: S.SHELL_WORKSPACE_HANDOVER,
        (
            (
                _project,
                (
                    "project_info",
                    "export_signing",
                    "backups",
                    "keyring",
                    "home_assistant",
                ),
            ),
        ),
    ),
    Workspace(ALL_PANELS, lambda: S.SHELL_WORKSPACE_ALL_PANELS),
)


def workspace(workspace_id: str) -> Workspace:
    """The workspace ``workspace_id``; the first one (Planning) for an unknown id."""
    return next((w for w in WORKSPACES if w.id == workspace_id), WORKSPACES[0])


def find(workspace_id: str) -> Workspace | None:
    return next((w for w in WORKSPACES if w.id == workspace_id), None)


def _item(view: View) -> SidebarItem:
    return SidebarItem(view.id, view.label, view.icon)


def sidebar_groups(ws: Workspace, views: Mapping[str, View]) -> list[SidebarGroup]:
    """The sidebar of ``ws``: its groups with the views the app has, none left empty."""
    replaced = replacements(views)
    if ws.id == ALL_PANELS:
        retain = {
            v.replaces
            for v in views.values()
            if isinstance(v, NativeView) and v.keep_hosted
        }
        panels = sorted(
            (
                v
                for v in views.values()
                if isinstance(v, (HostedPanel, HostedSplit))
                and v.id != "operations"
                and v.id != "devices"
                and (v.id not in replaced or v.id in retain)
            ),
            key=lambda v: v.label.casefold(),
        )
        items: Sequence[SidebarItem] = [_item(v) for v in panels]
        return [SidebarGroup(ws.label(), items)] if items else []
    groups: list[SidebarGroup] = []
    for label, ids in ws.groups:
        shown = [views[replaced.get(i, i)] for i in ids if replaced.get(i, i) in views]
        if shown:
            groups.append(SidebarGroup(label(), [_item(v) for v in shown]))
    return groups
