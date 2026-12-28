"""Auxiliary panel registry and the responsive Operations sheet."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from editor_gui.plugins.project.strings import S as PROJECT
from editor_gui.widgets.dpi import px
from editor_gui.widgets.flow import button_width
from editor_gui.widgets.icon_button import ICON_ERROR
from imgui_bundle import imgui

from editor_shell.strings import S
from editor_shell.widgets.sidebar import SidebarBadge, SidebarItem
from editor_shell.widgets.tokens import TypeStyle, color, push_type, space, touch_height

SHEET_WIDTH = 420.0

if TYPE_CHECKING:
    from editor_shell.shell import Shell


@dataclass(frozen=True)
class PanelStatus:
    badge: SidebarBadge | None
    summary: str


@dataclass(frozen=True)
class AuxiliaryPanel:
    key: str
    label: Callable[[], str]
    icon: str
    render: Callable[[Shell], None]
    status: Callable[[int, int], PanelStatus] | None = None
    requires: str | None = None


def operation_summary(running: int, failed: int) -> str:
    labels: list[str] = []
    if running:
        labels.append(S.SHELL_OPERATIONS_RUNNING(running).format(count=running))
    if failed:
        labels.append(S.SHELL_OPERATIONS_FAILED(failed).format(count=failed))
    return " · ".join(labels)


def _operation_status(running: int, failed: int) -> PanelStatus:
    badge = (
        SidebarBadge(str(failed), "error", ICON_ERROR)
        if failed
        else SidebarBadge(str(running), "info")
        if running
        else None
    )
    return PanelStatus(badge, operation_summary(running, failed))


PANELS = (
    AuxiliaryPanel(
        "inspector",
        lambda: S.SHELL_INSPECTOR,
        "",
        lambda shell: shell.render_sidebar_inspector(),
    ),
    AuxiliaryPanel(
        "operations",
        lambda: PROJECT.PANEL_OPERATIONS,
        "",
        lambda shell: shell.render_sidebar_operations(),
        _operation_status,
        "operations",
    ),
)


def rail_item(panel: AuxiliaryPanel, running: int, failed: int) -> SidebarItem:
    status = panel.status(running, failed) if panel.status else PanelStatus(None, "")
    return SidebarItem(
        panel.key,
        panel.label(),
        panel.icon,
        rail_badge=status.badge,
        tooltip_detail=status.summary,
    )


def operations_sheet(
    *,
    narrow: bool,
    focus: bool,
    render: Callable[[], None],
) -> bool:
    """Show Operations at the right edge or full screen. Return whether to keep it open."""
    viewport = imgui.get_main_viewport()
    pos, size = viewport.work_pos, viewport.work_size
    if not narrow:
        width = min(px(SHEET_WIDTH), size.x)
        pos = imgui.ImVec2(pos.x + size.x - width, pos.y)
        size = imgui.ImVec2(width, size.y)
    imgui.set_next_window_pos(pos)
    imgui.set_next_window_size(size)
    if focus:
        imgui.set_next_window_focus()
    imgui.push_style_color(imgui.Col_.window_bg, color("bg.surface"))
    imgui.push_style_var(
        imgui.StyleVar_.window_padding, imgui.ImVec2(space(4), space(3))
    )
    shown, _ = imgui.begin(
        "###xknx_operations_sheet",
        flags=imgui.WindowFlags_.no_decoration
        | imgui.WindowFlags_.no_saved_settings
        | imgui.WindowFlags_.no_move
        | imgui.WindowFlags_.no_docking,
    )
    imgui.pop_style_var()
    imgui.pop_style_color()
    keep_open = True
    if shown:
        label = S.SHELL_BACK if narrow else S.BTN_CLOSE
        keep_open = not imgui.button(
            f"{label}##close_operations",
            imgui.ImVec2(touch_height(button_width(label)), touch_height(0)),
        ) and not imgui.shortcut(imgui.Key.escape)
        if keep_open:
            with push_type(TypeStyle.title):
                imgui.text_unformatted(PROJECT.PANEL_OPERATIONS)
            if imgui.begin_child("##operations_body"):
                render()
            imgui.end_child()
    imgui.end()
    return keep_open
