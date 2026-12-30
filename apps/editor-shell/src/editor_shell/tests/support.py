"""The shell: workspaces and their sidebars, the views registry, hosted panels in tabs, focus
requests, the empty state, the layouts at 1000 and 600 px and what it keeps in the settings."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest
from editor_gui import web
from editor_gui.web.touch import TouchGestures
from imgui_bundle import imgui

from editor_shell.host import (
    DirectAction,
    FocusRequest,
    MenuAction,
    MonitorAction,
    PanelDefinition,
)
from editor_shell.shell import Shell
from editor_shell.strings import S
from editor_shell.views import (
    NativeView,
    ViewHost,
)
from editor_shell.widgets import sidebar as sidebar_module
from xknxeditor.app import settings

Rect = tuple[float, float, float, float]

# The panels of the editor, by their stable names.
PANEL_NAMES = (
    "topology",
    "buildings",
    "group_addresses",
    "editor",
    "device",
    "manufacturer",
    "comment",
    "mass_linker",
    "tools",
    "history",
    "project_info",
    "project_log",
    "operations",
    "catalog",
    "bus_diagram",
    "monitor",
    "logger",
    "health",
    "cockpit",
    "timeline",
    "recover",
)


class Host:
    """A stub app: panels that note where they were drawn, a project that can be closed."""

    project_transition_pending = False

    def __init__(self, names: tuple[str, ...] = PANEL_NAMES) -> None:
        self.drawn: list[tuple[str, str, int]] = []
        self.selected: list[tuple[str, str]] = []
        self.requests: list[FocusRequest] = []
        self.calls: list[str] = []
        self.is_open = True
        self.status = ("Disconnected", "neutral")
        self.operations = (0, 0)
        self._monitor_destination: MonitorAction | None = "group_monitor"
        self.failing: set[str] = set()
        self.project_service = SimpleNamespace(
            generation=0,
            revision=0,
            history=list,
            loading=False,
            selected_node_ids=set(),
            path=Path("/projects/Musterhaus.xknx"),
        )
        self.connection_service = SimpleNamespace(block_bus_writes=False)
        self._panels = [
            PanelDefinition(
                name,
                name.replace("_", " ").title(),
                "Main",
                self._render(name),
                projectless=name in {"catalog", "logger", "monitor", "recover"},
            )
            for name in names
        ]

    def _render(self, name: str) -> Callable[[], None]:
        def render() -> None:
            if name in self.failing:
                raise RuntimeError(f"{name} broke")
            window = imgui.internal.get_current_window()
            self.drawn.append((name, window.name, window.flags))
            imgui.text(name)

        return render

    def panels(self) -> list[PanelDefinition]:
        return self._panels

    @property
    def topology_activation_revision(self) -> int:
        return 0

    @property
    def topology_double_click_revision(self) -> int:
        return 0

    def render_device_programming(self, node_id: int | None = None) -> None:
        self.calls.append("programming")

    @property
    def monitor_destination(self) -> MonitorAction | None:
        return self._monitor_destination

    def render_app_menu(self) -> None:
        self.calls.append("menu")

    def shell_menu_disabled_reason(self, action: MenuAction) -> str | None:
        return (
            S.SHELL_HOME_ASSISTANT_UNAVAILABLE if action == "home_assistant" else None
        )

    def shell_action_summary(self, action: MenuAction | DirectAction) -> str:
        return self.status[0] if action == "connection" else ""

    def render_shell_menu(self, action: MenuAction) -> None:
        self.calls.append(action)

    def run_shell_action(self, action: DirectAction) -> None:
        self.calls.append(action)
        if action != "backups":
            self._monitor_destination = action

    def open_palette(self) -> None:
        self.calls.append("palette")

    def open_settings(self) -> None:
        self.calls.append("settings")

    def connection_status(self) -> tuple[str, str]:
        return self.status

    def operations_status(self) -> tuple[int, int]:
        return self.operations

    def select(self, kind: str, ref: str, *, reveal: bool = True) -> None:
        self.selected.append((kind, ref))

    def selection(self) -> tuple[str, str] | None:
        return self.selected[-1] if self.selected and self.selected[-1][0] else None

    def selection_exists(self, kind: str, ref: str) -> bool:
        return True

    def selection_title(self, kind: str, ref: str) -> str | None:
        return ref

    def take_focus_requests(self) -> list[FocusRequest]:
        requests, self.requests = self.requests, []
        return requests

    def project_open(self) -> bool:
        return self.is_open

    def open_project_dialog(self) -> None:
        self.calls.append("open")

    def new_project(self) -> None:
        self.calls.append("new")

    def recover_project(self) -> None:
        self.calls.append("recover")
        self.requests.append(FocusRequest("recover"))


@pytest.fixture
def data_dir(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    monkeypatch.setattr(settings, "config_dir", lambda: tmp_path)
    return tmp_path


@pytest.fixture
def context(data_dir: Path) -> Iterator[None]:
    ctx = imgui.create_context()
    imgui.get_io().set_ini_filename(None)
    io = imgui.get_io()
    io.display_size = imgui.ImVec2(1280, 700)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures
    yield
    imgui.destroy_context(ctx)
    web._touch[0] = False  # pyright: ignore[reportPrivateUsage]
    sidebar_module._rects.clear()  # pyright: ignore[reportPrivateUsage]


def frame(shell: Shell, width: float = 1280, height: float = 700) -> None:
    io = imgui.get_io()
    io.display_size = imgui.ImVec2(width, height)
    imgui.new_frame()
    imgui.set_next_window_pos(imgui.ImVec2(0, 0))
    imgui.set_next_window_size(imgui.ImVec2(width, height))
    imgui.begin(
        "###shell",
        None,
        imgui.WindowFlags_.no_decoration | imgui.WindowFlags_.no_saved_settings,
    )
    shell.render()
    imgui.end()
    imgui.end_frame()


def center(rect: Rect) -> tuple[float, float]:
    return (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2


def tap(shell: Shell, touch: TouchGestures, rect: Rect, width: int) -> None:
    """Exercise the browser's batched tap input with the real ImGui adapter."""
    x, y = center(rect)
    touch.handle({"p": "down", "x": x, "y": y}, 0)
    up = {"p": "up", "x": x, "y": y}
    if touch.needs_frame(up):
        touch.step(0)
        frame(shell, width)
    touch.handle(up, 0)
    for _ in range(5):
        touch.step(0)
        frame(shell, width)


