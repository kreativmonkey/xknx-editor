"""The shell's sidebar destinations: native views, hosted panels and existing app actions.

A tab is keyed by what it shows, independently of the workspace: ``panel:<name>`` for a
panel, ``tree:<view-id>`` for a list, ``<kind>:<ref>`` for a native object, or
``panel:<name>:<kind>:<ref>`` when a hosted panel was opened for a particular object."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Protocol

from editor_gui.plugins.home_assistant.strings import S as HA
from editor_gui.plugins.monitor.strings import S as MONITOR
from editor_gui.plugins.project.strings import S as PROJECT

from editor_shell.strings import S
from xknxeditor.app.plugins.project.messages import S as PROJECT_M

if TYPE_CHECKING:
    from editor_gui.widgets.device_rows import DeviceLabels

    from editor_shell.host import DirectAction, MenuAction, PanelDefinition, ShellHost
    from editor_shell.navigation import Selection
    from editor_shell.views_ga.expansion import TreeLocation
    from editor_shell.views_ga.group_value import GroupValueReads
    from editor_shell.views_ga.link_drop import LinkDrop
    from editor_shell.views_ga.model import TreeRows
    from editor_shell.widgets.inspector import Inspector
    from xknxeditor.app.plugins.project.service import ProjectService

PANEL = "panel"
GROUP_ADDRESSES = "groupAddresses"
GROUP_ADDRESS_KINDS = {"ga": "group_address", "garange": "group_range"}


def panel_key(name: str, selection: Selection | None = None) -> str:
    """The tab key of a panel, optionally bound to a selected object."""
    key = f"{PANEL}:{name}"
    return f"{key}:{object_key(*selection)}" if selection is not None else key


def object_key(kind: str, ref: str) -> str:
    return f"{kind}:{ref}"


def split_key(key: str) -> tuple[str, str]:
    """``(kind, ref)`` of a tab key; ``kind`` is ``"panel"`` for a panel's tab."""
    kind, _sep, ref = key.partition(":")
    return kind, ref


def tab_target(key: str) -> tuple[str | None, Selection | None]:
    """The hosted panel name, if any, and the object the tab is bound to."""
    kind, ref = split_key(key)
    if kind == PANEL:
        panel, _, binding = ref.partition(":")
        return panel, split_key(binding) if binding else None
    return None, (kind, ref) if ref else None


class ViewHost(Protocol):
    """The shell as a native view sees it."""

    @property
    def host(self) -> ShellHost: ...

    @property
    def inspector(self) -> Inspector: ...

    @property
    def transient_list(self) -> bool: ...

    def open_object(
        self, kind: str, ref: str, title: str, *, pin: bool, keep_list: bool = False
    ) -> None:
        """Open or preview an object. ``keep_list`` leaves the drawer or drill-down list visible."""
        ...

    def list_drop_applied(self) -> None:
        """Notice the tree's edit without promoting the active preview."""
        ...


@dataclass(frozen=True)
class NativeView:
    id: str
    label: str
    icon: str
    # Draws the list column.
    list_render: Callable[[ViewHost], None]
    # Draws the editor of an object tab of this view: (shell, kind, ref).
    editor_render: Callable[[ViewHost, str, str], None]
    # The object kinds whose tabs this view draws.
    kinds: tuple[str, ...] = ()
    # The panel this view takes the place of in the workspaces.
    replaces: str | None = None
    keep_hosted: bool = False
    tab_render: Callable[[ViewHost], None] | None = None
    ga_trees: Mapping[TreeLocation, Callable[[], TreeRows]] | None = None


@dataclass(frozen=True)
class HostedPanel:
    id: str
    label: str
    icon: str
    panel_name: str


@dataclass(frozen=True)
class HostedSplit:
    id: str
    label: str
    icon: str
    list_panel: str
    editor_panel: str


@dataclass(frozen=True)
class MenuView:
    id: MenuAction
    label: str
    icon: str


