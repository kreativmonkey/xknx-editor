"""What the shell needs from the app, as a protocol: the shell never imports ``editor_gui.main``,
so it can be drawn headless with a stub host."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, Protocol

from xknxeditor.app.plugins.base import PanelDefinition as BasePanel

if TYPE_CHECKING:
    from editor_shell.navigation import Selection
    from xknxeditor.app.plugins.connection.service import ConnectionService
    from xknxeditor.app.plugins.project.service import ProjectService

MenuAction = Literal["connection", "export_signing", "keyring", "home_assistant"]
MonitorAction = Literal["group_monitor", "bus_monitor"]
DirectAction = Literal["backups"] | MonitorAction


@dataclass(frozen=True, slots=True)
class FocusRequest:
    """A panel the app asked to bring to the front (the Editor after a device was chosen in another
    view, the Catalog for "Add → Devices…", …), by its stable name (``PanelDefinition.name``)."""

    panel: str
    selection: Selection | None = None


class ShellHost(Protocol):
    """The app as the shell sees it."""

    @property
    def project_service(self) -> ProjectService: ...

    @property
    def connection_service(self) -> ConnectionService: ...

    def panels(self) -> Sequence[PanelDefinition]:
        """Every translated panel. Keep the sequence identity while its contents stay the same."""
        ...

    @property
    def topology_activation_revision(self) -> int:
        """Increments on a completed device click or keyboard selection in Topology."""
        ...

    @property
    def topology_double_click_revision(self) -> int:
        """Increments on a completed device double-click in Topology."""
        ...

    def render_device_programming(self, node_id: int | None = None) -> None: ...

    @property
    def monitor_destination(self) -> MonitorAction | None:
        """The current Monitor mode's destination, or an explicit mode waiting to be drawn."""
        ...

    def shell_menu_disabled_reason(self, action: MenuAction) -> str | None: ...

    def shell_action_summary(self, action: MenuAction | DirectAction) -> str:
        """Compact summary of a menu or direct action in the wide side column."""
        ...

    def render_shell_menu(self, action: MenuAction) -> None: ...

    def run_shell_action(self, action: DirectAction) -> None: ...

    def render_app_menu(self) -> None:
        """The content of the app's menus (File, Edit, …), drawn inside an open menu or popup."""
        ...

    def open_palette(self) -> None: ...

    def open_settings(self) -> None: ...

    def connection_status(self) -> tuple[str, str]:
        """The connection as the top bar's pill shows it: a short word and its status role
        (success, warning, error, info, or neutral)."""
        ...

    def operations_status(self) -> tuple[int, int]:
        """The count of running operations and the count of failures in history."""
        ...

    def selection(self) -> Selection | None: ...

    def selection_exists(self, kind: str, ref: str) -> bool: ...

    def selection_title(self, kind: str, ref: str) -> str | None: ...

    def select(self, kind: str, ref: str, *, reveal: bool = True) -> None:
        """Make the element the selection. Use ``reveal=False`` to leave tree state alone."""
        ...

    def take_focus_requests(self) -> list[FocusRequest]:
        """The panels asked to come to the front since the last call."""
        ...

    def project_open(self) -> bool: ...

    @property
    def project_transition_pending(self) -> bool: ...

    def open_project_dialog(self) -> None: ...

    def new_project(self) -> None: ...

    def recover_project(self) -> None: ...


@dataclass
class PanelDefinition(BasePanel):
    # Draws fixed object details and reports an explicit selection made during the draw.
    render_bound: Callable[[Selection], bool] | None = None
    summary: Callable[[], str] | None = None
    # New can keep this panel in the editor when there is no open project.
    projectless: bool = False
    # Views sharing one selection-bound renderer use the same key in the New shell.
    singleton: str | None = None
