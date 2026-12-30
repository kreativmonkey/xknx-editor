"""Workspace labels, translated when displayed."""

from pathlib import Path

from editor_gui.shortcuts import modifier_key
from editor_gui.strings import _CombinedStrings  # pyright: ignore[reportPrivateUsage]
from editor_gui.widgets.strings import WidgetStrings

from xknxeditor.app.i18n import create_translator

_ = create_translator("editor_shell", Path(__file__).parent / "locales")


class ShellStrings(_CombinedStrings, WidgetStrings):
    @property
    def THEME_XKNX_LIGHT(self) -> str:
        return _("XKNX Light")

    @property
    def THEME_XKNX_DARK(self) -> str:
        return _("XKNX Dark")

    @property
    def STATUS_PILL_CONNECTED(self) -> str:
        return _("Connected")

    @property
    def STATUS_PILL_BUSMONITOR(self) -> str:
        return _("Bus monitor")

    @property
    def SHELL_APP_MENU(self) -> str:
        return _("Menu")

    def SHELL_OPERATIONS_RUNNING(self, count: int) -> str:
        return _.plural("{count} running", "{count} running", count)

    def SHELL_OPERATIONS_FAILED(self, count: int) -> str:
        return _.plural("{count} failed", "{count} failed", count)

    @property
    def SHELL_OPERATIONS_COUNT(self) -> str:
        return _("Operations ({count})")

    @property
    def SHELL_STACK_PIN(self) -> str:
        return _("Pin Alongside")

    @property
    def SHELL_STACK_REMOVE(self) -> str:
        return _("Remove from Stack")

    @property
    def SHELL_STACK_ONLY(self) -> str:
        return _("Show Only This Panel")

    @property
    def SHELL_STACK_HINT(self) -> str:
        return _("{key}+click to open alongside").format(key=modifier_key())

    @property
    def SHELL_STACK_MENU(self) -> str:
        return _("Stack Panels")

    @property
    def SHELL_STACK_LISTS(self) -> str:
        return _("Lists")

    @property
    def SHELL_RIGHT_SIDEBAR(self) -> str:
        return _("Right Sidebar")

    @property
    def SHELL_OPEN_SIDEBAR(self) -> str:
        return _("Open Sidebar")

    @property
    def SHELL_BUDGET_LEFT(self) -> str:
        return _("The left column was collapsed to make room.")

    @property
    def SHELL_BUDGET_RIGHT(self) -> str:
        return _("The right sidebar was collapsed to make room.")

    @property
    def SHELL_FOCUS(self) -> str:
        return _("Focus")

    @property
    def SHELL_FOCUS_EXIT(self) -> str:
        return _("Focus – Esc to exit")  # noqa: RUF001 - punctuation in the approved pill

    @property
    def SHELL_EDITOR_GROUP(self) -> str:
        return _("Editor Group {number}")

    @property
    def SHELL_EDITOR_GROUP_ACTIONS(self) -> str:
        return _("Editor Group Actions")

    @property
    def SHELL_SPLIT_DOWN(self) -> str:
        return _("Split Down")

    @property
    def SHELL_SPLIT_RIGHT(self) -> str:
        return _("Split Right")

    @property
    def SHELL_EDIT_HERE(self) -> str:
        return _("Edit Here")

    @property
    def SHELL_ONE_GROUP_AT_A_TIME(self) -> str:
        return _("Shown in one group at a time")

    @property
    def SHELL_CLOSE_GROUP(self) -> str:
        return _("Close Group")

    @property
    def SHELL_MOVE_TO_EDITOR_GROUP(self) -> str:
        return _("Move to Group {number}")

    @property
    def SHELL_OPEN_AS_TAB(self) -> str:
        return _("Open as Tab")

    @property
    def SHELL_OPEN_VIEW(self) -> str:
        return _("Open View")

    def shell_view_description(self, view: str) -> str:
        """Describe the contents of a side-column card."""
        match view:
            case "topology":
                return _("Browse areas, lines and devices.")
            case "group_addresses":
                return _("Organize group addresses and ranges.")
            case "editor":
                return _("Edit device parameters and group objects.")
            case "device":
                return _("View device details and program the device.")
            case "manufacturer":
                return _("View manufacturer and product information.")
            case "comment":
                return _("Edit the comment for the selected device.")
            case "mass_linker":
                return _("Link multiple group addresses and group objects.")
            case "tools":
                return _("Compare and adjust project data.")
            case "project_log":
                return _("Review events recorded for this project.")
            case "logger":
                return _("Review application messages and errors.")
            case "cockpit":
                return _("Review commissioning status across the project.")
            case "home_assistant":
                return _("Sync KNX entities with Home Assistant.")
            case _:
                return _("Open this view in the editor.")

    @property
    def SHELL_INSPECTOR(self) -> str:
        return _("Inspector")

    @property
    def SHELL_INSPECTOR_EMPTY(self) -> str:
        return _("Select an object to see its properties.")

    @property
    def SHELL_WORKSPACE_PLANNING(self) -> str:
        # a workspace of the New interface: planning a project
        return _("Planning")

    @property
    def SHELL_WORKSPACE_COMMISSIONING(self) -> str:
        # a workspace of the New interface: programming the devices
        return _("Commissioning")

    @property
    def SHELL_WORKSPACE_DIAGNOSTICS(self) -> str:
        # a workspace of the New interface: finding faults on a running installation
        return _("Diagnostics & Service")

    @property
    def SHELL_WORKSPACE_HANDOVER(self) -> str:
        # a workspace of the New interface: handing the project over to the customer
        return _("Handover")

    @property
    def SHELL_WORKSPACE_ALL_PANELS(self) -> str:
        # a workspace of the New interface that lists every panel
        return _("All Panels")

    @property
    def SHELL_GROUP_PROJECT(self) -> str:
        # a group of views in the sidebar
        return _("Project")

    @property
    def SHELL_GROUP_CATALOG(self) -> str:
        # a group of views in the sidebar
        return _("Catalog")

    @property
    def SHELL_GROUP_BUS(self) -> str:
        # a group of views in the sidebar: those that show the KNX bus
        return _("Bus")

    @property
    def SHELL_GROUP_CHECK(self) -> str:
        # a group of views in the sidebar: those that check the project
        return _("Check")

    @property
    def SHELL_LIST(self) -> str:
        # button that shows the list of the current view
        return _("List")

    @property
    def SHELL_BACK(self) -> str:
        # button that goes back from an object to the list
        return _("Back")

    @property
    def SHELL_FORWARD(self) -> str:
        return _("Forward")

    @property
    def SHELL_CHOOSE_VIEW(self) -> str:
        return _("Choose a view to open it here.")

    @property
    def SHELL_OPEN_PROJECT(self) -> str:
        return _("Open Project…")

    @property
    def SHELL_NEW_PROJECT(self) -> str:
        return _("New Project…")

    @property
    def SHELL_QUEUE(self) -> str:
        return _("Queue")

    @property
    def SHELL_EXPORT_SIGNING(self) -> str:
        return _("Export & Signing")

    @property
    def SHELL_KEYRING(self) -> str:
        return _("Keyring")

    @property
    def SHELL_HOME_ASSISTANT_UNAVAILABLE(self) -> str:
        return _("Available inside Home Assistant.")

    @property
    def SHELL_NAVIGATION(self) -> str:
        return _("Navigation")

    @property
    def SHELL_SHOW_RAIL_LABELS(self) -> str:
        return _("Show Labels")

    @property
    def SHELL_HIDE_RAIL_LABELS(self) -> str:
        return _("Hide Labels")

    @property
    def SHELL_WORKSPACE(self) -> str:
        return _("Workspace")

    @property
    def SHELL_SETTINGS(self) -> str:
        return _("Settings")

    @property
    def SHELL_COLLAPSE(self) -> str:
        return _("Collapse")

    @property
    def SHELL_EXPAND(self) -> str:
        return _("Expand")

    @property
    def SHELL_PIN(self) -> str:
        return _("Pin")

    @property
    def SHELL_PIN_HINT(self) -> str:
        return _("Double-click the tab or the list item to pin the tab.")

    @property
    def SHELL_SHOW_ADDRESSES(self) -> str:
        return _("Show Addresses Beside")

    @property
    def SHELL_CLOSE_TAB(self) -> str:
        return _("Close Tab")

    @property
    def SHELL_OPEN_TABS(self) -> str:
        return _("Open Tabs")

    def SHELL_LABEL_WITH_BADGE(self, label: str, badge: str) -> str:
        return _("{label} · {badge}").format(label=label, badge=badge)


S = ShellStrings()
