"""The New interface: one window (``###shell``) that draws its own top bar, the sidebar of the
current workspace's views, the list column of a native view and the editor tabs, which host the
app's panels unchanged. It reaches the app only through
:class:`~editor_shell.host.ShellHost`.

The layout follows the width (see :mod:`editor_shell.layout`): from 1000 px everything side
by side; from 600 px the sidebar as icons and the list as a drawer; below that the navigation as
a drawer and the list and the editor one after the other, with a back button."""

from __future__ import annotations

import logging
from collections import deque
from collections.abc import Callable, Generator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from math import ceil, floor, isfinite
from typing import TYPE_CHECKING, Any, Literal, cast

from editor_gui.plugins.project.strings import S as PROJECT
from editor_gui.strings import get_locale
from editor_gui.widgets.dpi import px
from editor_gui.widgets.flow import button_width
from editor_gui.widgets.icon_button import ICON_ERROR
from imgui_bundle import imgui

from editor_shell import budget, layout, workspaces
from editor_shell.budget import Side
from editor_shell.focus import FocusRouter
from editor_shell.groups import LIMIT as GROUP_LIMIT
from editor_shell.groups import Direction as SplitDirection
from editor_shell.groups import Group, GroupLayout, Split
from editor_shell.host import FocusRequest, MenuAction, ShellHost
from editor_shell.navigation import (
    Direction,
    Location,
    NavigationHistory,
    Selection,
)
from editor_shell.stack import PanelStack
from editor_shell.strings import S
from editor_shell.views import (
    GROUP_ADDRESS_KINDS,
    GROUP_ADDRESSES,
    DirectView,
    HostedPanel,
    HostedSplit,
    ListView,
    MenuView,
    NativeView,
    View,
    object_key,
    opens_tab,
    panel_key,
    registry,
    replacements,
    tab_target,
)
from editor_shell.widgets import editor_groups, right_sidebar, shell_topbar
from editor_shell.widgets.activity_rail import (
    ColumnControls,
    Pick,
    activity_rail,
    edge_strip,
    panel_column,
)
from editor_shell.widgets.edit_commit import (
    EditBarrier,
    edit_being_stored,
    edit_blocks_transition,
)
from editor_shell.widgets.editor_tabs import EditorTabs, Tab, pin_interval
from editor_shell.widgets.inspector import Inspector
from editor_shell.widgets.shell_topbar import TopbarState, topbar
from editor_shell.widgets.sidebar import (
    SidebarGroup,
    sidebar,
    sidebar_layout,
)
from editor_shell.widgets.splitter import (
    calm_gutter_width,
    clamp_width,
    last_rect,
    splitter,
)
from editor_shell.widgets.text import fit_text
from editor_shell.widgets.tokens import (
    TypeStyle,
    color,
    color_u32,
    push_type,
    space,
    touch_frame_padding,
    touch_height,
)
from xknxeditor.app.plugins.project.messages import S as PROJECT_M
from xknxeditor.app.settings import load_settings, save_settings

if TYPE_CHECKING:
    from editor_shell.host import PanelDefinition
    from editor_shell.views_ga.expansion import ExpansionAction, TreeLocation
    from editor_shell.views_ga.model import Row, TreeRows

__all__ = ["FocusRequest", "Shell", "ShellHost"]

Rect = tuple[float, float, float, float]

_MENU_POPUP = "##shell_app_menu"
_ACTION_POPUP = "##shell_action_menu"
# The list column's width (logical pixels): the default and its range.
_LIST_WIDTH = 280.0
_RIGHT_WIDTH = 320.0
_STACKS_KEY = "shell_stacks"
_GROUPS_KEY = "shell_editor_groups"
_TREE_PREFIX = "tree:"
_BUDGET_HINT_KEY = "shell_budget_hint_seen"
_BACK_ICON = ""  # Font Awesome "angle-left"
_LIST_ICON = ""  # Font Awesome "list-ul"
_PANEL_OBJECT_KINDS = {"editor": "device", "group_addresses": "group_address"}

_NO_SCROLL = imgui.WindowFlags_.no_scrollbar | imgui.WindowFlags_.no_scroll_with_mouse
_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class _SelectionSwitch:
    source: str | None
    # Focus requests specify a destination panel.
    panel: str | None = None
    # Directed navigation supplies its own object. Tree selection is read at apply time.
    requested_selection: Selection | None = None


@dataclass(frozen=True)
class _QueuedNavigation:
    request_id: int
    action: Callable[[], object] | _SelectionSwitch
    edit: EditBarrier


def _save(key: str, value: object) -> None:
    data = load_settings("app")
    data[key] = value
    save_settings("app", data)


def _rect() -> Rect:
    low, high = imgui.get_item_rect_min(), imgui.get_item_rect_max()
    return (low.x, low.y, high.x, high.y)


@contextmanager
def _bound_ids(key: str | None) -> Generator[None]:
    _, binding = tab_target(key) if key is not None else (None, None)
    if binding is None:
        yield
        return
    imgui.push_id(object_key(*binding))
    try:
        yield
    finally:
        imgui.pop_id()


def _begin_flat_child(name: str, size: imgui.ImVec2, background: str | None) -> bool:
    """A child without padding (and in ``background``): the style is pushed only for its
    ``begin_child``, so what is drawn inside keeps the usual one."""
    imgui.push_style_var(imgui.StyleVar_.window_padding, imgui.ImVec2(0, 0))
    if background is not None:
        imgui.push_style_color(imgui.Col_.child_bg, color(background))
    shown = imgui.begin_child(name, size, imgui.ChildFlags_.none, _NO_SCROLL)
    if background is not None:
        imgui.pop_style_color()
    imgui.pop_style_var()
    return shown


