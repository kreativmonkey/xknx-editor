"""Host the workspace window on the editor's GUI runtime."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING

from editor_gui.app.palette_places import tab_items
from editor_gui.app.palette_search import PaletteSearch
from editor_gui.classic import _DOCK_LABELS, KnxGuiApp, PaletteItem  # pyright: ignore[reportPrivateUsage]
from editor_gui.draw_guard import guarded
from editor_gui.plugins.bus_diagram.strings import S as Diagram
from editor_gui.plugins.connection.plugin import (
    SETTINGS_PAGE as CONNECTION_SETTINGS_PAGE,
)
from editor_gui.plugins.connection.strings import S as _connection_strings
from editor_gui.plugins.health.strings import S as Health
from editor_gui.plugins.health.ui import severity_label
from editor_gui.plugins.home_assistant.plugin import HomeAssistantPlugin
from editor_gui.plugins.keyring.strings import S as KeyringS
from editor_gui.plugins.monitor.strings import S as Monitor
from editor_gui.plugins.project.strings import S as Project
from editor_gui.plugins.project.ui.building_expansion import BuildingExpansion
from editor_gui.shortcuts import SHORTCUT
from editor_gui.strings import get_locale
from editor_gui.theme import FontScaleSlider, apply_start_style
from editor_gui.widgets.combo import begin_combo, end_combo
from editor_gui.widgets.device_rows import device_label_for
from editor_gui.widgets.dpi import px
from editor_gui.widgets.fonts import load_fonts
from editor_gui.widgets.tabs import selected_tab_overline
from editor_gui.widgets.wrapping import wrap_lines
from imgui_bundle import hello_imgui, imgui
from xknx.telegram.apci import GroupValueRead

from editor_shell import theme
from editor_shell.host import (
    DirectAction,
    FocusRequest,
    MenuAction,
    MonitorAction,
    PanelDefinition,
)
from editor_shell.navigation import Selection
from editor_shell.shell import Shell
from editor_shell.strings import S
from editor_shell.views import GROUP_ADDRESS_KINDS, group_addresses_view
from editor_shell.views_ga.expansion import expansion_setting
from editor_shell.views_ga.group_value import GroupValueReads
from editor_shell.views_ga.link_drop import LinkDrop
from editor_shell.widgets import tokens
from editor_shell.widgets.editor_tabs import pin_interval
from editor_shell.widgets.literal import literal_text_button
from editor_shell.widgets.search_highlight import mark_matches
from editor_shell.widgets.tokens import touch_height
from xknxeditor.app.dpt_formats import shown_master_names
from xknxeditor.app.plugins.base import PanelDefinition as BasePanel
from xknxeditor.app.plugins.connection.service import ConnectionService, ConnectionState
from xknxeditor.app.plugins.health.service import SEVERITY_ORDER
from xknxeditor.app.plugins.monitor.service import MonitorKind
from xknxeditor.app.plugins.project.messages import S as Messages
from xknxeditor.app.plugins.project.program_queue import OperationState, QueueItem
from xknxeditor.app.plugins.project.service import ProjectService
from xknxeditor.app.settings import load_settings, save_settings
from xknxeditor.app.settings_model import Setting
from xknxeditor.app.word_search import search_words

if TYPE_CHECKING:
    from editor_gui.app.palette import _PaletteRow  # pyright: ignore[reportPrivateUsage]
    from editor_mcp.context import McpContext
    from fastmcp import FastMCP


_FONT_PRESETS = (90, 100, 110, 125, 150)

# The inherited row renderer is static. Read the current query after the input
# field has consumed this frame's keystrokes.
_palette_query = ContextVar[Callable[[], str]]("palette_query", default=lambda: "")


class ShellApp(KnxGuiApp):
    docked_panels = False

    def __init__(self, catalog_path: Path) -> None:
        self._shell_theme = ""
        super().__init__(catalog_path)
        self._palette_search = PaletteSearch(tolerant=True)
        self._toasts.foreground = True
        self._theme_window.on_theme_selected = self._set_theme
        self._project_plugin._configure_panel.stack_narrow_fields = True  # pyright: ignore[reportPrivateUsage]
        self._project_plugin._program_queue_panel.draw_device = self._operation_device  # pyright: ignore[reportPrivateUsage]
        self._focus_requests: list[FocusRequest] = []
        self._shell_panel_source: tuple[str, tuple[BasePanel, ...]] | None = None
        self._shell_panels: list[PanelDefinition] = []
        self._pressed_device: tuple[int, float] | None = None
        self._last_device_click: tuple[int, float] | None = None
        self._project_plugin.topology_panel.compact_filter_hint = True
        self._project_plugin.topology_panel.on_device_row = (
            self._track_device_activation
        )
        spaces = self._project_plugin._spaces_panel  # pyright: ignore[reportPrivateUsage]
        spaces.compact_filter_hint = True
        spaces.expansion = BuildingExpansion(lambda: self.project_service.path)
        spaces.on_device_row = self._track_device_activation
        self._monitor_plugin.set_layout_toggler(
            self._monitor_plugin.toggle_monitor_extended
        )
        table = self._project_plugin._configure_panel._group_objects_table  # pyright: ignore[reportPrivateUsage]

        def dpt_names() -> dict[str, str]:
            return shown_master_names(self.connection_service.master)

        links = LinkDrop(
            self.project_service,
            self._flash_toast,
            self._warn_toast,
            dpt_names=dpt_names,
            toasts=self._toasts,
        )
        links.fallback = table.row_drop
        table.drag_object = links.drag_object
        table.row_drop = links
        self.group_reads = GroupValueReads(
            self.connection_service.can_reach_bus,
            lambda address: self.connection_service.send_group_value(
                address, GroupValueRead()
            ),
            cancel=lambda future: self.connection_service.cancel_operation(future),
            project_generation=lambda: self.project_service.generation,
        )
        self.connection_service.add_disconnected_listener(self._reads_disconnected)
        self.shell = Shell(
            self,
            natives=(
                group_addresses_view(
                    self.project_service,
                    self._warn_toast,
                    dpt_names,
                    link_drop=links,
                    group_reads=self.group_reads,
                    device_labels=self._device_labels,
                    latest_value=self._monitor_plugin.service.latest_text,
                ),
            ),
        )

        table.responsive = True
        table.address_list_button = self.shell.address_list_button
        self._mcp.register_tools = self._register_tools

    def _reads_disconnected(self) -> None:
        if not self._connection_session.opened_for_operations:
            self.group_reads.disconnected()

    def _register_tools(self, mcp: FastMCP, ctx: McpContext) -> None:
        from editor_shell.tools import register

        register(
            mcp,
            ctx,
            self.shell,
            self.group_reads,
            buildings=self._project_plugin._spaces_panel,  # pyright: ignore[reportPrivateUsage]
        )

    def _general_settings(self) -> list[Setting]:
        settings = super()._general_settings()
        for index, setting in enumerate(settings):
            if setting.key == "theme":
                settings[index] = replace(
                    setting, get=lambda: self._shell_theme, choices=theme.choices
                )
            elif setting.key == "device_label_order":
                settings[index] = replace(setting, set=self._set_device_label_order)
        return [*settings, expansion_setting()]

    def _set_device_label_order(self, order: object) -> None:
        self._device_labels.set_order(order)
        self.shell.refresh_tab_titles()

    def _render_view_menu(self) -> None:
        current = FontScaleSlider.get()
        if imgui.begin_menu(f"{S.THEME_FONT_SCALE} ({current} %)"):
            for percent in _FONT_PRESETS:
                if imgui.menu_item(f"{percent} %", "", current == percent)[0]:
                    FontScaleSlider.set(percent)
            imgui.end_menu()
        super()._render_view_menu()

    def _palette_commands(self) -> list[PaletteItem]:
        return [
            *super()._palette_commands(),
            *(
                PaletteItem(
                    f"{S.THEME_FONT_SCALE} {percent} %",
                    S.MENU_VIEW,
                    partial(FontScaleSlider.set, percent),
                )
                for percent in _FONT_PRESETS
            ),
        ]

    def _current_theme(self) -> str:
        return self._shell_theme

    def _quick_themes(self) -> list[tuple[str, str]]:
        return [
            (label, name) for name, label in theme.xknx_choices()
        ] + super()._quick_themes()

    def _set_theme(self, name: object) -> None:
        value = str(name)
        if value in theme.THEMES:
            super()._set_theme(theme.base_theme(value).name)
            theme.apply_xknx(theme.THEMES[value])
        else:
            super()._set_theme(value)
        self._shell_theme = value
        data = load_settings("app")
        data["shell_theme"] = value
        save_settings("app", data)

    def _render_theme_setting(self) -> None:
        choices = theme.choices()
        imgui.set_next_item_width(-1)
        if begin_combo("##theme", dict(choices).get(self._shell_theme, "")):
            for name, label in choices:
                if imgui.selectable(label, name == self._shell_theme)[0]:
                    self._set_theme(name)
            end_combo()
        if self._shell_theme not in theme.THEMES and imgui.button(
            S.SETTING_THEME_CUSTOMIZE
        ):
            imgui.close_current_popup()
            self._theme_window.open = True

    def _start_style(self) -> None:
        apply_start_style()
        imgui.get_style().font_size_base = tokens.BODY_SIZE
        if self._shell_theme in theme.THEMES:
            theme.apply_xknx(theme.THEMES[self._shell_theme])

    def _handle_shortcuts(self, *, palette_k: bool = True) -> None:
        super()._handle_shortcuts(palette_k=palette_k)

    def _render_command_palette(self) -> None:
        token = _palette_query.set(lambda: self._palette_query)
        try:
            super()._render_command_palette()
        finally:
            _palette_query.reset(token)

    @staticmethod
    def _render_palette_row(
        row: _PaletteRow, index: int, current: bool, keyed: bool
    ) -> bool:
        start = imgui.get_cursor_screen_pos()
        width = imgui.get_content_region_avail().x
        clicked = KnxGuiApp._render_palette_row(row, index, current, keyed)
        words = search_words(_palette_query.get()())
        if words:
            mark_matches(row.label, words, start)
            if row.where:
                mark_matches(
                    row.where,
                    words,
                    imgui.ImVec2(
                        start.x + width - imgui.calc_text_size(row.where).x, start.y
                    ),
                )
            for line, text in enumerate(row.below, 1):
                mark_matches(
                    text,
                    words,
                    imgui.ImVec2(
                        start.x,
                        start.y + line * imgui.get_text_line_height_with_spacing(),
                    ),
                )
        return clicked

    def configure_layout(
        self, runner_params: hello_imgui.RunnerParams, ini_path: Path
    ) -> None:
        self._shell_theme = theme.configure(runner_params)
        runner_params.callbacks.setup_imgui_style = self._start_style
        runner_params.callbacks.load_additional_fonts = partial(
            load_fonts, fractional_advances=True
        )
        runner_params.imgui_window_params.show_menu_bar = False
        window = hello_imgui.DockableWindow()
        window.label = "###shell"
        window.dock_space_name = "MainDockSpace"
        window.gui_function = self.draw_workspace
        # The shell draws to the window's edges itself (see Shell.render).
        window.imgui_window_flags = (
            imgui.WindowFlags_.no_scrollbar | imgui.WindowFlags_.no_scroll_with_mouse
        )
        window.can_be_closed = False
        window.include_in_view_menu = False
        docking = hello_imgui.DockingParams()
        docking.layout_name = "New"
        docking.docking_splits = []
        docking.dockable_windows = [window]
        # The shell draws its own tabs: no tab bar for its one window (nor the small triangle
        # that brings back a tab bar hidden automatically).
        docking.main_dock_space_node_flags = (
            imgui.DockNodeFlags_.passthru_central_node
            | imgui.internal.DockNodeFlagsPrivate_.no_tab_bar
        )
        runner_params.docking_params = docking

    def draw_workspace(self) -> None:
        self.poll_frame()
        session = self._connection_session
        if (
            session.state == ConnectionState.DISCONNECTING
            and not session.opened_for_operations
        ):
            self.group_reads.clear()
        else:
            self.group_reads.pump()
        bg = imgui.get_style().color_(imgui.Col_.window_bg)
        tokens.set_theme(
            tokens.Theme.LIGHT if bg.x + bg.y + bg.z > 1.5 else tokens.Theme.DARK
        )
        with selected_tab_overline():
            self.shell.render()

    def _save_layout_state(self) -> None:
        """Workspace changes are stored when made. Leave the dock settings alone."""

    def _render_welcome(self) -> None:
        """The workspace draws its own welcome screen."""

    def _render_status_bar(self) -> None:
        """The workspace shows connection and operation status in its own bars."""

    def _focus_operations(self) -> None:
        self.shell.operation_added()

    def _palette_panels(self) -> list[PaletteItem]:
        items: list[PaletteItem] = []
        tabbed = {
            "catalog": self._catalog_plugin.panel,
            "monitor": self._monitor_plugin.panel,
            "tools": self._project_plugin.tools_panel,
        }
        for panel in self.panels():

            def show(name: str = panel.name) -> None:
                self.shell.open_panel(name)

            items.append(PaletteItem(panel.label, S.MENU_PANELS, show))
            if panel.name in tabbed:
                items.extend(tab_items(panel.label, tabbed[panel.name], show))
        return items

    def _track_device_activation(
        self, node_id: int, clicked: bool, keyboard: bool
    ) -> None:
        # A tree leaf selects on press and need not be the deactivated item on
        # release. Match the press by device even if selection rebuilt the row.
        if clicked:
            self._pressed_device = node_id, float(imgui.get_io().mouse_clicked_time[0])
        enter = imgui.is_item_focused() and (
            imgui.is_key_pressed(imgui.Key.enter, False)
            or imgui.is_key_pressed(imgui.Key.keypad_enter, False)
        )
        if keyboard or enter:
            self._last_device_click = None
            self.shell.activate_device(node_id, pin=enter)
        elif imgui.is_mouse_released(0) and imgui.is_item_hovered():
            io = imgui.get_io()
            pressed = float(io.mouse_clicked_time[0])
            if self._pressed_device != (node_id, pressed):
                return
            self._pressed_device = None
            previous = self._last_device_click
            self._last_device_click = None
            if (
                imgui.internal.is_mouse_drag_past_threshold(0)
                or io.key_ctrl
                or io.key_shift
            ):
                return
            double = (
                previous is not None
                and previous[0] == node_id
                and 0 < pressed - previous[1] <= pin_interval()
            )
            if not double:
                self._last_device_click = node_id, pressed
            self.shell.activate_device(node_id, pin=double)

    @property
    def project_service(self) -> ProjectService:
        return self._project_service

    @property
    def connection_service(self) -> ConnectionService:
        return self._connection_service

    def panels(self) -> list[PanelDefinition]:
        """The same translated definitions until the locale or source panels change."""
        source = (get_locale(), tuple(self.get_all_panels()))
        if source != self._shell_panel_source:
            self._shell_panel_source = source
            self._shell_panels = [
                PanelDefinition(
                    p.name,
                    _DOCK_LABELS[p.name]() if p.name in _DOCK_LABELS else p.label,
                    p.dock,
                    guarded(
                        f"panel {p.name}", p.render, not_saved=self._show_not_saved
                    ),
                    summary=partial(self._summary, p.name, p.label),
                    render_bound=partial(self._render_bound, p.name)
                    if p.name
                    in {
                        "editor",
                        "manufacturer",
                        "device",
                        "comment",
                        "group_addresses",
                    }
                    else None,
                    projectless=p.name in {"catalog", "logger", "monitor", "recover"},
                    singleton="configure"
                    if p.name in {"editor", "device", "manufacturer"}
                    else None,
                )
                for p in source[1]
            ]
        return self._shell_panels

    def _operation_device(self, item: QueueItem, label: str) -> None:
        if (
            item.generation != self.project_service.download_generation
            or not self.selection_exists("device", str(item.node_id))
        ):
            imgui.text_unformatted(label)
            return
        width = min(
            imgui.get_content_region_avail().x,
            imgui.calc_text_size(label).x + 2 * imgui.get_style().frame_padding.x,
        )
        if literal_text_button("device", label, imgui.ImVec2(width, touch_height(0))):
            self.shell.select_operation_device(item.node_id)

    def _summary(self, name: str, label: str) -> str:
        project = self.project_service
        if name == "logger":
            return f"{label} ({len(self._log_service.get_records())})"
        if name == "catalog":
            return f"{label} ({len(self._catalog_service.get_products())})"
        if name == "recover":
            return f"{S.EXPORT_SUMMARY_DEVICES} ({len(self._recover_plugin.service.entries)})"
        if name == "monitor":
            return self._monitor_summary(
                MonitorKind.BUS
                if self.monitor_destination == "bus_monitor"
                else MonitorKind.GROUP
            )
        if not project.is_open or project.loading:
            return ""
        if name == "health":
            service = self._health_plugin.service
            findings = service.findings(late=True)
            if not findings:
                return Health.HEALTH_ALL_GOOD
            hidden = service.hidden_checks()
            counts = Counter(f.severity for f in findings if f.check not in hidden)
            return "\n".join(
                f"{severity_label(level)} ({counts[level]})" for level in SEVERITY_ORDER
            )
        if name == "buildings":
            return f"{label} ({len(project.get_space_tree())})"
        if name == "history":
            return (
                entries[0].display_text
                if (entries := project.history())
                else Project.HISTORY_NO_HISTORY
            )
        if name == "bus_diagram":
            lines = sum(len(project.get_lines(area.id)) for area in project.get_areas())
            devices = len(project.devices) + len(project.unloaded_devices)
            return f"{Diagram.BUS_DIAGRAM_COL_LINES} ({lines}) · {Diagram.BUS_DIAGRAM_COL_DEVICES} ({devices})"
        if name == "project_info":
            return f"{Project.TOOLS_DIFF_DEVICES} ({len(project.devices) + len(project.unloaded_devices)}) · {Messages.PANEL_GROUP_ADDRESSES} ({len(project.group_addresses)})"
        if name in {"group_addresses", "timeline"}:
            count = len(project.group_addresses)
            return S.STATUS_GROUP_ADDRESSES(count).format(count=count)
        return ""

    def _render_bound(self, name: str, selection: Selection) -> bool:
        """A tab owns its target even when another panel changes the global selection."""
        plugin = self._project_plugin
        kind, ref = selection
        kind = GROUP_ADDRESS_KINDS.get(kind, kind)
        ident = int(ref)
        before = self.selection()

        def render() -> None:
            if name == "comment":
                plugin._comment_panel.render((kind, ident))  # pyright: ignore[reportPrivateUsage]
            elif name == "group_addresses":
                plugin._group_addresses_panel.render(ident)  # pyright: ignore[reportPrivateUsage]
            elif kind == "device":
                device = self.project_service.find_device_by_node_id(ident)
                if device is None:
                    return
                panel = plugin._configure_panel  # pyright: ignore[reportPrivateUsage]
                if name == "editor":
                    panel.render(device)
                elif name == "device":
                    panel.render_device(device)
                else:
                    panel.render_manufacturer(device)
            elif name == "device":
                plugin._render_details(  # pyright: ignore[reportPrivateUsage]
                    ("space", ident) if kind == "space" else ("element", (kind, ident))
                )

        guarded(f"panel {name}", render, not_saved=self._show_not_saved)()
        return self.selection() != before

    @property
    def _home_assistant(self) -> HomeAssistantPlugin | None:
        return next(
            (i for i in self._integrations if isinstance(i, HomeAssistantPlugin)), None
        )

    def render_device_programming(self, node_id: int | None = None) -> None:
        self._project_plugin.render_device_programming(node_id)

    @property
    def monitor_destination(self) -> MonitorAction | None:
        mode = self._monitor_plugin.panel.current_tab
        if mode == MonitorKind.BUS.value:
            return "bus_monitor"
        if mode == MonitorKind.GROUP.value:
            return "group_monitor"
        return None

    def shell_menu_disabled_reason(self, action: MenuAction) -> str | None:
        if action == "home_assistant" and self._home_assistant is None:
            return S.SHELL_HOME_ASSISTANT_UNAVAILABLE
        return None

    def _monitor_summary(self, kind: MonitorKind) -> str:
        monitor = self._monitor_plugin.service
        if monitor.channel(kind).session:
            return Monitor.STATUS_RECORDING
        return (
            Monitor.STATUS_STOPPED
            if monitor.is_connected()
            else Monitor.MONITOR_DISCONNECTED
        )

    def shell_action_summary(self, action: MenuAction | DirectAction) -> str:
        if action == "connection":
            return self.connection_status()[0]
        if action in ("group_monitor", "bus_monitor"):
            kind = MonitorKind.BUS if action == "bus_monitor" else MonitorKind.GROUP
            return self._monitor_summary(kind)
        if action == "backups":
            return str(self._backups_plugin.service.root)
        if action == "keyring":
            path = self._keyring_plugin.service.path
            return path.name if path is not None else KeyringS.KEYRING_EMPTY
        if action == "export_signing":
            return f"{S.EXPORT_SUMMARY_FORMAT} (.knxproj)"
        return ""

    def render_shell_menu(self, action: MenuAction) -> None:
        if action == "connection":
            if self.connection_service.block_bus_writes:
                style = imgui.get_style()
                viewport = imgui.get_main_viewport().work_size.x
                width = min(
                    px(280), viewport - 2 * (tokens.space(2) + style.window_padding.x)
                )
                notice = "\n".join(
                    wrap_lines(
                        _connection_strings.STATUS_WRITES_BLOCKED_HINT,
                        width - 2 * style.frame_padding.x,
                    )
                )
                height = imgui.calc_text_size(notice).y + 2 * style.frame_padding.y
                imgui.push_style_color(
                    imgui.Col_.text, tokens.color("status.warning.text")
                )
                imgui.push_style_var(
                    imgui.StyleVar_.button_text_align, imgui.ImVec2(0, 0.5)
                )
                clicked = imgui.button(
                    f"{notice}###bus_write_settings",
                    imgui.ImVec2(width, max(height, touch_height(0))),
                )
                imgui.pop_style_var()
                imgui.pop_style_color()
                if clicked:
                    imgui.close_current_popup()
                    self._settings_window.open(CONNECTION_SETTINGS_PAGE)
                    return
                imgui.separator()
            self._connection_plugin.render_menu()
        elif action == "keyring":
            self._keyring_plugin.render_menu()
        elif action == "home_assistant":
            if self._home_assistant is not None:
                self._home_assistant.render_menu()
        elif action == "export_signing":
            if imgui.menu_item(
                S.MENU_EXPORT_KNXPROJ, SHORTCUT.EXPORT, False, self.project_open()
            )[0]:
                self._export_knxproj()
            if imgui.menu_item(S.SIGNING_KEY_BUTTON, "", False)[0]:
                self._signing_plugin.open_window()

    def run_shell_action(self, action: DirectAction) -> None:
        if action == "backups":
            self._backups_plugin.show_window()
        else:
            self._monitor_plugin.panel.open_tab(
                MonitorKind.BUS.value
                if action == "bus_monitor"
                else MonitorKind.GROUP.value
            )

    def render_app_menu(self) -> None:
        """The menus of the menu bar and Settings…, inside the shell's menu."""
        for label, render in self._menus():
            if imgui.begin_menu(label):
                render()
                imgui.end_menu()
        imgui.separator()
        if not self.project_open() and imgui.menu_item(S.WELCOME_RECOVER, "", False)[0]:
            self.recover_project()
        if imgui.menu_item(S.MENU_SETTINGS, SHORTCUT.SETTINGS, False)[0]:
            self._settings_window.open()

    def open_palette(self) -> None:
        self._open_palette()

    def open_settings(self) -> None:
        self._settings_window.open()

    def connection_status(self) -> tuple[str, str]:
        connection = self._connection_session
        if connection.busmonitor_active:
            return S.STATUS_PILL_BUSMONITOR, "warning"
        if connection.state == ConnectionState.CONNECTED:
            return S.STATUS_PILL_CONNECTED, "success"
        if connection.state == ConnectionState.CONNECTING:
            return _connection_strings.STATUS_CONNECTING, "info"
        if connection.state == ConnectionState.ERROR:
            return _connection_strings.GW_ERROR, "error"
        return _connection_strings.STATUS_DISCONNECTED, "neutral"

    def operations_status(self) -> tuple[int, int]:
        queue = self._project_plugin.program_queue
        running = int(queue.current is not None) + int(
            self._project_plugin.operations.unqueued_bus_operation() is not None
        )
        return running, sum(
            item.state is OperationState.FAILED for item in queue.history
        )

    def selection(self) -> tuple[str, str] | None:
        selected = self.project_service.selected_element
        if self.project_service.selected_space_id is not None:
            return ("space", str(self.project_service.selected_space_id))
        if (
            selected is None
            and (device := self.project_service.selected_device) is not None
        ):
            return ("device", str(device.node_id))
        return (selected[0], str(selected[1])) if selected is not None else None

    def selection_exists(self, kind: str, ref: str) -> bool:
        kind = GROUP_ADDRESS_KINDS.get(kind, kind)
        try:
            element_id = int(ref)
        except ValueError:
            return False
        project = self._project_service
        if kind == "device":
            return project.find_device_by_node_id(element_id) is not None
        if kind == "space":
            return project.find_space(element_id) is not None
        if kind == "group_address":
            return project.get_group_address(element_id) is not None
        return project.element_details(kind, element_id) is not None

    def selection_title(self, kind: str, ref: str) -> str | None:
        kind = GROUP_ADDRESS_KINDS.get(kind, kind)
        project = self._project_service
        element_id = int(ref)
        if kind == "device":
            device = project.find_device_by_node_id(element_id)
            if device is None:
                return None
            return device_label_for(
                device,
                description_first=self._device_labels.description_first,
                address=device.individual_address or project.parked_address(element_id),
            ).title
        if kind == "space":
            space = project.find_space(element_id)
            return space.name if space is not None else None
        details = project.element_details(kind, element_id)
        if details is not None:
            return f"{details.prefix}{details.address} {details.name}".strip()
        return None

    def select(self, kind: str, ref: str, *, reveal: bool = True) -> None:
        project = self._project_service
        if not kind:
            project.selected_device = None
            return
        element_id = int(ref)
        native = kind in GROUP_ADDRESS_KINDS
        kind = GROUP_ADDRESS_KINDS.get(kind, kind)
        if kind == "device":
            project.selected_device = project.find_device_by_node_id(element_id)
        elif kind == "space":
            project.selected_space_id = element_id
        else:
            if kind == "group_address" and reveal and not native:
                project.request_group_address(element_id)
            project.select_element(kind, element_id)

    def take_focus_requests(self) -> list[FocusRequest]:
        requests, self._focus_requests = self._focus_requests, []
        return requests

    def project_open(self) -> bool:
        return self._project_service.is_open

    def open_project_dialog(self) -> None:
        self._open_project()

    def new_project(self) -> None:
        self._new_project()

    def recover_project(self) -> None:
        self._recover_plugin.open_window()

    def _focus_panels(self) -> None:
        """In New: the panels asked to come to the front go to the shell, which has no docks."""
        project, plugin = self._project_service, self._project_plugin
        asked = {
            "editor": project.take_focus_editor(),
            "group_addresses": project.take_focus_group_addresses(),
            "tools": plugin.take_focus_tools(),
            "device": plugin.take_focus_device(),
            "catalog": plugin.take_focus_catalog(),
            "bus_diagram": project.take_focus_bus_diagram(),
            "buildings": project.take_focus_buildings(),
            plugin.take_focus_tree(): True,
            "recover": self._recover_plugin.take_focus_request(),
        }
        for name, wanted in asked.items():
            if not name or not wanted:
                continue
            selection = None
            if name in ("editor", "device"):
                selection = self.selection()
            elif (
                name == "group_addresses"
                and (ga := project.take_requested_group_address()) is not None
            ):
                selection = ("group_address", str(ga))
            self._focus_requests.append(FocusRequest(name, selection))

    @property
    def project_transition_pending(self) -> bool:
        return bool(self._after_edits) or self.project_service.loading