def click(
    shell: Shell,
    rect: Rect,
    width: float = 1280,
    *,
    button: int = 0,
    height: float = 700,
) -> None:
    """Move to ``rect``, press and release there, a frame for each."""
    io = imgui.get_io()
    io.add_mouse_pos_event(*center(rect))
    frame(shell, width, height)
    io.add_mouse_button_event(button, True)
    frame(shell, width, height)
    io.add_mouse_button_event(button, False)
    frame(shell, width, height)


def settle_popup(draw: Callable[[], None]) -> None:
    """Use coordinates from the visible frame after ImGui centers a measured modal."""
    for _ in range(12):
        stack = imgui.get_current_context().open_popup_stack
        if not stack:
            return
        window = stack[len(stack) - 1].window
        if window is not None and not window.hidden:
            return
        draw()
    pytest.fail("popup did not settle")


# --- workspaces and the views registry ---------------------------------------


def _native(open_on_click: tuple[str, str] | None = None) -> NativeView:
    def list_render(view_host: ViewHost) -> None:
        imgui.text("list")
        if open_on_click is not None and imgui.button("open##native"):
            view_host.open_object(*open_on_click, "Light", pin=False)

    def editor_render(view_host: ViewHost, kind: str, ref: str) -> None:
        imgui.text(f"{kind}:{ref}")

    return NativeView(
        "ga_native",
        "Group Addresses",
        "#",
        list_render,
        editor_render,
        kinds=("group_address",),
        replaces="group_addresses",
    )