class Shell:
    def __init__(self, host: ShellHost, natives: Sequence[NativeView] = ()) -> None:
        self._host = host
        self._natives = tuple(natives)
        data = load_settings("app")
        self.workspace = workspaces.workspace(str(data.get("shell_workspace", ""))).id
        self.inspector = Inspector(self._save_inspector, self._request_navigation)
        self._inspector_page: str | None = None
        self._restore_inspector()
        self._legacy_expanded = bool(data.get("shell_sidebar_expanded", True))
        labels = data.get("shell_rail_labels")
        self._rail_labels = labels if isinstance(labels, bool) else None
        self.list_width = self._clamp_width(
            float(data.get("shell_list_width", _LIST_WIDTH))
        )
        self.right_width = clamp_width(
            float(
                data.get(
                    "shell_right_width", data.get("shell_inspector_width", _RIGHT_WIDTH)
                )
            ),
            budget.RIGHT_MIN,
            budget.RIGHT_MAX,
        )
        self._resized_width: float | None = None
        self._resized_right: float | None = None
        self._left = PanelStack((), ())
        self._right = PanelStack((), ())
        self._list_id = ""
        self._stack_workspace = ""
        self._viewport_width = 1600.0
        self._opening_side: Side = "left"
        self._stack_resizing = False
        self._budget_hint_seen = data.get(_BUDGET_HINT_KEY) is True
        self._budget_hint: tuple[Side, float] | None = None
        self.focus_mode = False
        self.operations_sheet = False
        self._operations_sheet_focus = False
        self._badge_pending = False
        self._badge_until = 0.0
        self._operation_selection: Selection | None = None
        self._operation_edit: tuple[str, int, Selection] | None = None
        self.groups = GroupLayout()
        self._persist_groups = False
        self._group_edit: Callable[[], object] | None = None
        self._live_panels: dict[str, int] = {}
        # The view selected in the sidebar (its id; "" for none).
        self.view = ""
        self.form: layout.Form | None = None
        # The drawers: the navigation (narrow) and the list (medium).
        self.nav_open = False
        self.list_open = False
        self._sidebar_click: tuple[str, float] | None = None
        self._nav_close_at: float | None = None
        self._drill_at: float | None = None
        # Narrow: the editor is shown instead of the list (the back button returns).
        self.stacked = False
        # Screen rectangles of the shell's own parts drawn last (empty-state buttons, list,
        # list button, back button, scrim), for tests.
        self.rects: dict[str, Rect] = {}
        self._router = FocusRouter(self._focus_request)
        self._generation: int | None = None
        self._revision: int | None = None
        self._edit_revision: int | None = None
        self._history_head: object = None
        self._navigation: deque[_QueuedNavigation] = deque()
        self._navigation_serial = 0
        self._navigation_results: deque[dict[str, int | str]] = deque(maxlen=10)
        self._drawing = False
        self._history = NavigationHistory()
        self._locale = ""
        self._panel_source: Sequence[PanelDefinition] = ()
        self._panels: dict[str, PanelDefinition] = {}
        self._views: dict[str, View] = {}
        self._replacements: dict[str, str] = {}
        self._groups: dict[str, list[SidebarGroup]] = {}
        self._menu_at: imgui.ImVec2 | None = None
        self._pending_menu: MenuAction | None = None
        self._action_menu: MenuAction | None = None

    # --- what the shell knows ---------------------------------------------------------

    @property
    def host(self) -> ShellHost:
        return self._host

    @property
    def tabs(self) -> EditorTabs:
        return self.groups.group(self.groups.active).strip

    def _all_tabs(self) -> list[Tab]:
        return [tab for group in self.groups.leaves() for tab in group.strip.tabs]

    def _refresh_views(self) -> None:
        panels = self._host.panels()
        locale = get_locale()
        if self._locale == locale and panels is self._panel_source:
            return
        self._locale, self._panel_source = locale, panels
        self._panels = {panel.name: panel for panel in panels}
        self._views = registry(panels, self._natives)
        self._replacements = replacements(self._views)
        self._groups.clear()
        self._restore_columns()
        for tab in self._all_tabs():
            name, _ = tab_target(tab.key)
            if (name is not None and name not in self._panels) or (
                tab.key.startswith(_TREE_PREFIX)
                and tab.key.removeprefix(_TREE_PREFIX) not in self._views
            ):
                self.groups.close_tab(tab.key)
        self.refresh_tab_titles()

    def refresh_tab_titles(self) -> None:
        for group in self.groups.leaves():
            for tab in group.strip.tabs:
                title = self._tab_title(tab.key, tab.title)
                if title is not None:
                    group.strip.rename(tab.key, title)

    def _panel_title(self, panel: PanelDefinition, selection: Selection | None) -> str:
        if selection is not None and (title := self._host.selection_title(*selection)):
            return title if panel.name == "editor" else f"{title} · {panel.label}"
        return panel.label

    def views(self) -> dict[str, View]:
        self._refresh_views()
        return self._views

    def sidebar_groups(self) -> list[SidebarGroup]:
        self._refresh_views()
        return self._sidebar_groups()

    def _sidebar_groups(self) -> list[SidebarGroup]:
        groups = self._groups.get(self.workspace)
        if groups is None:
            groups = workspaces.sidebar_groups(
                workspaces.workspace(self.workspace), self._views
            )
            self._groups[self.workspace] = groups
        return groups

    @property
    def expanded(self) -> bool:
        """Whether the wide left column is expanded."""
        self._refresh_views()
        return not self._left.collapsed

    def _right_entries(self) -> tuple[right_sidebar.AuxiliaryPanel, ...]:
        return tuple(
            panel
            for panel in right_sidebar.PANELS
            if panel.requires is None or panel.requires in self._panels
        )

    def _restore_columns(self) -> None:
        left = tuple(
            item.id for group in self._sidebar_groups() for item in group.items
        )
        # A list can also be requested from an editor or MCP in another workspace.
        lists = tuple(
            key
            for key, view in self._views.items()
            if isinstance(view, (HostedSplit, NativeView))
        )
        left += tuple(key for key in lists if key not in left)
        default_list = ("devices",) if "devices" in lists else lists[:1]
        right = tuple(panel.key for panel in self._right_entries())
        if self._stack_workspace == self.workspace:
            if left == self._left.keys and right == self._right.keys:
                return
            raw_left, raw_right = self._left.to_json(), self._right.to_json()
        else:
            self._opening_side = "left"
            stacks = load_settings("app").get(_STACKS_KEY)
            saved = (
                cast(dict[str, Any], stacks).get(self.workspace)
                if isinstance(stacks, dict)
                else None
            )
            saved = cast(dict[str, Any], saved) if isinstance(saved, dict) else {}
            raw_left, raw_right = saved.get("left", {}), saved.get("right", {})
            selected = saved.get("list")
            self._list_id = selected if isinstance(selected, str) else ""
        right_default = (
            ("operations",)
            if self.workspace != "planning" and "operations" in right
            else right[:1]
        )
        self._left = PanelStack.from_json(
            raw_left,
            left,
            default_list,
            collapsed=not self._legacy_expanded,
        )
        # Older layouts could leave just a summary card in the list column.
        if len(self._left.panels) == 1 and self._left.panels[0] not in lists and lists:
            self._left.panels = default_list
        self._right = PanelStack.from_json(
            raw_right,
            right,
            right_default,
            collapsed=not self.inspector.docked,
        )
        self._stack_workspace = self.workspace
        # A fresh workspace has no previous list to return to on a phone.
        if raw_left:
            self._sync_list()

    def _sync_list(self) -> None:
        """Keep the editor's List button on an unfolded tree, even when collapsed."""
        choices = [
            key
            for key in self._left.panels
            if isinstance(self._views[key], (HostedSplit, NativeView))
            and (len(self._left.panels) == 1 or key not in self._left.folded)
        ]
        if self._list_id not in choices:
            self._list_id = choices[0] if choices else ""
        if (
            not self.view
            or self.view not in self._views
            or isinstance(self._views[self.view], (HostedSplit, NativeView))
        ):
            self.view = self._list_id

    def _save_columns(self) -> None:
        self._stack_resizing = False
        data = load_settings("app")
        raw = data.get(_STACKS_KEY)
        saved = cast(dict[str, Any], raw) if isinstance(raw, dict) else {}
        saved[self.workspace] = {
            "list": self._list_id,
            "left": self._left.to_json(),
            "right": self._right.to_json(),
        }
        data[_STACKS_KEY] = saved
        save_settings("app", data)

    def _stack_resized(self) -> None:
        self._stack_resizing = True

    def _column_budget_width(self) -> float:
        # A resize can briefly leave both columns mounted while an edit blurs.
        # Fit them with the wide budget until the queued collapse runs.
        return 1400.0 if self._both_columns_need_budget() else self._viewport_width

    def _fit_columns(self, gutter: float) -> budget.Columns:
        return budget.columns(
            self._column_budget_width(),
            (self._resized_width or self.list_width) if self._left.open_keys else 0,
            (self._resized_right or self.right_width) if self._right.open_keys else 0,
            "left",
            splitter=gutter,
            left_rail=self._left_rail_width(),
        )

    def _show_rail_labels(self) -> bool:
        return (
            self._viewport_width >= 1400
            if self._rail_labels is None
            else self._rail_labels
        )

    def _left_rail_width(self) -> float:
        return budget.LEFT_RAIL_LABELS if self._show_rail_labels() else budget.LEFT_RAIL

    def _toggle_rail_labels(self) -> None:
        self._set_rail_labels(not self._show_rail_labels())

    def _set_rail_labels(self, show: bool) -> None:
        self._rail_labels = show
        _save("shell_rail_labels", show)

    def _both_columns_need_budget(self) -> bool:
        return (
            1000 <= self._viewport_width < 1400
            and bool(self._left.open_keys)
            and bool(self._right.open_keys)
        )

    def _fit_stack_budget(self, opened: Side, *, hint: bool) -> bool:
        if not self._both_columns_need_budget():
            return False
        closed: Side = "right" if opened == "left" else "left"
        self._stack(closed).set_collapsed(True, automatic=True)
        if hint and not self._budget_hint_seen:
            self._budget_hint_seen = True
            self._budget_hint = (
                (closed, imgui.get_time() + 6) if imgui.get_current_context() else None
            )
            _save(_BUDGET_HINT_KEY, True)
        return True

    def _stack(self, side: Side) -> PanelStack:
        return self._left if side == "left" else self._right

    def _stack_changed(self, side: Side, *, closed: bool = False) -> None:
        self._sync_list()
        other: Side = "right" if side == "left" else "left"
        if (
            closed
            and 1000 <= self._viewport_width < 1400
            and self._stack(other).auto_collapsed
        ):
            self._stack(other).set_collapsed(False)
            side = other
        self._opening_side = side
        self._fit_stack_budget(side, hint=True)
        self._save_columns()

    def _toggle_column(self, side: Side) -> None:
        self._request_navigation(lambda: self._toggle_column_now(side))

    def _toggle_column_now(self, side: Side) -> None:
        stack = self._stack(side)
        was_open = bool(stack.open_keys)
        stack.toggle()
        self._stack_changed(side, closed=was_open)

    def _pick_column(self, side: Side, key: str, pick: Pick) -> None:
        double = side == "left" and pick == "click" and self._double_sidebar_click(key)
        self._request_navigation(lambda: self._pick_column_now(side, key, pick, double))

    def _pick_column_now(self, side: Side, key: str, pick: Pick, double: bool) -> None:
        stack = self._stack(side)
        was_open = bool(stack.open_keys)
        if pick == "alongside":
            stack.toggle_extra(key)
        elif side == "left" and (
            not isinstance(self._views[key], (HostedSplit, NativeView))
            or not self._host.project_open()
        ):
            self._open_now(key, pin=double)
            return
        elif pick == "only" or double:
            stack.show(key)
        else:
            stack.click(key)
        if side == "left" and key in stack.open_keys and pick != "alongside":
            self.view = self._list_id = key
        self._stack_changed(side, closed=was_open and not stack.open_keys)

    def _edit_stack_panel(self, side: Side, key: str, *, remove: bool) -> None:
        def edit() -> None:
            stack = self._stack(side)
            if remove:
                stack.remove(key)
            else:
                stack.fold(key)
            if side == "left":
                self._sync_list()
            self._save_columns()

        self._request_navigation(edit)

    def address_list_button(self) -> None:
        """Offer the address tree beside the device's Group Objects table."""
        if self.transient_list:
            if self.list_open and self._list_id == GROUP_ADDRESSES:
                return
        elif not self._focus_visible() and (
            GROUP_ADDRESSES in self._left.open_keys
            and (
                len(self._left.panels) == 1 or GROUP_ADDRESSES not in self._left.folded
            )
        ):
            return
        if not self.transient_list and any(
            group.strip.active == _TREE_PREFIX + GROUP_ADDRESSES
            for group in self.groups.leaves()
        ):
            return
        if imgui.button(S.SHELL_SHOW_ADDRESSES, imgui.ImVec2(0, touch_height(0))):
            self._set_focus_mode(False)
            self.open(GROUP_ADDRESSES)

    def group_address_tree(self, location: TreeLocation) -> TreeRows:
        """The live rows for one of the two native Group Addresses trees."""
        view = self.views().get(GROUP_ADDRESSES)
        if not isinstance(view, NativeView) or view.ga_trees is None:
            raise ValueError("the native Group Addresses trees are unavailable")
        return view.ga_trees[location]()

    def set_group_address_tree_expansion(
        self, location: TreeLocation, action: ExpansionAction, range_id: int | None
    ) -> int | None:
        """Apply a tree disclosure or menu action, waiting for an active edit if needed."""
        self._sync_project()
        rows = self.group_address_tree(location)

        def branch(ident: int) -> Row:
            row = rows.by_key.get(("garange", ident))
            if row is None:
                raise ValueError(f"no group range with id {ident}")
            if not row.children:
                raise ValueError(f"group range {ident} has no children")
            return row

        if range_id is None and action in ("expand", "collapse"):
            raise ValueError("expand and collapse require group_range_id")
        if range_id is not None and action in ("expand_all", "collapse_all"):
            raise ValueError("omit group_range_id for expand_all and collapse_all")
        if range_id is not None:
            branch(range_id)

        def change() -> None:
            self.group_address_tree(location)
            if range_id is None:
                rows.set_expansion("all" if action == "expand_all" else "collapsed")
            else:
                rows.set_branch_expanded(branch(range_id), action == "expand")

        if self._navigation_waiting():
            return self._queue_navigation(change)
        change()
        return None

    def state(self) -> dict[str, Any]:
        """What the shell shows: the workspace, its columns and the open tabs."""
        self._sync_project()
        self._refresh_views()
        groups = self._sidebar_groups()
        self._save_groups()
        inspector_pages = self._inspector_pages()
        running, failed = self._host.operations_status()
        left_keys = (
            self._left.open_keys
            if self.form in (None, "wide") and not self._focus_visible()
            else ()
        )
        return {
            "workspace": self.workspace,
            "workspaces": [
                {"id": w.id, "label": w.label()} for w in workspaces.WORKSPACES
            ],
            "views": [
                {
                    "id": item.id,
                    "label": item.label,
                    "group": group.label,
                    **self._view_details(self._views[item.id]),
                }
                for group in groups
                for item in group.items
            ],
            "sidebar_expanded": self.expanded,
            "rail_labels": self._show_rail_labels(),
            "list_width": self.list_width,
            "right_width": self.right_width,
            "left_stack": self._left.to_json(),
            "left_summaries": {
                key: self._view_summary(key) or S.shell_view_description(key)
                for key in left_keys
                if not isinstance(self._views[key], (HostedSplit, NativeView))
                and (len(left_keys) == 1 or key not in self._left.folded)
            },
            "right_stack": self._right.to_json(),
            "right_panels": [
                {"id": panel.key, "label": panel.label()}
                for panel in self._right_entries()
            ],
            "focus_mode": self.focus_mode,
            "operations_sheet": self.operations_sheet,
            "current_view": self._marked_view(groups),
            "tabs": [
                {"key": t.key, "title": t.title, "pinned": t.pinned}
                for t in self.tabs.tabs
            ],
            "active_tab": self.tabs.active,
            "navigation_pending": bool(self._navigation),
            "navigation_results": [
                result.copy() for result in self._navigation_results
            ],
            "groups": self.groups.to_json()
            | {"hosted_panels": self._hosted_panel_state()},
            "can_go_back": self._can_go("back"),
            "can_go_forward": self._can_go("forward"),
            "form": self.form or "wide",
            "operations": {"running": running, "failed": failed},
            "inspector": {
                "visible": self._inspector_visible(),
                "page": self._active_inspector_page(inspector_pages),
                "pages": inspector_pages,
                "width": self.right_width
                if self.form in (None, "wide")
                else self.inspector.width,
            },
        }

    def _hosted_panel(self, group: Group) -> PanelDefinition | None:
        key = group.strip.active
        if key is None:
            return None
        name, _ = tab_target(key)
        return self._panels.get(name) if name is not None else None

    def _live_hosted_panels(self) -> dict[str, int]:
        groups = (
            self.groups.recent_groups()
            if self.form in (None, "wide")
            else [self.groups.group(self.groups.active)]
        )
        live: dict[str, int] = {}
        for group in groups:
            if (panel := self._hosted_panel(group)) is not None:
                live.setdefault(panel.singleton or panel.name, group.id)
        return live

    def _hosted_panel_state(self) -> dict[str, dict[str, str | bool]]:
        live = self._live_hosted_panels()
        return {
            str(group.id): {
                "panel": panel.name,
                "live": live.get(panel.singleton or panel.name) == group.id,
            }
            for group in self.groups.leaves()
            if (panel := self._hosted_panel(group)) is not None
        }

    def _inspector_pages(self) -> tuple[str, ...]:
        key = self.tabs.active
        panel, binding = (
            tab_target(key)
            if key and not key.startswith(_TREE_PREFIX)
            else (None, None)
        )
        if self._host.project_service.loading:
            return ()
        selection = binding or self._host.selection()
        if selection is None or not self._host.selection_exists(*selection):
            return ()
        if panel is None and binding is not None and binding[0] in GROUP_ADDRESS_KINDS:
            return (GROUP_ADDRESS_KINDS[binding[0]],)
        candidates = (
            ("device", "manufacturer", "comment")
            if selection[0] == "device"
            else ("device", "comment")
        )
        return tuple(
            name for name in candidates if name != panel and name in self._panels
        )

    def _active_inspector_page(self, pages: tuple[str, ...]) -> str | None:
        if self._inspector_page in pages:
            return self._inspector_page
        return pages[0] if pages else None

    def _inspector_visible(self) -> bool:
        if self.form in (None, "wide"):
            return (
                not self.focus_mode
                and self._host.project_open()
                and "inspector" in self._right.open_keys
                and (
                    len(self._right.panels) == 1
                    or "inspector" not in self._right.folded
                )
            )
        return (
            self._host.project_open()
            and self.inspector.visible(self.form or "wide")
            and (self.form != "narrow" or self.stacked or self._current_list() is None)
        )

    def set_inspector(
        self, *, visible: bool | None = None, page: str | None = None
    ) -> None:
        """Show or hide the inspector and select one of the active object's pages."""
        self._sync_project()
        self._refresh_views()
        if page is not None and page not in self._inspector_pages():
            raise ValueError(f"no inspector page {page!r} for the current tab")
        if visible is not None or page is not None:
            self._request_navigation(lambda: self._set_inspector(visible, page))

    def _set_inspector(self, visible: bool | None, page: str | None) -> None:
        if page is not None:
            if page not in self._inspector_pages():
                raise ValueError(f"no inspector page {page!r} for the current tab")
            if page != self._inspector_page:
                self._inspector_page = page
                self._save_inspector()
        if visible is not None:
            if self.form in (None, "wide"):
                was_open = bool(self._right.open_keys)
                if visible:
                    if "inspector" not in self._right.open_keys:
                        self._right.toggle_extra("inspector")
                    self._right.folded.discard("inspector")
                else:
                    self._right.remove("inspector")
                self._stack_changed(
                    "right", closed=was_open and not self._right.open_keys
                )
                return
            if visible and self.form == "narrow":
                self.stacked = True
            self.inspector.show(self.form or "wide", visible)

    def _restore_inspector(self) -> None:
        all_settings = load_settings("app").get("shell_inspectors")
        raw = (
            cast(dict[str, Any], all_settings).get(self.workspace)
            if isinstance(all_settings, dict)
            else None
        )
        prefs = cast(dict[str, Any], raw) if isinstance(raw, dict) else {}
        self.inspector.restore(
            docked=prefs.get("docked") is not False, sheet=prefs.get("sheet") is True
        )
        page = prefs.get("page")
        self._inspector_page = page if isinstance(page, str) else None

    def _save_inspector(self) -> None:
        data = load_settings("app")
        raw = data.get("shell_inspectors")
        prefs = cast(dict[str, Any], raw) if isinstance(raw, dict) else {}
        prefs[self.workspace] = {
            "docked": self.inspector.docked,
            "sheet": self.inspector.sheet,
            "page": self._inspector_page,
        }
        data["shell_inspectors"] = prefs
        save_settings("app", data)

    def _marked_view(self, groups: list[SidebarGroup]) -> str:
        if self.tabs.active != panel_key("monitor"):
            return self.view
        for group in groups:
            for item in group.items:
                if item.id == "group_monitor":
                    return self._host.monitor_destination or ""
                if item.id == "monitor":
                    return "monitor"
        return ""

    def _view_details(self, view: View) -> dict[str, str | None]:
        if isinstance(view, (MenuView, DirectView)):
            reason = (
                self._host.shell_menu_disabled_reason(view.id)
                if isinstance(view, MenuView)
                else None
            )
            return {"kind": "action", "disabled_reason": reason}
        if isinstance(view, NativeView):
            return {"kind": "native"}
        if isinstance(view, HostedSplit):
            return {"kind": "split", "editor_panel": self._editor_panel(view)}
        return {"kind": "panel"}

    def _current_list(self) -> ListView | None:
        view = self._views.get(self._list_id)
        return view if isinstance(view, (HostedSplit, NativeView)) else None

    def _editor_panel(self, view: HostedSplit) -> str:
        if (
            self.workspace == "commissioning"
            and view.id == "devices"
            and "device" in self._panels
        ):
            return "device"
        return view.editor_panel

    # --- changing it ------------------------------------------------------------------

    def set_workspace(self, workspace_id: str) -> None:
        self._sync_project()
        self._refresh_views()
        found = workspaces.find(workspace_id)
        if found is None:
            raise ValueError(f"no workspace {workspace_id!r}")
        self._request_navigation(lambda: self._switch_workspace(found.id))

    def _switch_workspace(self, workspace_id: str) -> None:
        if workspace_id == self.workspace:
            return
        if self._stack_resizing:
            self._save_columns()
        self._save_groups()
        self.workspace = workspace_id
        self._restore_inspector()
        _save("shell_workspace", workspace_id)
        self.nav_open = self.list_open = self.stacked = False
        self._nav_close_at = None
        self.view = ""
        self._restore_columns()
        active = self.tabs.active
        if active is not None:
            self._mark_view(active)
        self._remember_location()

    def set_expanded(self, expanded: bool) -> None:
        self.set_layout(left_collapsed=not expanded)

    def set_list_width(self, width: float) -> None:
        self._resized_width = None
        self.list_width = self._clamp_width(width)
        _save("shell_list_width", self.list_width)

    @staticmethod
    def _clamp_width(width: float) -> float:
        return clamp_width(width, budget.LEFT_MIN, budget.LEFT_MAX)

    def set_right_width(self, width: float) -> None:
        self._resized_right = None
        self.right_width = clamp_width(width, budget.RIGHT_MIN, budget.RIGHT_MAX)
        _save("shell_right_width", self.right_width)

    def set_layout(
        self,
        *,
        left_panels: Sequence[str] | None = None,
        right_panels: Sequence[str] | None = None,
        left_collapsed: bool | None = None,
        right_collapsed: bool | None = None,
        list_width: float | None = None,
        right_width: float | None = None,
        focus_mode: bool | None = None,
        left_folded: Sequence[str] | None = None,
        right_folded: Sequence[str] | None = None,
        left_heights: dict[str, float] | None = None,
        right_heights: dict[str, float] | None = None,
        operations_sheet: bool | None = None,
        rail_labels: bool | None = None,
    ) -> None:
        """Update the current workspace's columns and the shell-wide width and focus controls."""
        self._sync_project()
        self._refresh_views()
        changes: tuple[
            tuple[
                Side,
                Sequence[str] | None,
                bool | None,
                Sequence[str] | None,
                dict[str, float] | None,
            ],
            ...,
        ] = (
            (
                "left",
                left_panels,
                left_collapsed,
                left_folded,
                left_heights,
            ),
            (
                "right",
                right_panels,
                right_collapsed,
                right_folded,
                right_heights,
            ),
        )

        def validate() -> None:
            for side, keys, _collapsed, folded, heights in changes:
                unknown = (
                    set(keys or ())
                    .union(folded or (), heights or {})
                    .difference(self._stack(side).keys)
                )
                if unknown:
                    raise ValueError(
                        f"unknown {side} panels: {', '.join(sorted(unknown))}"
                    )
                if heights is not None and any(
                    not isfinite(height) for height in heights.values()
                ):
                    raise ValueError("panel heights must be finite")

        validate()
        if any(
            value is not None and not isfinite(value)
            for value in (list_width, right_width)
        ):
            raise ValueError("column widths must be finite")

        def apply() -> None:
            validate()
            priority: Side = "left"
            closed_side: Side | None = None
            for side, keys, collapsed, folded, heights in changes:
                stack = self._stack(side)
                was_open = bool(stack.open_keys)
                if keys is not None:
                    if keys:
                        stack.panels = tuple(key for key in stack.keys if key in keys)
                    stack.set_collapsed(not keys)
                if collapsed is not None:
                    stack.set_collapsed(collapsed)
                if was_open and not stack.open_keys:
                    closed_side = side
                if folded is not None:
                    stack.folded = set(folded)
                if heights is not None:
                    stack.heights = {
                        key: max(stack.min_height, height)
                        for key, height in heights.items()
                    }
                if (keys is not None or collapsed is False) and stack.open_keys:
                    priority = side
            if any(value is not None for change in changes for value in change[1:]):
                self._stack_changed(
                    closed_side or priority, closed=closed_side is not None
                )
            if list_width is not None:
                self.set_list_width(list_width)
            if right_width is not None:
                self.set_right_width(right_width)
            if focus_mode is not None:
                self.focus_mode = focus_mode
            if rail_labels is not None:
                self._set_rail_labels(rail_labels)
            if operations_sheet is not None and self.form in ("medium", "narrow"):
                self._show_operations_sheet(operations_sheet)

        if any(value is not None for change in changes for value in change[1:]) or any(
            value is not None
            for value in (
                list_width,
                right_width,
                focus_mode,
                operations_sheet,
                rail_labels,
            )
        ):
            self._request_navigation(apply)

    def open(self, key: str, *, pin: bool = False) -> bool:
        """Open a view (its id, as the sidebars list it) or a tab (``panel:<name>``, or the key
        of an open tab). Return false when the destination needs an open project."""
        return self.request_open(key, pin=pin) is not False

    def request_open(self, key: str, *, pin: bool = False) -> bool | int:
        """Open the object now or return the ID of the queued request."""
        self._sync_project()
        if self._navigation_waiting():
            return self._queue_navigation(lambda: self._open_now(key, pin=pin))
        return self._open_now(key, pin=pin)

    def _open_now(self, key: str, *, pin: bool) -> bool:
        views = self.views()
        if key in views:
            return self._open_view(views[key], pin=pin)
        if key.startswith(_TREE_PREFIX):
            view = views.get(key.removeprefix(_TREE_PREFIX))
            if isinstance(view, (HostedSplit, NativeView)):
                return self._open_tree(view, pin=pin)
            raise ValueError(f"no tree {key!r}")
        panel, selection = tab_target(key)
        if panel is not None and selection is None and panel in views:
            if panel == "group_addresses" and isinstance(views[panel], HostedPanel):
                return self._open_view(views[panel], pin=pin)
            return self._focus_panel(panel, selection=None, pin=pin)
        if self.groups.owner(key) is not None:
            return self._open_existing(key, pin=pin)
        if (
            panel is not None
            and panel in self._panels
            and selection is not None
            and (panel == "device" or _PANEL_OBJECT_KINDS.get(panel) == selection[0])
            and (
                not self._host.project_open() or self._host.selection_exists(*selection)
            )
        ):
            return self._focus_panel(panel, selection=selection, pin=pin)
        native = views.get(GROUP_ADDRESSES)
        if (
            panel is None
            and isinstance(native, NativeView)
            and selection is not None
            and selection[0] in native.kinds
            and (
                not self._host.project_open()
                or (
                    not self._host.project_service.loading
                    and self._host.selection_exists(*selection)
                )
            )
        ):
            return self._open_view(native, selection=selection, pin=pin)
        raise ValueError(f"no view or tab {key!r}")

    def _open_existing(self, key: str, *, pin: bool) -> bool:
        if not self._tab_available(key):
            return self._show_welcome()
        owner = self.groups.owner(key)
        if owner is None:
            raise ValueError(f"no view or tab {key!r}")
        if pin:
            self.groups.group(owner).strip.pin(key)
        self._activated(key)
        if self.tabs.active != key:
            raise ValueError(f"no view or tab {key!r}")
        return True

    def open_panel(
        self, name: str, *, selection: Selection | None = None, pin: bool = False
    ) -> bool:
        """Open what shows the panel ``name``: its tab, or the native view that replaces it."""
        self._sync_project()
        self._refresh_views()
        return (
            self._request_navigation(
                lambda: self._focus_panel(name, selection=selection, pin=pin)
            )
            is not False
        )

    def _focus_request(self, request: FocusRequest) -> None:
        if request.panel == "operations":
            self.operation_added()
            return
        if request.selection is None or not self._host.project_open():
            self.open_panel(request.panel, selection=request.selection)
        else:
            self._queue_selection(
                _SelectionSwitch(self.tabs.active, request.panel, request.selection)
            )

    def _focus_panel(
        self, name: str, *, selection: Selection | None, pin: bool
    ) -> bool:
        if name == "operations" and name in self._panels:
            self._open_operations()
            return True
        if selection is not None and not self._host.project_open():
            return self._show_welcome()
        if selection is not None and (
            self._host.project_service.loading
            or (
                name in _PANEL_OBJECT_KINDS
                and _PANEL_OBJECT_KINDS[name] != selection[0]
            )
            or not self._host.selection_exists(*selection)
        ):
            return True
        view = self._current_list()
        if isinstance(view, HostedSplit) and name in (
            "editor",
            self._editor_panel(view),
        ):
            return self._show_panel(name, selection=selection, pin=pin)
        if (target := self._views.get(self._replacements.get(name, name))) is not None:
            return self._open_view(target, selection=selection, pin=pin)
        return True

    def _open_view(
        self, view: View, *, selection: Selection | None = None, pin: bool = False
    ) -> bool:
        self._nav_close_at = None
        if view.id == "operations":
            self._open_operations()
            return True
        if isinstance(view, MenuView):
            if reason := self._host.shell_menu_disabled_reason(view.id):
                raise ValueError(reason)
            self._pending_menu = view.id
            self.nav_open = False
            return True
        if isinstance(view, DirectView):
            self._host.run_shell_action(view.id)
            self.nav_open = False
            if view.id in ("group_monitor", "bus_monitor"):
                self.view = "monitor"
                return self._show_panel("monitor", pin=pin)
            return True
        self.nav_open = False
        if isinstance(view, HostedPanel):
            return self._show_panel(view.panel_name, selection=selection, pin=pin)
        if not self._host.project_open():
            return self._show_welcome()
        if view.id == GROUP_ADDRESSES and selection is not None:
            selection = (
                next(
                    (
                        key
                        for key, kind in GROUP_ADDRESS_KINDS.items()
                        if kind == selection[0]
                    ),
                    selection[0],
                ),
                selection[1],
            )
        if (
            isinstance(view, NativeView)
            and selection is not None
            and selection[0] in view.kinds
        ):
            self._open_object(
                *selection,
                self._host.selection_title(*selection) or view.label,
                pin=pin,
            )
            return True
        self.view = self._list_id = view.id
        self.stacked = False
        if not self.transient_list:
            self._left.show(view.id)
            self._stack_changed("left")
        else:
            self.list_open = self.form == "medium"
        return True

    def _show_panel(
        self, name: str, *, selection: Selection | None = None, pin: bool
    ) -> bool:
        self._sync_project()
        if name == "editor" and selection is None:
            selection = self._host.selection()
            if selection is None or selection[0] != "device":
                return self._open_view(self._views["devices"])
        if not self._open_panel_tab(self._panels[name], selection, pin=pin):
            return False
        if self.tabs.active is not None:
            self._mark_view(self.tabs.active)
        self.stacked = True
        self.list_open = False
        self._remember_location()
        return True

    def _bound_tab_in_another_group(self, selection: Selection) -> Tab | None:
        for group in self.groups.recent_groups():
            if group.id == self.groups.active:
                continue
            for tab in group.strip.tabs:
                name, bound = tab_target(tab.key)
                if name is not None and bound == selection:
                    return tab
        return None

    def _open_panel_tab(
        self, panel: PanelDefinition, selection: Selection | None, *, pin: bool
    ) -> bool:
        key = panel_key(panel.name, selection)
        if not self._tab_available(key):
            return self._show_welcome()
        if (
            selection is not None
            and self.groups.owner(key) is None
            and (alias := self._bound_tab_in_another_group(selection)) is not None
        ):
            if pin:
                owner = self.groups.owner(alias.key)
                assert owner is not None
                self.groups.group(owner).strip.pin(alias.key)
            self._activated(alias.key)
            return True
        self.groups.open(key, self._panel_title(panel, selection), pin=pin)
        if selection is not None:
            self._host.select(*selection)
        return True

    @property
    def transient_list(self) -> bool:
        return self.form in ("medium", "narrow")

    def open_object(
        self, kind: str, ref: str, title: str, *, pin: bool, keep_list: bool = False
    ) -> None:
        self._sync_project()
        self._request_navigation(
            lambda: self._open_object(kind, ref, title, pin=pin, keep_list=keep_list)
        )

    def _open_object(
        self, kind: str, ref: str, title: str, *, pin: bool, keep_list: bool = False
    ) -> None:
        key = object_key(kind, ref)
        if not self._tab_available(key):
            self._show_welcome()
            return
        self.groups.open(key, title, pin=pin)
        self._activated(key, keep_list=keep_list)

    def list_drop_applied(self) -> None:
        self._edited()

    def activate(self, key: str) -> None:
        self._sync_project()
        if self.groups.owner(key) is not None:
            self._request_navigation(lambda: self._activated(key))

    def close(self, key: str) -> None:
        self._sync_project()
        if self.groups.owner(key) is None:
            raise ValueError(f"no tab {key!r}")
        self._request_navigation(lambda: self._close_tab(key))

    def _close_tab(self, key: str) -> None:
        was_active = self.tabs.active == key
        self.groups.close_tab(key)
        if was_active:
            self._closed()
        self._save_groups()

    def move_tab(self, key: str, index: int, group: int | None = None) -> None:
        """Move the open tab to a zero-based position in its strip or another group."""
        self._sync_project()
        owner = self.groups.owner(key)
        if owner is None:
            raise ValueError(f"no tab {key!r}")
        destination = owner if group is None else group
        self.groups.group(destination)
        self._request_navigation(lambda: self._move_tab(key, index, destination))

    def _move_tab(self, key: str, index: int, destination: int) -> None:
        owner = self.groups.owner(key)
        self.groups.move_tab(key, destination, index)
        if destination != owner:
            self._group_activated()
        self._save_groups()

    def split_group(
        self,
        group: int,
        direction: SplitDirection,
        key: str | None = None,
        *,
        before: bool = False,
    ) -> int | None:
        """Split a group, returning the focus destination if applied immediately."""
        self._sync_project()
        if not self._host.project_open():
            raise ValueError("no project open")
        self.groups.validate_split(group, key)
        return self._request_navigation(
            lambda: self._split_group(group, direction, key, before)
        )

    def _split_group(
        self, group: int, direction: SplitDirection, key: str | None, before: bool
    ) -> int:
        destination = self.groups.split(group, direction, key, before=before)
        self._persist_groups = True
        self._group_activated()
        return destination

    def resize_group(self, split: int, ratio: float) -> None:
        self._sync_project()
        self.groups.resize(split, ratio)
        self._save_groups()

    def close_group(self, group: int) -> None:
        self._sync_project()
        self.groups.group(group)
        self._request_navigation(lambda: self._close_group(group))

    def _close_group(self, group: int) -> None:
        self.groups.close_group(group)
        self._group_activated()

    def activate_group(self, group: int) -> None:
        self._sync_project()
        self.groups.group(group)
        self._request_navigation(lambda: self._activate_group(group))

    def _activate_group(self, group: int) -> None:
        self.groups.activate(group)
        self._group_activated()

    def _group_activated(self) -> None:
        self._operation_selection = None
        self.stacked = True
        self.list_open = False
        if self.tabs.active is None:
            self._remember_location()
        else:
            self._activated(self.tabs.active, keep_list=True)
        self._save_groups()

    def _restore_groups(self) -> None:
        self.groups = GroupLayout()
        self._persist_groups = False
        if not self._host.project_open():
            return
        layouts = load_settings("app").get(_GROUPS_KEY)
        if not isinstance(layouts, dict):
            return
        project = cast(dict[str, Any], layouts).get(
            str(self._host.project_service.path)
        )
        if not isinstance(project, dict):
            return
        saved = cast(dict[str, Any], project)
        # Older versions stored a separate split layout under each workspace id.
        raw = (
            saved.get("shared")
            or saved.get(self.workspace)
            or next(iter(saved.values()), None)
        )
        if isinstance(raw, dict):
            self._refresh_views()
            self.groups = GroupLayout.from_json(
                cast(dict[str, Any], raw), self._restore_tab_title
            )
            self._persist_groups = True

    def _restore_tab_title(self, key: str, saved: str) -> str | None:
        if key == panel_key("editor"):
            return None
        if key.startswith(_TREE_PREFIX):
            return self._tab_title(key, saved)
        _, binding = tab_target(key)
        if binding is not None:
            if not binding[1].isdecimal():
                return None
            if (
                not self._host.project_service.loading
                and not self._host.selection_exists(*binding)
            ):
                return None
        return self._tab_title(key, saved)

    def _tab_title(self, key: str, saved: str) -> str | None:
        if key.startswith(_TREE_PREFIX):
            tree = self._views.get(key.removeprefix(_TREE_PREFIX))
            return tree.label if isinstance(tree, (HostedSplit, NativeView)) else None
        name, binding = tab_target(key)
        if name is not None:
            panel = self._panels.get(name)
            return self._panel_title(panel, binding) if panel is not None else None
        if binding is not None and any(
            binding[0] in view.kinds for view in self._natives
        ):
            return self._host.selection_title(*binding) or saved
        return None

    def _save_groups(self) -> None:
        if (
            not self._persist_groups
            or not self.groups.dirty
            or not self._host.project_open()
        ):
            return
        current = self.groups.to_json()
        data = load_settings("app")
        layouts = data.get(_GROUPS_KEY)
        layouts = cast(dict[str, Any], layouts) if isinstance(layouts, dict) else {}
        path = str(self._host.project_service.path)
        project = layouts.get(path)
        project = cast(dict[str, Any], project) if isinstance(project, dict) else {}
        project["shared"] = current
        layouts[path] = project
        data[_GROUPS_KEY] = layouts
        save_settings("app", data)
        self.groups.mark_saved()

    def _closed(self, *, remember: bool = True) -> None:
        if self.tabs.active is None:
            self.stacked = False
            if remember:
                self._remember_location()
        else:
            self._activated(self.tabs.active, remember=remember)

    def _activated(
        self, key: str, *, remember: bool = True, keep_list: bool = False
    ) -> None:
        """A tab became the active one: its object becomes the selection, its view the one
        marked in the sidebar."""
        self._operation_selection = None
        if not self._tab_available(key):
            self._show_welcome()
            return
        owner = self.groups.owner(key)
        if owner is None:
            return
        if owner != self.groups.active:
            self.groups.activate(owner)
            self.tabs.flash(key)
        _, selection = (None, None) if key.startswith(_TREE_PREFIX) else tab_target(key)
        if selection is not None:
            if (
                not self._host.project_service.loading
                and not self._host.selection_exists(*selection)
            ):
                was_active = self.tabs.active == key
                self.groups.close_tab(key)
                if was_active:
                    self._closed(remember=remember)
                return
            self._host.select(*selection)
        self.tabs.activate(key)
        if not keep_list:
            self.stacked = True
            self.list_open = False
        self._mark_view(key)
        if remember:
            self._remember_location()

    def _mark_view(self, key: str) -> None:
        panel, selection = tab_target(key)
        if selection is not None or key.startswith(_TREE_PREFIX):
            self.view = self._list_id
        elif panel is not None:
            self.view = panel

    def _location(self) -> Location:
        active = next(
            (tab for tab in self.tabs.tabs if tab.key == self.tabs.active), None
        )
        _, binding = (
            tab_target(active.key)
            if active is not None and not active.key.startswith(_TREE_PREFIX)
            else (None, None)
        )
        return Location(
            self.workspace,
            self.tabs.active,
            binding or self._host.selection(),
            active.title if active is not None else "",
            active.pinned if active is not None else False,
            self._host.monitor_destination
            if self.tabs.active == panel_key("monitor")
            else None,
            self.groups.active,
        )

    def _tab_available(self, key: str) -> bool:
        if self._host.project_open():
            return True
        name, selection = tab_target(key)
        panel = self._panels.get(name) if name is not None else None
        return selection is None and panel is not None and panel.projectless

    def _show_welcome(self) -> bool:
        """Decline an unavailable tab and show Welcome with the existing tabs still open."""
        self.tabs.clear_active()
        self._nav_close_at = None
        self.nav_open = self.list_open = self.stacked = False
        return False

    def _editor_available(self) -> bool:
        active = self.tabs.active
        return self._host.project_open() or (
            active is not None and self._tab_available(active)
        )

    def _remember_location(self) -> None:
        if self._editor_available():
            self._history.record(self._location())
        self._save_groups()

    def navigate(self, direction: Direction) -> None:
        """Return to a visited location in the current project."""
        self._sync_project()
        self._refresh_views()
        self._request_navigation(lambda: self._navigate(direction))

    def _navigate(self, direction: Direction) -> None:
        if (
            location := self._history.navigate(direction, self._location_valid)
        ) is not None:
            self._restore_location(location)

    def _can_go(self, direction: Direction) -> bool:
        return self._history.can_go(direction, self._location_valid)

    def _location_valid(self, location: Location) -> bool:
        if not any(group.id == location.group for group in self.groups.leaves()):
            return False
        if location.tab is not None:
            if location.tab.startswith(_TREE_PREFIX):
                return self._restore_tab_title(location.tab, "") is not None
            if not self._tab_available(location.tab):
                return False
            panel, _ = tab_target(location.tab)
            if panel is not None and panel not in self._panels:
                return False
        return location.selection is None or self._host.selection_exists(
            *location.selection
        )

    def _restore_location(self, location: Location) -> None:
        key = location.tab
        if self.workspace != location.workspace:
            if self._stack_resizing:
                self._save_columns()
            self._save_groups()
            self.workspace = location.workspace
            self._restore_inspector()
            self.view = ""
            self._restore_columns()
            _save("shell_workspace", location.workspace)
        self.nav_open = self.list_open = False
        self._nav_close_at = None
        owner = self.groups.owner(key) if key is not None else None
        target = owner if owner is not None else location.group
        if any(group.id == target for group in self.groups.leaves()):
            self.groups.activate(target)
        selection = location.selection
        if key is None:
            if self.tabs.active is None and self.tabs.tabs:
                self.tabs.activate(self.tabs.tabs[0].key)
            if self.tabs.active is not None:
                key = self.tabs.active
                _, binding = tab_target(key)
                selection = (
                    self._host.selection()
                    if key.startswith(_TREE_PREFIX)
                    else binding or self._host.selection()
                )
        elif owner is not None:
            self.tabs.activate(key)
        else:
            panel, binding = tab_target(key)
            if panel is not None:
                if (
                    binding is not None
                    and (alias := self._bound_tab_in_another_group(binding)) is not None
                ):
                    key, title = alias.key, alias.title
                else:
                    title = self._panel_title(self._panels[panel], binding)
                self.groups.open(key, title, pin=location.pinned)
            elif isinstance(
                view := self._views.get(key.removeprefix(_TREE_PREFIX)),
                (HostedSplit, NativeView),
            ):
                self.groups.open(key, view.label, pin=location.pinned)
            else:
                self.groups.open(key, location.title, pin=False)
        self.stacked = key is not None
        if key is not None:
            self._mark_view(key)
        self._host.select(*(selection or ("", "")))
        self._save_groups()
        if (
            location.monitor is not None
            and self._host.monitor_destination != location.monitor
        ):
            self._host.run_shell_action(location.monitor)

    # --- drawing ----------------------------------------------------------------------

    def render(self) -> None:
        """The shell's window content."""
        # New uses Ctrl+Tab for the editor strip instead of ImGui's window switcher.
        context = imgui.get_current_context()
        context.config_nav_windowing_key_next = 0
        context.config_nav_windowing_key_prev = 0
        window_pos = imgui.get_window_pos()
        window_size = imgui.get_window_size()
        self._viewport_width = window_size.x / px(1.0)
        previous = self.form
        self.form = layout.form(self._viewport_width)
        if previous in ("medium", "narrow") and self.form == "wide":
            self._sync_list()
        operations = self._host.operations_status()
        self._sync_project()
        self._refresh_views()
        requests = self._host.take_focus_requests()
        if not requests and self._host.project_open():
            self._history.refresh(self._location())
        for req in requests:
            self._router.route(req)
        # The app collects focus requests after rendering the previous frame.
        if not self._host.project_transition_pending:
            self._apply_navigation()
        self._drawing = True
        try:
            self._draw_shell(window_pos, window_size, operations)
        finally:
            self._drawing = False
        self._sync_project()
        self._follow_hosted_selection()
        if self._resized_width is not None and not imgui.is_mouse_down(
            imgui.MouseButton_.left
        ):
            self.set_list_width(self._resized_width)
        if self._resized_right is not None and not imgui.is_mouse_down(
            imgui.MouseButton_.left
        ):
            self.set_right_width(self._resized_right)
        if self._stack_resizing and not imgui.is_mouse_down(imgui.MouseButton_.left):
            self._save_columns()
        if not imgui.is_mouse_down(imgui.MouseButton_.left):
            self._save_groups()

    def _draw_shell(
        self,
        window_pos: imgui.ImVec2,
        window_size: imgui.ImVec2,
        operations: tuple[int, int],
    ) -> None:
        # The viewport may have crossed 1400 px since the last frame.
        if (
            not self._focus_visible()
            and self._both_columns_need_budget()
            and not self._navigation
            and not self._host.project_transition_pending
        ):
            self._request_navigation(self._fit_viewport_budget)
        if self.form == "wide":
            self.operations_sheet = False
        if self._badge_pending:
            self._badge_until = imgui.get_time() + 0.15
            self._badge_pending = False
        self.rects = {}
        self.inspector.docked_content = None
        # Across the whole window, its padding included.
        imgui.push_clip_rect(window_pos, window_pos + window_size, False)
        imgui.set_cursor_screen_pos(window_pos)
        if _begin_flat_child("##shell_root", window_size, "bg.canvas"):
            self._layout_shortcuts()
            if self._focus_visible():
                if shell_topbar.focus_bar():
                    self._set_focus_mode(False)
            else:
                self._render_top_bar(operations)
            if not imgui.get_io().want_text_input:
                self._navigate_with_shortcuts()
                self._use_tab_shortcuts()
                if (
                    not self._focus_visible()
                    and self._host.project_open()
                    and not imgui.is_any_item_active()
                    and imgui.shortcut(imgui.Key.mod_ctrl | imgui.Key.i)
                ):
                    self.set_inspector(visible=not self._inspector_visible())
            origin = imgui.get_cursor_screen_pos()
            if self._focus_visible():
                self._main(None)
            else:
                self._render_body(operations)
            if self.operations_sheet and self.form != "wide":
                self._render_operations_sheet(window_pos, window_size)
            if (
                self._budget_hint is not None
                and self.form == "wide"
                and not self._focus_visible()
            ):
                side, until = self._budget_hint
                if imgui.get_time() < until:
                    shell_topbar.budget_hint(
                        S.SHELL_BUDGET_LEFT if side == "left" else S.SHELL_BUDGET_RIGHT,
                        origin,
                    )
                else:
                    self._budget_hint = None
            self._render_action_menu(origin.y)
            self._pin_with_enter()
        imgui.end_child()
        imgui.pop_clip_rect()

    def _fit_viewport_budget(self) -> None:
        if not self._focus_visible() and self._fit_stack_budget(
            self._opening_side, hint=False
        ):
            self._save_columns()

    def _edited(self) -> bool:
        """Only new history entries pin a preview. Undo and redo retain the same head."""
        project = self._host.project_service
        if project.revision == self._edit_revision or project.loading:
            return False
        baseline = self._edit_revision is None
        self._edit_revision = project.revision
        history = project.history()
        if not history:
            self._history_head = None
            return False
        head = history[0]
        token = (head.id, head.timestamp)
        changed = token != self._history_head
        self._history_head = token
        return not baseline and changed and not head.reverted and not head.download

    def _sync_project(self) -> None:
        project = self._host.project_service
        generation, revision = project.generation, project.revision
        previous_generation = self._generation
        switched = previous_generation != generation
        if switched:
            self._edit_revision = None
        edited = self._edited()
        active = self.tabs.active
        self._generation = generation
        if switched:
            while self._navigation:
                self._record_navigation(
                    self._navigation.popleft(), "cancelled", "project changed"
                )
            self._operation_selection = None
            self._operation_edit = None
            self._nav_close_at = None
            if previous_generation is not None:
                self.view = ""
                self.nav_open = self.list_open = self.stacked = False
                self._history = NavigationHistory()
            self._restore_groups()
            if self._persist_groups:
                self.stacked = True
            self._revision = None
        if revision != self._revision and not project.loading:
            first_revision = self._revision is None
            self._revision = revision
            self._close_missing_tabs()
            self.refresh_tab_titles()
            if first_revision and self._persist_groups and self.tabs.active is not None:
                self._activated(self.tabs.active, remember=False)
        if edited and active is not None and self.tabs.active == active:
            self.tabs.pin(active)
        if switched:
            self._remember_location()

    def _close_missing_tabs(self) -> None:
        """Drop all deleted objects before restoring the surviving active tab."""
        active = self.tabs.active
        for tab in self._all_tabs():
            if tab.key.startswith(_TREE_PREFIX):
                continue
            _, binding = tab_target(tab.key)
            if binding is not None and not self._host.selection_exists(*binding):
                self.groups.close_tab(tab.key)
        if self.tabs.active != active:
            # Undo and redo can close a tab without creating a navigation location.
            self._closed(remember=False)

    def _follow_hosted_selection(self) -> None:
        """Queue navigation from a hosted tab to the selection on the next idle frame."""
        key = self.tabs.active
        if (
            key is None
            or self._navigation
            or self._host.project_service.loading
            or imgui.is_mouse_down(0)
        ):
            return
        name, binding = tab_target(key)
        if name is None or binding is None or name not in self._panels:
            return
        selection = self._host.selection()
        if selection == self._operation_selection:
            return
        self._operation_selection = None
        if selection is not None and selection != binding:
            self._queue_selection(_SelectionSwitch(key))

    def _request_navigation[T](self, action: Callable[[], T]) -> T | None:
        """Apply idle requests immediately. Otherwise keep the outgoing editor mounted."""
        if self._navigation_waiting():
            self._queue_navigation(action)
            return None
        return action()

    def _navigation_waiting(self) -> bool:
        return (
            bool(self._navigation)
            or self._host.project_transition_pending
            or self._navigation_needs_blur()
        )

    def _queue_navigation(self, action: Callable[[], object] | _SelectionSwitch) -> int:
        self._navigation_serial += 1
        self._navigation.append(
            _QueuedNavigation(self._navigation_serial, action, EditBarrier())
        )
        return self._navigation_serial

    def _record_navigation(
        self,
        request: _QueuedNavigation,
        status: Literal["done", "failed", "cancelled"],
        reason: str | None = None,
    ) -> None:
        result: dict[str, int | str] = {
            "request_id": request.request_id,
            "status": status,
        }
        if reason is not None:
            result["reason"] = reason
        self._navigation_results.append(result)

    def _navigation_needs_blur(self) -> bool:
        if not self._drawing:
            return edit_blocks_transition()
        context = imgui.get_current_context()
        if not context:
            return False
        active = imgui.internal.get_active_id()
        # Selectables also mark themselves edited. A click on a shell control must not
        # cancel its own gesture, but an outgoing text field still needs its blur frame.
        if active and context.input_text_state.id_ == active:
            return True
        blurred = context.input_text_deactivated_state
        return (
            blurred.id_ != 0
            and blurred.elapse_frame >= imgui.get_frame_count()
            and edit_being_stored()
            and context.deactivated_item_data.id_ == blurred.id_
        )

    def _queue_selection(self, switch: _SelectionSwitch) -> None:
        # A second event from the same gesture updates that gesture's destination.
        if self._navigation:
            latest = self._navigation[-1]
            if (
                isinstance(latest.action, _SelectionSwitch)
                and latest.action.source == switch.source
            ):
                self._navigation[-1] = _QueuedNavigation(
                    latest.request_id, switch, latest.edit
                )
                return
        self._queue_navigation(switch)

    def _apply_navigation(self) -> None:
        while self._navigation:
            request = self._navigation[0]
            if isinstance(request.action, _SelectionSwitch):
                if request.action.source != self.tabs.active:
                    self._navigation.popleft()
                    self._record_navigation(
                        request, "failed", "selection source changed"
                    )
                    continue
                io = imgui.get_io()
                if (
                    any(io.mouse_down)
                    or any(io.mouse_released)
                    or imgui.internal.is_drag_drop_active()
                    or self._host.project_service.loading
                ):
                    explicit = next(
                        (
                            item
                            for item in self._navigation
                            if not isinstance(item.action, _SelectionSwitch)
                        ),
                        None,
                    )
                    if explicit is None:
                        return
                    request = explicit
            if not request.edit.ready():
                return
            self._navigation.remove(request)
            try:
                action = request.action
                result = (
                    self._apply_selection(action)
                    if isinstance(action, _SelectionSwitch)
                    else action()
                )
            except Exception as exc:
                self._record_navigation(
                    request, "failed", str(exc) or type(exc).__name__
                )
                _LOGGER.warning(
                    "Shell navigation failed: %s",
                    exc,
                    exc_info=not isinstance(exc, ValueError),
                )
            else:
                if result is False:
                    self._record_navigation(request, "failed", "no project open")
                else:
                    self._record_navigation(request, "done")

    def _apply_selection(self, switch: _SelectionSwitch) -> None:
        name, binding = tab_target(switch.source) if switch.source else (None, None)
        selection = switch.requested_selection or self._host.selection()
        target = switch.panel
        if (
            selection is None
            or (target is None and selection == binding)
            or not self._host.selection_exists(*selection)
        ):
            return
        kind, _ = selection
        if target is None or (
            switch.requested_selection is None
            and _PANEL_OBJECT_KINDS.get(target, kind) != kind
        ):
            if (
                name is not None
                and (panel := self._panels.get(name)) is not None
                and (name == "device" or _PANEL_OBJECT_KINDS.get(name) == kind)
            ):
                self._open_panel_tab(panel, selection, pin=False)
                self._remember_location()
                return
            target = next(
                (
                    panel
                    for panel, object_kind in _PANEL_OBJECT_KINDS.items()
                    if object_kind == kind
                ),
                "device",
            )
        if target in self._panels:
            self._focus_panel(target, selection=selection, pin=False)

    def _navigate_with_shortcuts(self) -> None:
        bindings: tuple[tuple[Direction, imgui.Key, imgui.Key], ...] = (
            ("back", imgui.Key.left_arrow, imgui.Key.mouse_x1),
            ("forward", imgui.Key.right_arrow, imgui.Key.mouse_x2),
        )
        for direction, arrow, mouse in bindings:
            if self._can_go(direction) and (
                imgui.shortcut(imgui.Key.mod_alt | arrow) or imgui.shortcut(mouse)
            ):
                self.navigate(direction)
                break

    def _use_tab_shortcuts(self) -> None:
        if not self.tabs.tabs or not imgui.is_window_focused(
            imgui.FocusedFlags_.child_windows
        ):
            return
        ctrl = imgui.Key.mod_ctrl
        # ImGui reserves Tab for item navigation even with its window switcher disabled.
        if imgui.is_key_chord_pressed(ctrl | imgui.Key.tab) or imgui.shortcut(
            ctrl | imgui.Key.page_down
        ):
            step = 1
        elif imgui.is_key_chord_pressed(
            ctrl | imgui.Key.mod_shift | imgui.Key.tab
        ) or imgui.shortcut(ctrl | imgui.Key.page_up):
            step = -1
        else:
            if self.tabs.active is not None and imgui.shortcut(ctrl | imgui.Key.w):
                self.close(self.tabs.active)
            return
        key = self.tabs.cycle(step)
        if key is not None and key != self.tabs.active:
            self.activate(key)

    def _pin_with_enter(self) -> None:
        key = self.tabs.active
        if (
            key is not None
            and not self._navigation
            and any(tab.key == key and not tab.pinned for tab in self.tabs.tabs)
            and not imgui.get_io().want_text_input
            and (
                imgui.shortcut(imgui.Key.enter)
                or imgui.shortcut(imgui.Key.keypad_enter)
            )
        ):
            self.tabs.pin(key)

    def _title(self) -> str:
        path = self._host.project_service.path if self._host.project_open() else None
        return path.stem if path is not None else S.APP_TITLE

    def _focus_visible(self) -> bool:
        return self.focus_mode and self.form in (None, "wide")

    def _layout_shortcuts(self) -> None:
        io = imgui.get_io()
        if (
            self.form != "wide"
            or io.want_text_input
            or imgui.is_any_item_active()
            or imgui.is_popup_open(
                "", imgui.PopupFlags_.any_popup_id | imgui.PopupFlags_.any_popup_level
            )
        ):
            return
        if self.focus_mode and imgui.is_key_pressed(imgui.Key.escape, False):
            self._set_focus_mode(False)
        elif (
            io.key_ctrl and not io.key_alt and imgui.is_key_pressed(imgui.Key.b, False)
        ):
            if io.key_shift:
                self._set_focus_mode(not self.focus_mode)
            elif not self.focus_mode:
                self._toggle_column("left")

    def _set_focus_mode(self, enabled: bool) -> None:
        self._request_navigation(lambda: setattr(self, "focus_mode", enabled))

    def _open_operations(self) -> None:
        if self.form in (None, "wide"):
            if "operations" not in self._right.open_keys:
                self._right.toggle_extra("operations")
            self._right.folded.discard("operations")
            self._stack_changed("right")
        else:
            self._show_operations_sheet(True)

    def _show_operations_sheet(self, show: bool) -> None:
        self._operations_sheet_focus = show and not self.operations_sheet
        self.operations_sheet = show
        if show:
            self.nav_open = self.list_open = False
            self._nav_close_at = None

    def operation_added(self) -> None:
        """Pulse the Operations badge once on the next shell frame."""
        self._badge_pending = True

    def _pulse_badge(self) -> bool:
        return imgui.get_time() < self._badge_until

    def select_operation_device(self, node_id: int) -> None:
        """Select a device from Operations and keep the current editor tab active."""
        selection = ("device", str(node_id))
        if self._host.selection_exists(*selection):
            key = self.tabs.active
            if (
                self._operation_edit is None
                and key is not None
                and tab_target(key)[0] in _PANEL_OBJECT_KINDS
                and tab_target(key)[1] is None
                and imgui.get_current_context()
                and imgui.get_io().want_text_input
                and (active_item := imgui.internal.get_active_id())
                and (current := self._host.selection()) is not None
            ):
                self._operation_edit = (key, active_item, current)
            self._host.select(*selection)
            self._operation_selection = selection
            for request in tuple(self._navigation):
                if isinstance(request.action, _SelectionSwitch):
                    self._navigation.remove(request)
                    self._record_navigation(
                        request, "failed", "selection replaced by Operations"
                    )

    def render_sidebar_operations(self) -> None:
        """Draw the shared live queue in the right column or sheet."""
        if (panel := self._panels.get("operations")) is None:
            return
        self._panel_content(panel)

    def _render_operations_sheet(
        self, origin: imgui.ImVec2, avail: imgui.ImVec2
    ) -> None:
        if self.form == "medium" and self._scrim(
            origin.x,
            origin,
            imgui.ImVec2(max(avail.x - px(right_sidebar.SHEET_WIDTH), 1.0), avail.y),
        ):
            self._show_operations_sheet(False)
            return
        self.operations_sheet = right_sidebar.operations_sheet(
            narrow=self.form == "narrow",
            focus=self._operations_sheet_focus,
            render=self.render_sidebar_operations,
        )
        self._operations_sheet_focus = False

    def _render_top_bar(self, status: tuple[int, int]) -> None:
        word, role = self._host.connection_status()
        running, failed = status
        operations: list[tuple[str, str]] = []
        if self.form != "wide" and "operations" in self._panels:
            chip = S.SHELL_OPERATIONS_COUNT.format(count=running + failed)
            operations.append(
                (
                    f"{ICON_ERROR} {chip}" if failed else chip,
                    "status.error.text" if failed else "text.primary",
                )
            )
        labels = {w.label(): w.id for w in workspaces.WORKSPACES}
        events = topbar(
            TopbarState(
                project=self._title(),
                workspaces=list(labels),
                workspace=workspaces.workspace(self.workspace).label(),
                status_word=word,
                status_role=role,
                writes_blocked=self._host.connection_service.block_bus_writes,
                operations=operations,
                operations_detail=right_sidebar.operation_summary(running, failed),
                operations_pulse=self._pulse_badge(),
                focus=self.form == "wide",
                narrow=self.form == "narrow",
                navigation=(
                    self._can_go("back"),
                    self._can_go("forward"),
                ),
            )
        )
        if events.workspace is not None and events.workspace in labels:
            self.set_workspace(labels[events.workspace])
        if events.navigate is not None:
            self.navigate(events.navigate)
        if events.palette:
            self._host.open_palette()
        if events.settings:
            self._host.open_settings()
        if events.connection:
            self.open("connection")
        if events.operations:
            if self.operations_sheet:
                self._request_navigation(lambda: self._show_operations_sheet(False))
            else:
                self._request_navigation(self._open_operations)
        if events.focus:
            self._set_focus_mode(True)
        if events.nav_toggle:
            self._request_navigation(self._toggle_navigation_drawer)
        if events.menu:
            menu = shell_topbar.rects().get("menu")
            self._menu_at = imgui.ImVec2(menu[0], menu[3]) if menu else None
            imgui.open_popup(_MENU_POPUP)
        if self._menu_at is not None:
            imgui.set_next_window_pos(self._menu_at, imgui.Cond_.appearing)
        if imgui.begin_popup(_MENU_POPUP):
            self._host.render_app_menu()
            imgui.end_popup()

    def _render_empty_state(self) -> None:
        avail = imgui.get_content_region_avail()
        with push_type(TypeStyle.body):
            inset = space(3)
            gap = space(2)
            room = avail.x - 2 * inset
            hint = S.WELCOME_HINT
            actions = (
                ("open", S.SHELL_OPEN_PROJECT, self._host.open_project_dialog),
                ("new", S.SHELL_NEW_PROJECT, self._host.new_project),
                ("recover", S.WELCOME_RECOVER, self._host.recover_project),
            )
            height = touch_height(28.0)
            widths = [min(button_width(label), room) for _, label, _ in actions]
            row_width = sum(widths) + gap * (len(widths) - 1)
            stacked = row_width > room
            hint_size = imgui.calc_text_size(hint, wrap_width=room)
            actions_height = height * (len(actions) if stacked else 1)
            top = imgui.get_cursor_pos_y() + max(
                (avail.y - hint_size.y - actions_height) / 2 - gap, space(4)
            )
            imgui.set_cursor_pos(
                imgui.ImVec2(max((avail.x - hint_size.x) / 2, inset), top)
            )
            imgui.push_text_wrap_pos(avail.x - inset)
            imgui.text_colored(color("text.secondary"), hint)
            imgui.pop_text_wrap_pos()
            imgui.dummy(imgui.ImVec2(0, gap))
            for (name, label, call), width in zip(actions, widths, strict=True):
                if stacked:
                    imgui.set_cursor_pos_x((avail.x - width) / 2)
                elif name == "open":
                    imgui.set_cursor_pos_x((avail.x - row_width) / 2)
                else:
                    imgui.same_line(0, gap)
                if name == "open":
                    imgui.push_style_color(imgui.Col_.button, color("accent"))
                    imgui.push_style_color(
                        imgui.Col_.button_hovered, color("accent.hover")
                    )
                    imgui.push_style_color(
                        imgui.Col_.button_active, color("accent.hover")
                    )
                    imgui.push_style_color(imgui.Col_.text, color("accent.text"))
                text = fit_text(label, width - 2 * imgui.get_style().frame_padding.x)
                if imgui.button(f"{text}##shell_{name}", imgui.ImVec2(width, height)):
                    call()
                if name == "open":
                    imgui.pop_style_color(4)
                self.rects[name] = _rect()

    def _render_action_menu(self, topbar_bottom: float) -> None:
        if self._pending_menu is not None:
            self._action_menu, self._pending_menu = self._pending_menu, None
            imgui.open_popup(_ACTION_POPUP)
        if self._action_menu == "connection" and imgui.is_popup_open(_ACTION_POPUP):
            pos, size = imgui.get_window_pos(), imgui.get_window_size()
            inset = space(2)
            top = topbar_bottom + space(1)
            imgui.set_next_window_size_constraints(
                imgui.ImVec2(0, 0),
                imgui.ImVec2(size.x - 2 * inset, max(1, pos.y + size.y - top - inset)),
            )
            imgui.set_next_window_pos(
                imgui.ImVec2(pos.x + size.x - inset, top),
                pivot=imgui.ImVec2(1, 0),
            )
        if self._action_menu is not None and imgui.begin_popup(_ACTION_POPUP):
            self._host.render_shell_menu(self._action_menu)
            imgui.end_popup()

    def _render_body(self, status: tuple[int, int]) -> None:
        if self._drill_at is not None:
            if imgui.is_mouse_clicked(0) or imgui.is_mouse_clicked(1):
                self._drill_at = None
            elif imgui.get_time() >= self._drill_at:
                self.stacked = True
                self.list_open = False
                self._drill_at = None
        if (
            self._nav_close_at is not None
            and imgui.get_time() >= self._nav_close_at
            and not imgui.is_mouse_down(imgui.MouseButton_.left)
            and not imgui.is_mouse_released(imgui.MouseButton_.left)
        ):
            self.nav_open = False
            self._nav_close_at = None
        groups = self._sidebar_groups()
        origin = imgui.get_cursor_screen_pos()
        avail = imgui.get_content_region_avail()
        if self.form == "wide":
            self._render_wide(groups, origin, status)
        elif self.form == "medium":
            self._sidebar(groups, self._show_rail_labels(), drawer=False)
            imgui.same_line(0, 0)
            self._main("list" if self._current_list() is not None else None)
            if (
                self.list_open
                and not self.nav_open
                and (view := self._current_list()) is not None
            ):
                rail = sidebar_layout(
                    expanded=self._show_rail_labels(), drawer=False
                ).width
                left = imgui.ImVec2(origin.x + rail, origin.y)
                width = min(px(self.list_width), avail.x - rail - px(40.0))
                if self._scrim(left.x + width, origin, avail):
                    self._request_navigation(lambda: self._show_list_drawer(False))
                imgui.set_cursor_screen_pos(left)
                self._list(view, width, drawer=True)
        else:
            self._main("back" if self._current_list() is not None else None)
        if self.form != "wide" and self.nav_open:
            width = sidebar_layout(expanded=True, drawer=True).width
            if self._scrim(origin.x + width, origin, avail):
                self.nav_open = False
                self._nav_close_at = None
            imgui.set_cursor_screen_pos(origin)
            self._sidebar(groups, True, drawer=True)
        if (self.nav_open or self.list_open) and imgui.is_key_pressed(imgui.Key.escape):
            self._request_navigation(self._close_drawers)

    def _toggle_navigation_drawer(self) -> None:
        self.nav_open = not self.nav_open
        self._nav_close_at = None
        if self.form == "medium":
            self.list_open = False

    def _close_drawers(self) -> None:
        self.nav_open = self.list_open = False
        self._nav_close_at = None

    def _show_list_drawer(self, visible: bool) -> None:
        self.list_open = visible

    def _disabled_views(self, groups: list[SidebarGroup]) -> dict[str, str]:
        disabled: dict[str, str] = {}
        for group in groups:
            for item in group.items:
                view = self._views[item.id]
                if isinstance(view, MenuView) and (
                    reason := self._host.shell_menu_disabled_reason(view.id)
                ):
                    disabled[item.id] = reason
        return disabled

    def _sidebar(
        self, groups: list[SidebarGroup], expanded: bool, *, drawer: bool
    ) -> None:
        events = sidebar(
            groups,
            self._marked_view(groups),
            expanded,
            drawer=drawer,
            disabled=self._disabled_views(groups),
            drawer_toggle=self.form == "medium" and not drawer,
            toggle_labels=self._toggle_rail_labels if not drawer else None,
        )
        if events.selected is not None:
            view = self._views[events.selected]
            double = self._double_sidebar_click(view.id)
            io = imgui.get_io()
            close_at = io.mouse_clicked_time[0] + io.mouse_double_click_time

            def open_sidebar_view() -> None:
                if (
                    self._open_view(view, pin=double)
                    and drawer
                    and not double
                    and opens_tab(view)
                ):
                    # Keep the row reachable until a possible second click or tap.
                    self.nav_open = True
                    self._nav_close_at = close_at

            self._request_navigation(open_sidebar_view)
        if events.toggled:
            self._request_navigation(self._toggle_navigation_drawer)

    def _double_sidebar_click(self, key: str) -> bool:
        io = imgui.get_io()
        pressed_at = io.mouse_clicked_time[0]
        previous = self._sidebar_click
        double = (
            previous is not None
            and previous[0] == key
            and io.mouse_clicked_last_count[0] == 2
            and 0 < pressed_at - previous[1] <= io.mouse_double_click_time
        )
        self._sidebar_click = None if double else (key, pressed_at)
        return double

    def _controls(self, side: Side) -> ColumnControls:
        return ColumnControls(
            side,
            self._stack(side),
            lambda: self._toggle_column(side),
            lambda key, pick: self._pick_column(side, key, pick),
            lambda key, remove: self._edit_stack_panel(side, key, remove=remove),
            self._stack_resized,
            self.rects,
            self._list_tab_menu if side == "left" else None,
        )

    def _render_wide(
        self, groups: list[SidebarGroup], origin: imgui.ImVec2, status: tuple[int, int]
    ) -> None:
        left = self._controls("left")
        right = self._controls("right")
        disabled = self._disabled_views(groups)
        # ImGui snaps child positions and sizes to whole pixels. Use the same boundaries
        # for the children and their gutters so the full touch target fits between them.
        gutter = calm_gutter_width()
        logical_gutter = gutter / px(1)
        logical_left_rail = self._left_rail_width()
        left_rail_width = floor(px(logical_left_rail))
        right_rail_width = floor(px(budget.RIGHT_RAIL))
        left_rail_start = floor(origin.x)
        left_rail_end = left_rail_start + left_rail_width
        right_rail_start = (
            left_rail_start + floor(imgui.get_window_width()) - right_rail_width
        )

        def place(x: int) -> None:
            imgui.set_cursor_screen_pos(imgui.ImVec2(x, origin.y))

        widths = self._fit_columns(logical_gutter)
        place(left_rail_start)
        activity_rail(
            left,
            left_rail_width,
            groups,
            disabled=disabled,
            labels=self._show_rail_labels(),
            toggle_labels=self._toggle_rail_labels,
        )
        left_width, right_width = floor(px(widths.left)), floor(px(widths.right))
        left_gutter_start = left_rail_end + left_width
        right_gutter_end = right_rail_start - right_width
        editor_start = left_gutter_start + gutter
        editor_end = right_gutter_end - gutter
        column_room = budget.column_room(
            self._column_budget_width(), logical_gutter, logical_left_rail
        )

        if widths.left:
            place(left_rail_end)
            labels = {key: self._views[key].label for key in self._left.keys}
            panel_column(
                left,
                left_width,
                labels,
                self._render_left_panel,
                background="bg.region.side",
                title=S.SHELL_STACK_LISTS,
                summaries={},
                disabled=disabled,
            )
            if any(
                isinstance(self._views[key], (HostedSplit, NativeView))
                for key in left.stack.open_keys
            ):
                self.rects["list"] = self.rects["left_column"]
            place(left_gutter_start)
            maximum = min(
                budget.LEFT_MAX, column_room - (budget.RIGHT_MIN if widths.right else 0)
            )
            resized = splitter(
                "shell_list",
                px(widths.left),
                px(budget.LEFT_MIN),
                px(maximum),
                calm=True,
                regions=("bg.region.side", "bg.region.editor"),
            ) / px(1)
            if abs(resized - widths.left) > 0.5:
                self._resized_width = resized
        place(editor_start)
        self._main(None, editor_end - editor_start)
        running, failed = status
        entries = self._right_entries()
        right_items = [
            right_sidebar.rail_item(panel, running, failed) for panel in entries
        ]
        right_groups = [SidebarGroup("", right_items)]
        if widths.right:
            place(editor_end)
            maximum = min(budget.RIGHT_MAX, column_room - widths.left)
            resized = splitter(
                "shell_right",
                px(widths.right),
                px(budget.RIGHT_MIN),
                px(maximum),
                calm=True,
                reverse=True,
                regions=("bg.region.editor", "bg.region.aux"),
            ) / px(1)
            if abs(resized - widths.right) > 0.5:
                self._resized_right = resized
            place(right_gutter_end)
            renderers = {panel.key: panel.render for panel in entries}
            panel_column(
                right,
                right_width,
                {panel.key: panel.label() for panel in entries},
                lambda key: renderers[key](self),
                background="bg.region.aux",
                title=S.SHELL_RIGHT_SIDEBAR,
                summaries={
                    item.id: item.tooltip_detail
                    for item in right_items
                    if item.tooltip_detail
                },
                disabled={},
            )
        place(right_rail_start)
        activity_rail(
            right,
            right_rail_width,
            right_groups,
            disabled={},
            pulse=self._pulse_badge(),
        )
        if not widths.left:
            place(left_gutter_start)
            edge_strip(left, editor_start - left_gutter_start)
        if not widths.right:
            place(editor_end)
            edge_strip(right, right_gutter_end - editor_end)

    def render_sidebar_inspector(self) -> None:
        """Draw the active editor's properties in the right column."""
        if self.inspector.docked_content is not None:
            with touch_frame_padding():
                self.inspector.docked_content()
        else:
            imgui.text_wrapped(S.SHELL_INSPECTOR_EMPTY)

    def _render_left_panel(self, key: str) -> None:
        view = self._views[key]
        if isinstance(view, (HostedSplit, NativeView)):
            if not self._host.project_open():
                return
            self._list_content(view)
            return
        summary = self._view_summary(key)
        if summary:
            with push_type(TypeStyle.caption):
                imgui.text_wrapped(summary)
        else:
            with push_type(TypeStyle.label):
                imgui.text_wrapped(view.label)
            with push_type(TypeStyle.caption):
                imgui.text_wrapped(S.shell_view_description(key))
        if key != self._marked_view(self._sidebar_groups()):
            reason = (
                self._host.shell_menu_disabled_reason(view.id)
                if isinstance(view, MenuView)
                else None
            )
            imgui.begin_disabled(reason is not None)
            if imgui.button(S.SHELL_OPEN_VIEW, imgui.ImVec2(0, touch_height(0))):
                self.open(view.id)
            imgui.end_disabled()
            if reason is not None:
                imgui.text_wrapped(reason)

    def _view_summary(self, key: str) -> str:
        view = self._views[key]
        if isinstance(view, (MenuView, DirectView)):
            return self._host.shell_action_summary(view.id)
        panel = self._panels.get("group_addresses" if key == GROUP_ADDRESSES else key)
        if panel is not None and panel.summary is not None:
            return panel.summary()
        return ""

    def _scrim(self, left: float, origin: imgui.ImVec2, avail: imgui.ImVec2) -> bool:
        """Dim the body right of a drawer; whether it was pressed (which closes the drawer)."""
        imgui.set_cursor_screen_pos(imgui.ImVec2(left, origin.y))
        size = imgui.ImVec2(max(origin.x + avail.x - left, 1.0), max(avail.y, 1.0))
        imgui.push_style_var(imgui.StyleVar_.window_padding, imgui.ImVec2(0, 0))
        imgui.push_style_color(
            imgui.Col_.child_bg,
            imgui.get_style_color_vec4(imgui.Col_.modal_window_dim_bg),
        )
        imgui.begin_child("##scrim", size, imgui.ChildFlags_.none, _NO_SCROLL)
        imgui.pop_style_color()
        imgui.pop_style_var()
        pressed = imgui.invisible_button("##scrim_button", size)
        self.rects["scrim"] = _rect()
        imgui.end_child()
        return pressed

    def _list(self, view: ListView, width: float, *, drawer: bool) -> None:
        """The view's list in the tablet drawer or the phone drill-down."""
        imgui.push_style_color(imgui.Col_.child_bg, color("bg.canvas"))
        imgui.begin_child(
            "##list_drawer" if drawer else "##list",
            imgui.ImVec2(width, 0),
            imgui.ChildFlags_.always_use_window_padding,
            imgui.WindowFlags_.no_background if drawer else 0,
        )
        imgui.pop_style_color()
        if drawer:
            # Like the navigation drawer, paint above earlier siblings. ImGui
            # can otherwise batch a child background behind the editor groups.
            pos = imgui.get_window_pos()
            imgui.get_window_draw_list().add_rect_filled(
                pos, pos + imgui.get_window_size(), color_u32("bg.canvas")
            )
            self._list_header(view)
        self._list_content(view)
        imgui.end_child()
        self.rects["list"] = _rect()
        if drawer:
            low, high = imgui.get_item_rect_min(), imgui.get_item_rect_max()
            imgui.get_window_draw_list().add_line(
                imgui.ImVec2(high.x - 1, low.y), high, color_u32("border.strong")
            )

    def _open_tree(self, view: ListView, *, pin: bool) -> bool:
        if not self._host.project_open():
            return self._show_welcome()
        key = _TREE_PREFIX + view.id
        self.groups.open(key, view.label, pin=pin)
        self._activated(key)
        return True

    def _list_tab_menu(self) -> None:
        if not self._host.project_open():
            return
        keys = self._left.open_keys
        if self.transient_list:
            keys = (self._list_id,)
        for key in keys:
            view = self._views[key]
            if isinstance(view, (HostedSplit, NativeView)):
                label = S.SHELL_OPEN_AS_TAB
                if len(keys) > 1:
                    label = f"{label} · {view.label}"
                opened = imgui.selectable(
                    f"{label}##open_tree:{key}",
                    False,
                    0,
                    imgui.ImVec2(0, touch_height(0)),
                )[0]
                self.rects[f"open_tree:{key}"] = _rect()
                if opened:
                    self.open(_TREE_PREFIX + key, pin=True)

    def _list_header(self, view: ListView) -> None:
        """Share the phone tab row with the list menu so a preview cannot move the list."""
        size = touch_height(34)
        width = imgui.get_content_region_avail().x - size
        if self.form == "narrow" and len(self.groups.leaves()) == 1 and self.tabs.tabs:
            events = self.tabs.render(
                reserve=size, focused=False, apply_navigation=False
            )
            if events.activated is not None:
                self.activate(events.activated)
            if events.closed is not None:
                self.close(events.closed)
        else:
            x, y = imgui.get_cursor_screen_pos()
            imgui.get_window_draw_list().add_text(
                imgui.ImVec2(
                    x + space(2), y + (size - imgui.get_text_line_height()) / 2
                ),
                color_u32("text.secondary"),
                fit_text(view.label, width - space(3)),
            )
            imgui.dummy(imgui.ImVec2(width, size))
        imgui.same_line(0, 0)
        if imgui.button("##list_menu", imgui.ImVec2(size, size)):
            imgui.open_popup("##list_actions")
        self.rects["left_stack_menu"] = _rect()
        if imgui.begin_popup("##list_actions"):
            self._list_tab_menu()
            imgui.end_popup()

    def activate_device(self, node_id: int, *, pin: bool) -> None:
        """A completed gesture in either hosted tree targets a specific device."""
        self._operation_selection = None
        panel = (
            "device"
            if self.workspace == "commissioning" and "device" in self._panels
            else "editor"
        )
        # On a phone or tablet, keep the row reachable for a second mouse
        # click. Touch and keyboard navigation can drill down immediately.
        drill_at = None
        if (
            self.transient_list
            and not pin
            and (self.list_open or not self.stacked)
            and imgui.is_mouse_released(0)
            and imgui.get_io().mouse_source != imgui.MouseSource.touch_screen
        ):
            drill_at = imgui.get_io().mouse_clicked_time[0] + pin_interval()

        def open_device() -> None:
            self._focus_panel(panel, selection=("device", str(node_id)), pin=pin)
            self._drill_at = drill_at
            if drill_at is not None:
                self.stacked = False
                self.list_open = self.form == "medium"

        # Completed clicks are separate commands. Coalescing selection changes
        # until an idle frame loses earlier pins in a batch of browser input.
        self._request_navigation(open_device)

    def _list_content(self, view: ListView, *, as_tab: bool = False) -> None:
        if isinstance(view, HostedSplit):
            self._panel_content(self._panels[view.list_panel])
        else:
            render = (
                (view.tab_render or view.list_render) if as_tab else view.list_render
            )
            render(self)

    def _main(self, lead: str | None, width: float = 0) -> None:
        """Draw the tab strip above the current editor body or phone list."""
        background = "bg.region.editor" if self.form == "wide" else None
        if not _begin_flat_child("##main", imgui.ImVec2(width, 0), background):
            imgui.end_child()
            return
        self._sync_project()
        show_list = (
            self.form == "narrow"
            and not self.stacked
            and self._host.project_open()
            and self._current_list() is not None
        )
        if show_list and (view := self._current_list()) is not None:
            self._list_header(view)
            if not self.stacked:
                self._list(view, imgui.get_content_region_avail().x, drawer=False)
            imgui.end_child()
            return
        self._live_panels = self._live_hosted_panels()
        if self.form != "wide":
            leaves = self.groups.leaves()
            if len(leaves) > 1:
                for number, group in enumerate(leaves, 1):
                    if number > 1:
                        imgui.same_line(0, space(1))
                    if editor_groups.switch_button(
                        number, group.id == self.groups.active
                    ):
                        self.activate_group(group.id)
                    self.rects[f"group_switch:{group.id}"] = _rect()
            self._draw_group(self.groups.group(self.groups.active), lead)
        else:
            self._draw_group_tree(self.groups.root)
        imgui.end_child()
        if self._group_edit is not None:
            edit, self._group_edit = self._group_edit, None
            edit()

    def _draw_group_tree(self, node: Group | Split) -> None:
        if isinstance(node, Group):
            self._draw_group(node)
            return
        avail = imgui.get_content_region_avail()
        start = imgui.get_cursor_screen_pos()
        gutter = ceil(max(space(2), touch_height(0)))
        down = node.direction == "down"
        total = max(2, floor(avail.y if down else avail.x) - gutter)
        across = avail.x if down else avail.y
        minimum = min(ceil(px(120 if down else 180)), total // 2)
        first = floor(clamp_width(total * node.ratio, minimum, total - minimum))

        def size(along: float, cross: float) -> imgui.ImVec2:
            return imgui.ImVec2(cross, along) if down else imgui.ImVec2(along, cross)

        if _begin_flat_child(f"##split_first_{node.id}", size(first, across), None):
            self._draw_group_tree(node.first)
        imgui.end_child()
        imgui.set_cursor_screen_pos(start + size(first, 0))
        moved = splitter(
            f"editor_group_{node.id}",
            first,
            minimum,
            total - minimum,
            calm=True,
            horizontal=down,
            gutter=gutter,
        )
        self.rects[f"group_splitter:{node.id}"] = last_rect()
        if round(moved) != first:
            self.groups.resize(node.id, round(moved) / total)
        imgui.set_cursor_screen_pos(start + size(first + gutter, 0))
        if _begin_flat_child(
            f"##split_second_{node.id}", size(total - first, across), None
        ):
            self._draw_group_tree(node.second)
        imgui.end_child()

    def _draw_group(self, group: Group, lead: str | None = None) -> None:
        if _begin_flat_child(f"##editor_group_{group.id}", imgui.ImVec2(0, 0), None):
            inspector = self.inspector.docked_content
            try:
                self._group_contents(group, lead)
            finally:
                if group.id != self.groups.active:
                    self.inspector.docked_content = inspector
        imgui.end_child()
        self.rects[f"group:{group.id}"] = _rect()

    def _group_contents(self, group: Group, lead: str | None) -> None:
        panel = self._hosted_panel(group)
        placeholder = (
            panel is not None
            and self._live_panels.get(panel.singleton or panel.name) != group.id
        )
        if (
            not placeholder
            and group.id != self.groups.active
            and imgui.is_window_hovered(imgui.HoveredFlags_.child_windows)
            and (imgui.is_mouse_clicked(0) or imgui.is_mouse_clicked(1))
        ):
            self.activate_group(group.id)
        active = group.id == self.groups.active
        multiple = len(self.groups.leaves()) > 1
        controls = self._host.project_open()
        strip = group.strip
        height = touch_height(34)
        top = imgui.get_cursor_screen_pos()
        room = imgui.get_content_region_avail().x
        if multiple:
            if active:
                editor_groups.focus_line(top, room)
            imgui.set_cursor_screen_pos(top + imgui.ImVec2(0, px(2)))
        if lead is not None and controls:
            self._lead_button(lead)
            imgui.same_line(0, 0)
        tab = strip.active
        quick = (
            controls
            and self.form == "wide"
            and room >= strip.preferred_width() + 4 * height
        )
        can_split = len(self.groups.leaves()) < GROUP_LIMIT
        split = quick and can_split
        close = quick and multiple
        events = strip.render(
            reserve=height * (2 * split + close + controls),
            context_menu=(lambda key: self._group_menu(group, key))
            if controls
            else None,
            group=controls,
            focused=active,
            apply_navigation=False,
        )
        if controls:
            if split:
                imgui.same_line(0, 0)
                if editor_groups.strip_button(
                    editor_groups.SPLIT_DOWN, "split_down", S.SHELL_SPLIT_DOWN, height
                ):
                    self._group_edit = lambda: self.split_group(group.id, "down")
                self.rects[f"group_split_down:{group.id}"] = _rect()
                imgui.same_line(0, 0)
                if editor_groups.strip_button(
                    editor_groups.SPLIT_RIGHT,
                    "split_right",
                    S.SHELL_SPLIT_RIGHT,
                    height,
                ):
                    self._group_edit = lambda: self.split_group(group.id, "right")
                self.rects[f"group_split_right:{group.id}"] = _rect()
            if close:
                imgui.same_line(0, 0)
                if editor_groups.strip_button(
                    editor_groups.CLOSE, "close_group", S.SHELL_CLOSE_GROUP, height
                ):
                    self._group_edit = lambda: self.close_group(group.id)
            imgui.same_line(0, 0)
            if editor_groups.strip_button(
                editor_groups.MORE, "group_menu", S.SHELL_EDITOR_GROUP_ACTIONS, height
            ):
                imgui.open_popup("##group_menu")
            self.rects[f"group_menu:{group.id}"] = _rect()
            if imgui.begin_popup("##group_menu"):
                self._group_menu(group, tab)
                imgui.end_popup()
        if events.activated is not None:
            self.activate(events.activated)
        if events.closed is not None:
            closed = events.closed
            self._group_edit = lambda: self.close(closed)
        if (move := events.moved) is not None:
            key, index = move
            self._group_edit = lambda: self.move_tab(key, index, group.id)
        role = "bg.region.editor" if self.form == "wide" else "bg.surface"
        imgui.push_style_color(imgui.Col_.child_bg, color(role))
        shown = imgui.begin_child(
            "##editor", imgui.ImVec2(0, 0), imgui.ChildFlags_.none, _NO_SCROLL
        )
        imgui.pop_style_color()
        if shown:
            if self._host.project_open() or (
                strip.active is not None and self._tab_available(strip.active)
            ):
                painted_tab = strip.active
                project = self._host.project_service
                before = project.revision
                self._render_active(group)
                if (
                    project.revision != before
                    and self._edited()
                    and painted_tab is not None
                ):
                    strip.pin(painted_tab)
            else:
                self._render_empty_state()
            if (
                controls
                and can_split
                and self.form == "wide"
                and (dropped := editor_groups.edge_drop()) is not None
            ):
                key, direction, before = dropped
                self._group_edit = lambda: self.split_group(
                    group.id, direction, key, before=before
                )
        imgui.end_child()
        self.rects[f"group_body:{group.id}"] = _rect()
        if active:
            self.rects["editor"] = _rect()

    def _group_menu(self, group: Group, key: str | None) -> None:
        def edit_move(tab: str, target: Group) -> Callable[[], None]:
            return lambda: self.move_tab(tab, len(target.strip.tabs), target.id)

        leaves = self.groups.leaves()
        if editor_groups.action(S.SHELL_SPLIT_DOWN, enabled=len(leaves) < GROUP_LIMIT):
            self._group_edit = lambda: self.split_group(group.id, "down", key)
        if editor_groups.action(S.SHELL_SPLIT_RIGHT, enabled=len(leaves) < GROUP_LIMIT):
            self._group_edit = lambda: self.split_group(group.id, "right", key)
        if key is not None:
            for number, other in enumerate(leaves, 1):
                if other is group:
                    continue
                pressed = editor_groups.action(
                    S.SHELL_MOVE_TO_EDITOR_GROUP.format(number=number)
                )
                self.rects[f"group_move:{other.id}"] = _rect()
                if pressed:
                    self._group_edit = edit_move(key, other)

        if len(leaves) > 1 and editor_groups.action(S.SHELL_CLOSE_GROUP):
            self._group_edit = lambda: self.close_group(group.id)

    def _lead_button(self, lead: str) -> None:
        height = touch_height(34.0)
        icon, text = (
            (_LIST_ICON, S.SHELL_LIST) if lead == "list" else (_BACK_ICON, S.SHELL_BACK)
        )
        with push_type(TypeStyle.caption):
            if imgui.button(f"{icon} {text}##shell_{lead}", imgui.ImVec2(0, height)):
                if lead == "list":
                    self._request_navigation(
                        lambda: self._show_list_drawer(not self.list_open)
                    )
                else:
                    self._request_navigation(self._show_phone_list)
        self.rects["list_button" if lead == "list" else "back"] = _rect()

    def _show_phone_list(self) -> None:
        self.stacked = False

    def _show_hosted_placeholder(
        self, group: Group, panel: PanelDefinition, selection: Selection | None
    ) -> None:
        title = next(
            (tab.title for tab in group.strip.tabs if tab.key == group.strip.active),
            panel.label,
        ).removesuffix(f" · {panel.label}")
        kind = (
            {
                "device": PROJECT_M.PANEL_DEVICE,
                "group_address": PROJECT_M.PANEL_GROUP_ADDRESS,
                "group_range": PROJECT.PANEL_GROUP_RANGE,
                "area": PROJECT.PANEL_AREA,
                "line": PROJECT.PANEL_LINE,
                "segment": PROJECT.PANEL_SEGMENT,
                "backbone": PROJECT.PANEL_BACKBONE,
                "space": PROJECT_M.PANEL_BUILDINGS,
            }.get(selection[0], panel.label)
            if selection is not None
            else panel.label
        )
        if editor_groups.hosted_placeholder(title or panel.label, kind):
            self.activate_group(group.id)
        self.rects[f"group_placeholder:{group.id}"] = _rect()

    def _render_active(self, group: Group) -> None:
        key = group.strip.active
        active = group.id == self.groups.active
        editing = self._operation_edit if active else None
        if editing is not None and (
            editing[0] != key
            or (
                editing[1] != imgui.internal.get_active_id() and not edit_being_stored()
            )
        ):
            self._operation_edit = editing = None
        if key is None:
            self._with_inspector(self._choose_hint)
            return
        if key.startswith(_TREE_PREFIX):
            view = self._views.get(key.removeprefix(_TREE_PREFIX))
            if isinstance(view, (HostedSplit, NativeView)):
                self._list_content(view, as_tab=True)
            return
        panel_name, selection = tab_target(key)
        if selection is None and editing is not None:
            selection = editing[2]
        if panel_name is not None:
            if selection is not None and self._host.project_service.loading:
                return
            panel = self._panels.get(panel_name)
            if panel is None:
                self._group_edit = lambda: self.close(key)
                return
            if (
                self._live_panels.get(panel.singleton or panel.name, group.id)
                != group.id
            ):
                self._show_hosted_placeholder(group, panel, selection)
                return
            self._with_inspector(
                lambda: self._render_panel(panel, key, selection, follow=active),
                key,
                selection,
            )
            return
        if selection is None:
            self._with_inspector(self._choose_hint, key)
            return
        kind, ref = selection
        native = next((n for n in self._natives if kind in n.kinds), None)
        if native is not None:
            native.editor_render(self, kind, ref)
        else:
            imgui.text_disabled(key)

    def _with_inspector(
        self,
        content: Callable[[], None],
        key: str | None = None,
        binding: Selection | None = None,
    ) -> None:
        if not self._host.project_open():
            content()
            return
        form = self.form or "wide"
        self.inspector.toggle_button(form)
        self.inspector.render(
            form, content, lambda: self._render_inspector(key, binding)
        )

    def _render_inspector(self, key: str | None, binding: Selection | None) -> None:
        if self.tabs.active != key:
            return
        pages = self._inspector_pages()
        page = self._active_inspector_page(pages)
        if page is None:
            with push_type(TypeStyle.caption):
                imgui.text_wrapped(S.SHELL_INSPECTOR_EMPTY)
            return
        if (
            binding is not None
            and binding[0] == "device"
            and (title := self._host.selection_title(*binding))
        ):
            with push_type(TypeStyle.body_strong):
                imgui.text_wrapped(title)
        if len(pages) > 1:
            gap = imgui.get_style().item_spacing.x
            width = (imgui.get_content_region_avail().x - gap * (len(pages) - 1)) / len(
                pages
            )
            for index, choice in enumerate(pages):
                if index:
                    imgui.same_line()
                if choice == page:
                    imgui.push_style_color(imgui.Col_.button, color("bg.selected"))
                label = fit_text(
                    self._panels[choice].label,
                    width - 2 * imgui.get_style().frame_padding.x,
                )
                pressed = imgui.button(
                    f"{label}###inspector_{choice}",
                    imgui.ImVec2(width, touch_height(0)),
                )
                if choice == page:
                    imgui.pop_style_color()
                if pressed:
                    self.set_inspector(page=choice)
                    page = self._active_inspector_page(pages) or page
        if imgui.begin_child(f"##inspector_page_{page}", imgui.ImVec2(0, 0)):
            panel = self._panels[page]
            live = self._live_panels.get(panel.singleton or panel.name)
            if live is None or live == self.groups.active:
                with touch_frame_padding(), _bound_ids(key):
                    self._panel_content(panel, binding=binding)
            else:
                imgui.text_wrapped(S.SHELL_ONE_GROUP_AT_A_TIME)
        imgui.end_child()

    def _render_panel(
        self,
        panel: PanelDefinition,
        key: str,
        binding: Selection | None,
        *,
        follow: bool,
    ) -> None:
        """A hosted editor panel in its own child."""
        imgui.push_style_color(imgui.Col_.child_bg, color("bg.surface"))
        shown = imgui.begin_child(
            f"##panel_{panel.name}",
            imgui.ImVec2(0, 0),
            imgui.ChildFlags_.always_use_window_padding,
        )
        imgui.pop_style_color()
        if shown:
            with _bound_ids(key):
                self._render_panel_content(panel, binding, follow=follow)
        imgui.end_child()

    def _render_panel_content(
        self, panel: PanelDefinition, binding: Selection | None, *, follow: bool
    ) -> None:
        if (
            panel.name == "device"
            and self.workspace == "commissioning"
            and (selection := binding or self._host.selection()) is not None
            and selection[0] == "device"
        ):
            self._host.render_device_programming(
                int(selection[1]) if binding is not None else None
            )
            if imgui.button(PROJECT.PANEL_EDITOR, imgui.ImVec2(0, touch_height(28.0))):
                self.open_panel("editor", selection=selection)
        monitor = self._host.monitor_destination if panel.name == "monitor" else None
        self._panel_content(panel, binding=binding, follow=follow)
        if monitor is not None and self._host.monitor_destination not in (
            monitor,
            None,
        ):
            self._remember_location()

    def _panel_content(
        self,
        panel: PanelDefinition,
        *,
        binding: Selection | None = None,
        follow: bool = False,
    ) -> None:
        if binding is not None and panel.render_bound is not None:
            if panel.render_bound(binding) and follow:
                self._queue_selection(_SelectionSwitch(self.tabs.active))
        else:
            panel.render()

    def _choose_hint(self) -> None:
        avail = imgui.get_content_region_avail()
        with push_type(TypeStyle.body):
            text = S.SHELL_CHOOSE_VIEW
            size = imgui.calc_text_size(text)
            imgui.set_cursor_pos(
                imgui.ImVec2(
                    max((avail.x - size.x) / 2, space(3)),
                    max(avail.y / 2 - size.y, space(3)),
                )
            )
            imgui.text_colored(color("text.secondary"), text)