def group_addresses_view(
    project: ProjectService,
    notify: Callable[[str], None],
    dpt_names: Callable[[], Mapping[str, str]] = dict,
    *,
    link_notify: Callable[[str], None] | None = None,
    link_drop: LinkDrop | None = None,
    group_reads: GroupValueReads | None = None,
    device_labels: DeviceLabels | None = None,
    latest_value: Callable[[str, str | None], tuple[str, str, float] | None]
    | None = None,
) -> NativeView:
    from editor_shell.views_ga.tree import GroupAddressTree

    tree = GroupAddressTree(
        project,
        notify,
        dpt_names,
        link_notify=link_notify,
        link_drop=link_drop,
        group_reads=group_reads,
        device_labels=device_labels,
        latest_value=latest_value,
    )
    tab_tree = GroupAddressTree(
        project,
        notify,
        dpt_names,
        link_notify=link_notify,
        link_drop=link_drop,
        rows=tree.rows.fork(),
        group_reads=group_reads,
        device_labels=device_labels,
    )
    return NativeView(
        GROUP_ADDRESSES,
        PROJECT_M.PANEL_GROUP_ADDRESSES,
        panel_icon("group_addresses"),
        tree.render,
        tree.render_editor,
        kinds=tuple(GROUP_ADDRESS_KINDS),
        replaces="group_addresses",
        keep_hosted=True,
        tab_render=tab_tree.render,
        ga_trees={"sidebar": tree.live_rows, "tab": tab_tree.live_rows},
    )


@dataclass(frozen=True)
class DirectView:
    id: DirectAction
    label: str
    icon: str


View = NativeView | HostedPanel | HostedSplit | MenuView | DirectView
ListView = NativeView | HostedSplit


def opens_tab(view: View) -> bool:
    """Whether activating the view opens a tab."""
    return (
        not isinstance(view, (MenuView, HostedSplit, NativeView))
        and view.id != "backups"
    )


# Font Awesome 4 glyphs (the icon font merged into every face), by panel name.
_ICONS = {
    "topology": "",  # sitemap
    "buildings": "",  # home
    "group_addresses": "",  # hashtag
    "editor": "",  # sliders
    "device": "",  # microchip
    "manufacturer": "",  # industry
    "comment": "",  # comment
    "mass_linker": "",  # link
    "tools": "",  # wrench
    "history": "",  # history
    "project_info": "",  # info-circle
    "project_log": "",  # file-text-o
    "operations": "",  # tasks
    "catalog": "",  # book
    "bus_diagram": "",  # share-alt
    "monitor": "",  # exchange
    "logger": "",  # terminal
    "health": "",  # heartbeat
    "cockpit": "",  # tachometer
    "timeline": "",  # line-chart
    "recover": "",  # download
}
_DEFAULT_ICON = ""  # square-o


def panel_icon(name: str) -> str:
    return _ICONS.get(name, _DEFAULT_ICON)


def registry(
    panels: Sequence[PanelDefinition], natives: Sequence[NativeView]
) -> dict[str, View]:
    """Every view and action by its id. Panels keep their own ids for focus and All Panels."""
    views: dict[str, View] = {
        p.name: HostedPanel(p.name, p.label, panel_icon(p.name), p.name) for p in panels
    }
    if "topology" in views and "editor" in views:
        views["devices"] = HostedSplit(
            "devices",
            PROJECT.TOOLS_DIFF_DEVICES,
            panel_icon("topology"),
            "topology",
            "editor",
        )
    if "buildings" in views and "editor" in views:
        building = views["buildings"]
        views["buildings"] = HostedSplit(
            building.id, building.label, building.icon, building.id, "editor"
        )
    actions = (
        MenuView("connection", S.SETTINGS_PAGE_CONNECTION, ""),
        MenuView("export_signing", S.SHELL_EXPORT_SIGNING, ""),
        DirectView("backups", S.SETTINGS_PAGE_BACKUPS, ""),
        MenuView("keyring", S.SHELL_KEYRING, ""),
        MenuView("home_assistant", HA.MENU, ""),  # plug
    )
    views.update((action.id, action) for action in actions)
    if "monitor" in views:
        views["group_monitor"] = DirectView(
            "group_monitor", MONITOR.MONITOR_TAB_GROUP, ""
        )
        views["bus_monitor"] = DirectView("bus_monitor", MONITOR.MONITOR_TAB_BUS, "")
    for native in natives:
        if native.id == GROUP_ADDRESSES:
            native = replace(native, label=PROJECT_M.PANEL_GROUP_ADDRESSES)
        views[native.id] = native
    return views


def replacements(views: Mapping[str, View]) -> dict[str, str]:
    """The id of the native view that replaces a panel, by the panel's name."""
    return {
        view.replaces: view.id
        for view in views.values()
        if isinstance(view, NativeView) and view.replaces is not None
    }
