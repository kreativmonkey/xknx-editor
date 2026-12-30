from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from pathlib import Path
from time import thread_time
from types import SimpleNamespace
from typing import cast

import pytest
from editor_gui.plugins.project.ui.paste_special import _Clipboard
from editor_gui.web.touch import ImGuiTouchUi, TouchGestures
from editor_shell.host import ShellHost
from editor_shell.shell import Shell
from editor_shell.tests.support import Host as ShellTestHost
from editor_shell.tests.support import frame as shell_frame
from editor_shell.text_search import Query, SearchText
from editor_shell.views import group_addresses_view
from editor_shell.views_ga import tree
from editor_shell.views_ga.group_value import GroupValueReads
from editor_shell.views_ga.strings import S
from editor_shell.widgets import inline_rename
from editor_shell.widgets.address_tree_row import Highlight, RowArea
from editor_shell.widgets.inspector import Inspector
from imgui_bundle import imgui

from xknxeditor.app import settings
from xknxeditor.app.plugins.base import Logger
from xknxeditor.app.plugins.catalog.service import CatalogService
from xknxeditor.app.plugins.logger.service import LogService
from xknxeditor.app.plugins.project.service import ProjectService
from xknxeditor.proj.core.addressing import GroupAddressStyle, format_ga
from xknxeditor.proj.core.service import GroupAddressInfo, GroupRangeInfo


class Host:
    transient_list = False

    def __init__(self, project: ProjectService) -> None:
        self.inspector = Inspector()
        self.selection: tuple[str, str] | None = None
        self.host = cast(
            ShellHost,
            SimpleNamespace(project_service=project, selection=lambda: self.selection),
        )
        self.opens: list[tuple[str, str, str, bool]] = []

    def open_object(
        self, kind: str, ref: str, title: str, *, pin: bool, keep_list: bool = False
    ) -> None:
        self.selection = (kind, ref)
        self.opens.append((kind, ref, title, pin))

    def list_drop_applied(self) -> None:
        pass


@pytest.fixture
def project(tmp_path: Path) -> Iterator[ProjectService]:
    project = ProjectService(CatalogService(tmp_path / "catalog.xknxcatalog"))
    project.set_logger(Logger(LogService(), "project"))
    project.new(tmp_path / "tree.xknx")
    yield project
    project.close()


@pytest.fixture
def context(monkeypatch: pytest.MonkeyPatch) -> Iterator[imgui.IO]:
    ctx = imgui.create_context()
    io = imgui.get_io()
    io.display_size = imgui.ImVec2(1000, 800)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures
    io.config_flags |= imgui.ConfigFlags_.nav_enable_keyboard
    io.delta_time = 1 / 60
    yield io
    inline_rename.reset()
    imgui.destroy_context(ctx)


class Render:
    def __init__(
        self,
        project: ProjectService,
        monkeypatch: pytest.MonkeyPatch,
        *,
        start_expanded: bool = True,
        dpt_names: Callable[[], Mapping[str, str]] = dict,
        group_reads: GroupValueReads | None = None,
    ) -> None:
        if start_expanded:
            monkeypatch.setattr(tree, "saved_expansion", lambda: "all")
        self.host = Host(project)
        self.tree = tree.GroupAddressTree(
            project, lambda _text: None, dpt_names, group_reads=group_reads
        )
        self.rects: dict[str, RowArea] = {}
        self.highlights: dict[str, Highlight] = {}
        self.shell: Shell | None = None
        self.width = 480
        draw = tree.address_tree_row

        def row(
            id: str,
            address: str,
            name: str,
            metadata: str,
            depth: int,
            height: float,
            *,
            selected: bool,
            expanded: bool | None,
            highlight: Highlight | None = None,
        ) -> RowArea:
            area = draw(
                id,
                address,
                name,
                metadata,
                depth,
                height,
                selected=selected,
                expanded=expanded,
                highlight=highlight,
            )
            self.rects[address] = area
            if highlight is not None:
                self.highlights[address] = highlight
            return area

        monkeypatch.setattr(tree, "address_tree_row", row)

    def frame(self) -> None:
        self.rects.clear()
        self.highlights.clear()
        if self.shell is not None:
            shell_frame(self.shell, self.width)
            return
        imgui.new_frame()
        imgui.set_next_window_pos(imgui.ImVec2(0, 0))
        imgui.set_next_window_size(imgui.ImVec2(480, 520))
        imgui.begin("Host")
        self.tree.render(self.host)
        imgui.end()
        imgui.render()

    def point(self, address: str) -> tuple[float, float]:
        area = self.rects[address]
        x, y = round(area.name_start + 5), round((area.start.y + area.end.y) / 2)
        imgui.get_io().add_mouse_pos_event(x, y)
        self.frame()
        return x, y

    def use_shell(
        self,
        project: ProjectService,
        monkeypatch: pytest.MonkeyPatch,
        path: Path,
        width: int,
    ) -> Shell:
        monkeypatch.setattr(settings, "config_dir", lambda: path)
        host = ShellTestHost()
        monkeypatch.setattr(host, "project_service", project)
        shell = Shell(
            host, natives=(group_addresses_view(project, lambda _text: None),)
        )
        self.shell, self.width = shell, width
        self.frame()
        shell.open("groupAddresses")
        self.frame()
        return shell


def _add_ga(project: ProjectService, address: str, name: str) -> int:
    ga = project.create_group_address(address, name)
    assert ga is not None
    return ga


@pytest.mark.parametrize(
    ("style", "choices"),
    [
        (GroupAddressStyle.FREE, (("Group Range…", True), ("Group Address…", True))),
        (
            GroupAddressStyle.TWO_LEVEL,
            (("Main Group…", True), ("Group Address…", False)),
        ),
        (
            GroupAddressStyle.THREE_LEVEL,
            (
                ("Main Group…", True),
                ("Middle Group…", False),
                ("Group Address…", False),
            ),
        ),
    ],
)
def test_new_menu_follows_the_project_address_style(
    style: GroupAddressStyle,
    choices: tuple[tuple[str, bool], ...],
    project: ProjectService,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    context: imgui.IO,
) -> None:
    project.new(tmp_path / "styled.xknx", group_address_style=style)
    render = Render(project, monkeypatch)
    clicks: list[tuple[str, bool]] = []
    new_pos = imgui.ImVec2()
    button = imgui.button
    menu_item = imgui.menu_item

    def draw_button(label: str, size: imgui.ImVec2 | None = None) -> bool:
        nonlocal new_pos
        clicked = button(label, size)
        if label.endswith("###ga_new"):
            new_pos = imgui.get_item_rect_min() + imgui.ImVec2(5, 5)
        return clicked

    def draw_menu_item(
        label: str, shortcut: str, selected: bool, enabled: bool = True
    ) -> tuple[bool, bool]:
        clicks.append((label, enabled))
        return menu_item(label, shortcut, selected, enabled)

    monkeypatch.setattr(imgui, "button", draw_button)
    monkeypatch.setattr(imgui, "menu_item", draw_menu_item)
    render.frame()
    context.add_mouse_pos_event(new_pos.x, new_pos.y)
    render.frame()
    context.add_mouse_button_event(0, True)
    render.frame()
    context.add_mouse_button_event(0, False)
    render.frame()
    assert clicks == list(choices)


@pytest.mark.usefixtures("context")
@pytest.mark.parametrize(
    ("mode", "visible"),
    [
        (None, ["1", "1/2"]),
        ("collapsed", ["1"]),
        ("main", ["1", "1/2"]),
        ("all", ["1", "1/2", "1/2/3"]),
    ],
)
def test_tree_uses_saved_expansion_on_first_show(
    project: ProjectService,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    mode: str | None,
    visible: list[str],
) -> None:
    monkeypatch.setattr(settings, "config_dir", lambda: tmp_path)
    if mode is not None:
        settings.save_settings("app", {"ga_tree_expand": mode})
    _add_ga(project, "1/2/3", "Kitchen")
    render = Render(project, monkeypatch, start_expanded=False)
    render.frame()
    assert list(render.rects) == visible

    # The user's state takes precedence until the project generation changes.
    render.tree.rows.toggle(render.tree.rows.roots[0])
    settings.save_settings("app", {"ga_tree_expand": "main"})
    render.frame()
    user_rows = ["1", "1/2"] if mode == "collapsed" else ["1"]
    assert list(render.rects) == user_rows
    project.new(
        tmp_path / "new-tree.xknx", group_address_style=GroupAddressStyle.TWO_LEVEL
    )
    _add_ga(project, "2/5", "Hall")
    render.frame()
    assert list(render.rects) == ["2", "2/5"]


@pytest.mark.usefixtures("context")
def test_filter_restores_the_users_expansion(
    project: ProjectService, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(settings, "config_dir", lambda: tmp_path)
    _add_ga(project, "1/2/3", "Kitchen")
    _add_ga(project, "2/3/4", "Hall")
    render = Render(project, monkeypatch, start_expanded=False)
    render.frame()
    render.tree.rows.toggle(render.tree.rows.roots[1])
    render.frame()
    initial = list(render.rects)
    assert initial == ["1", "1/2", "2"]
    render.tree.filter = "Hall"
    render.frame()
    assert list(render.rects) == ["2", "2/3", "2/3/4"]
    render.tree.filter = ""
    render.frame()
    assert list(render.rects) == initial


@pytest.mark.usefixtures("context")
def test_fuzzy_filter_keeps_tree_order_and_marks_only_the_best_hit(
    project: ProjectService, monkeypatch: pytest.MonkeyPatch
) -> None:
    _add_ga(project, "1/2/3", "Licht Küche")
    light = _add_ga(project, "1/2/4", "Küche")
    project.set_group_address_dpt(light, "DPST-1-1")
    _add_ga(project, "2/1/4", "Hall")
    _add_ga(project, "12/7/254", "Boiler")
    first_group = project.get_group_range_tree()[0]
    project.rename_group_range(first_group.id, "Erdgeschoss")
    hvac = next(
        group for group in project.get_group_range_tree() if group.address == "12"
    )
    project.rename_group_range(hvac.id, "12 HVAC")
    render = Render(project, monkeypatch)
    render.frame()
    for query, visible in (
        ("lkue", ["1", "1/2", "1/2/3"]),
        ("1/2", ["1", "1/2", "1/2/3", "1/2/4"]),
        ("1.2.3", ["1", "1/2", "1/2/3"]),
        ("12 3", ["1", "1/2", "1/2/3"]),
        ("kuche", ["1", "1/2", "1/2/3", "1/2/4"]),
        ("erdg", ["1", "1/2", "1/2/3", "1/2/4"]),
        ("switch", ["1", "1/2", "1/2/4"]),
    ):
        render.tree.filter = query
        render.frame()
        assert list(render.rects) == visible
        assert len(render.highlights) == 1
        if query == "lkue":
            assert render.highlights == {"1/2/3": ("name", ((0, 1), (6, 8), (10, 11)))}
        if query == "kuche":
            assert render.highlights == {"1/2/4": ("name", ((0, 5),))}
    render.tree.filter = " "
    render.frame()
    assert not render.highlights and "2/1/4" in render.rects

    score = Query._fuzzy_score  # pyright: ignore[reportPrivateUsage]
    calls = 0

    def count(
        query: Query, text: str | SearchText, indices: list[int] | None = None
    ) -> int | None:
        nonlocal calls
        calls += 1
        return score(query, text, indices)

    monkeypatch.setattr(Query, "_fuzzy_score", count)
    render.tree.filter = "1-2"
    render.frame()
    assert calls > 0 and "12" not in render.rects
    calls = 0
    for _ in range(3):
        render.frame()
    assert calls == 0


def test_expand_and_collapse_all_from_touch_context(
    project: ProjectService,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    context: imgui.IO,
) -> None:
    from editor_gui import web
    from editor_shell.views_ga.strings import S

    monkeypatch.setattr(settings, "config_dir", lambda: tmp_path)
    monkeypatch.setattr(web, "touch_used", lambda: True)
    _add_ga(project, "1/2/3", "Light")
    render = Render(project, monkeypatch, start_expanded=False)
    render.frame()
    touch = TouchGestures(ImGuiTouchUi(context))
    for label, expected in (
        (S.GA_TREE_EXPAND_ALL, ["1", "1/2", "1/2/3"]),
        (S.GA_TREE_COLLAPSE_ALL, ["1"]),
    ):
        position = _menu_position(monkeypatch, label)
        _touch_long_press(render, touch, "1")
        assert position
        _touch_tap(render, touch, position[0])
        assert list(render.rects) == expected


@pytest.mark.usefixtures("context")
def test_filter_keeps_ancestors_of_a_matching_address_and_opens_collapsed_groups(
    project: ProjectService, monkeypatch: pytest.MonkeyPatch
) -> None:
    _add_ga(project, "1/2/3", "Kitchen switch")
    _add_ga(project, "1/2/4", "Hall switch")
    _add_ga(project, "2/2/4", "Blinds")
    render = Render(project, monkeypatch)
    render.frame()
    root = render.tree.rows.roots[0]
    render.tree.rows.toggle(root)
    render.tree.filter = " kitchen "
    render.frame()
    assert list(render.rects) == ["1", "1/2", "1/2/3"]
    render.tree.filter = ""
    render.frame()
    assert list(render.rects) == ["1", "2", "2/2", "2/2/4"]


def test_double_click_renames_through_project_service_in_one_undo_step(
    project: ProjectService, monkeypatch: pytest.MonkeyPatch, context: imgui.IO
) -> None:
    ga_id = _add_ga(project, "1/2/3", "Kitchen")
    render = Render(project, monkeypatch)
    render.frame()
    render.point("1/2/3")
    for _ in range(2):
        context.add_mouse_button_event(0, True)
        render.frame()
        context.add_mouse_button_event(0, False)
        render.frame()
    render.frame()
    render.frame()
    assert render.host.opens[-1] == ("ga", str(ga_id), "1/2/3 Kitchen", True)
    for char in "Hall":
        context.add_input_character(ord(char))
    render.frame()
    context.add_key_event(imgui.Key.enter, True)
    render.frame()
    assert project.group_addresses[0].name == "Hall"
    assert project.undo()
    assert project.group_addresses[0].name == "Kitchen"


@pytest.mark.parametrize("width", [1280, 800, 400])
@pytest.mark.parametrize("drag", [False, True])
def test_second_press_can_rename_or_drag_at_every_shell_width(
    project: ProjectService,
    monkeypatch: pytest.MonkeyPatch,
    context: imgui.IO,
    tmp_path: Path,
    width: int,
    drag: bool,
) -> None:
    ga_id = _add_ga(project, "1/2/3", "Kitchen")
    _add_ga(project, "2/1/1", "Blinds")
    render = Render(project, monkeypatch)
    shell = render.use_shell(project, monkeypatch, tmp_path, width)
    x, y = render.point("1/2/3")
    key = f"ga:{ga_id}"
    context.add_mouse_button_event(0, True)
    render.frame()
    context.add_mouse_button_event(0, False)
    render.frame()
    assert shell.tabs.active == key
    assert not shell.tabs.tabs[0].pinned
    context.add_mouse_button_event(0, True)
    render.frame()
    assert not shell.tabs.tabs[0].pinned
    if drag:
        area = render.rects["2/1"]
        target_y = (area.start.y + area.end.y) / 2
        for step in range(1, 5):
            context.add_mouse_pos_event(x, y + (target_y - y) * step / 4)
            render.frame()
        render.frame()
    context.add_mouse_button_event(0, False)
    render.frame()
    for _ in range(3):
        render.frame()
    if drag:
        assert not shell.tabs.tabs[0].pinned
        address = project.get_group_address(ga_id)
        assert address is not None and address.address == "2/1/3"
    else:
        assert shell.tabs.tabs[0].pinned
        for char in "Hall":
            context.add_input_character(ord(char))
        render.frame()
        context.add_key_event(imgui.Key.enter, True)
        render.frame()
        assert project.group_addresses[0].name == "Hall"


def _popup() -> imgui.internal.Window:
    popups = imgui.get_current_context().open_popup_stack
    assert len(popups) == 1
    return popups[0].window


def test_right_click_opens_row_context_at_the_pointer(
    project: ProjectService, monkeypatch: pytest.MonkeyPatch, context: imgui.IO
) -> None:
    _add_ga(project, "1/2/3", "Kitchen")
    render = Render(project, monkeypatch)
    render.frame()
    pointer = render.point("1/2/3")
    context.add_mouse_button_event(1, True)
    render.frame()
    context.add_mouse_button_event(1, False)
    render.frame()
    popup = _popup()
    assert (popup.pos.x, popup.pos.y) == pointer
    assert render.tree._context_row == ("ga", project.group_addresses[0].id)  # pyright: ignore[reportPrivateUsage]


def test_browser_long_press_reaches_the_same_row_context(
    project: ProjectService, monkeypatch: pytest.MonkeyPatch, context: imgui.IO
) -> None:
    _add_ga(project, "1/2/3", "Kitchen")
    render = Render(project, monkeypatch)
    render.frame()
    x, y = render.point("1/2/3")
    touch = TouchGestures(ImGuiTouchUi(context))
    touch.handle({"p": "down", "x": x, "y": y}, 0.0)
    render.frame()
    touch.handle({"p": "hold", "x": x, "y": y}, 0.5)
    touch.handle({"p": "up", "x": x, "y": y}, 0.6)
    for _ in range(4):
        render.frame()
    popup = _popup()
    assert (popup.pos.x, popup.pos.y) == (x, y)
    assert render.tree._context_row == ("ga", project.group_addresses[0].id)  # pyright: ignore[reportPrivateUsage]
    assert not render.host.opens


@pytest.mark.parametrize(
    ("action", "expected"),
    [
        (S.CONTEXT_COPY_NAME, "Kitchen"),
        (S.CONTEXT_COPY_PATH, "Lights/Switching/Kitchen"),
    ],
)
def test_row_menu_copies_name_and_path(
    project: ProjectService,
    monkeypatch: pytest.MonkeyPatch,
    context: imgui.IO,
    action: str,
    expected: str,
) -> None:
    main = project.create_group_range(None, "Lights", 1)
    assert main is not None
    assert project.create_group_range(main, "Switching", 2) is not None
    _add_ga(project, "1/2/3", "Kitchen")
    render = Render(project, monkeypatch)
    clipboard: list[str] = []
    menu_item = imgui.menu_item

    def choose(
        label: str, key: str, selected: bool, enabled: bool = True
    ) -> tuple[bool, bool]:
        result = menu_item(label, key, selected, enabled)
        if label == action:
            imgui.close_current_popup()
            return True, selected
        return result

    monkeypatch.setattr(imgui, "set_clipboard_text", clipboard.append)
    monkeypatch.setattr(imgui, "menu_item", choose)
    render.frame()
    render.point("1/2/3")
    context.add_mouse_button_event(1, True)
    render.frame()
    context.add_mouse_button_event(1, False)
    render.frame()
    assert clipboard == [expected]


@pytest.mark.usefixtures("context")
@pytest.mark.parametrize("count", [2000, 5000])
def test_large_multilingual_filter_is_clipped_and_reindexed_only_at_a_revision(
    project: ProjectService,
    monkeypatch: pytest.MonkeyPatch,
    record_property: Callable[[str, float], None],
    count: int,
) -> None:
    calls = 0
    ranges = [
        GroupRangeInfo(
            1,
            "Lighting",
            0,
            count,
            [],
            [
                GroupAddressInfo(
                    i,
                    i + 1,
                    format_ga(i + 1, GroupAddressStyle.TWO_LEVEL),
                    f"Lúč Küche Жила {i}",
                    ("DPST-1-1", "DPST-5-1")[i % 2],
                    [],
                    "",
                    "",
                    False,
                )
                for i in range(count)
            ],
            address="1",
        )
    ]

    def get_group_range_tree(_project: ProjectService) -> list[GroupRangeInfo]:
        nonlocal calls
        calls += 1
        return ranges

    monkeypatch.setattr(ProjectService, "get_group_range_tree", get_group_range_tree)
    render = Render(
        project,
        monkeypatch,
        dpt_names=lambda: {
            "DPST-1-1": "Schalten",
            "DPST-5-1": "Процент",
        },
    )
    start = thread_time()
    render.frame()
    cold_ms = (thread_time() - start) * 1000
    record_property("cold_frame_ms", cold_ms)
    assert 0 < len(render.rects) < 35
    assert calls == 1
    render.frame()
    render.tree.filter = "Lůč ж"
    start = thread_time()
    render.frame()
    fuzzy_ms = (thread_time() - start) * 1000
    record_property("fuzzy_frame_ms", fuzzy_ms)
    assert 0 < len(render.rects) < 35
    rows = render.tree.rows.visible(render.tree.filter)
    assert len(rows) == count + 1
    assert rows is render.tree.rows.visible(render.tree.filter)
    assert calls == 1
    roots = render.tree.rows.roots
    _add_ga(project, "1/2/3", "Revision bump")
    render.frame()
    assert calls == 2
    assert render.tree.rows.roots is roots
    ranges = list(ranges)
    _add_ga(project, "1/2/4", "New tree")
    render.frame()
    assert render.tree.rows.roots is not roots


def _drag(render: Render, io: imgui.IO, *, copy: bool) -> None:
    render.frame()
    x, y = render.point("1/2/3")
    area = render.rects["2/1"]
    target_y = round((area.start.y + area.end.y) / 2)
    if copy:
        io.add_key_event(imgui.Key.mod_ctrl, True)
    io.add_mouse_button_event(0, True)
    render.frame()
    for step in range(1, 5):
        io.add_mouse_pos_event(x, y + (target_y - y) * step / 4)
        render.frame()
    render.frame()
    io.add_mouse_button_event(0, False)
    render.frame()


def test_drag_from_one_group_into_another_moves_the_address(
    project: ProjectService, monkeypatch: pytest.MonkeyPatch, context: imgui.IO
) -> None:
    light = _add_ga(project, "1/2/3", "Light")
    _add_ga(project, "2/1/1", "Blinds")
    _drag(Render(project, monkeypatch), context, copy=False)
    address = project.get_group_address(light)
    assert address is not None and address.address == "2/1/3"
    assert project.undo()
    address = project.get_group_address(light)
    assert address is not None and address.address == "1/2/3"


def test_copy_drop_opens_the_shared_paste_special_dialog(
    project: ProjectService, monkeypatch: pytest.MonkeyPatch, context: imgui.IO
) -> None:
    _add_ga(project, "1/2/3", "Light")
    _add_ga(project, "2/1/1", "Blinds")
    render = Render(project, monkeypatch)
    _drag(render, context, copy=True)
    context.add_key_event(imgui.Key.mod_ctrl, False)
    render.frame()
    assert _popup().name.endswith("###paste_native_ga")
    context.add_key_event(imgui.Key.enter, True)
    render.frame()
    assert (
        len([ga for ga in project.group_addresses if ga.address.startswith("2/1/")])
        == 2
    )


@pytest.mark.parametrize("cut", [False, True])
def test_context_clipboard_pastes_into_another_group(
    project: ProjectService,
    monkeypatch: pytest.MonkeyPatch,
    context: imgui.IO,
    cut: bool,
) -> None:
    light = _add_ga(project, "1/2/3", "Light")
    _add_ga(project, "2/1/1", "Blinds")
    render = Render(project, monkeypatch)
    menu_item = imgui.menu_item
    action = ""
    clicked: list[str] = []

    def choose(
        label: str, key: str, selected: bool, enabled: bool = True
    ) -> tuple[bool, bool]:
        result = menu_item(label, key, selected, enabled)
        if enabled and action == label and label not in clicked:
            clicked.append(label)
            imgui.close_current_popup()
            return True, selected
        return result

    def pick(address: str, label: str) -> None:
        nonlocal action
        render.point(address)
        action = label
        context.add_mouse_button_event(1, True)
        render.frame()
        context.add_mouse_button_event(1, False)
        render.frame()
        assert label in clicked
        action = ""

    monkeypatch.setattr(imgui, "menu_item", choose)
    _Clipboard.copied = None
    try:
        render.frame()
        pick("1/2/3", S.CONTEXT_CUT if cut else S.CONTEXT_COPY)
        pick("2/1", S.CONTEXT_PASTE if cut else S.CONTEXT_PASTE_SPECIAL)
        if not cut:
            render.frame()
            assert _popup().name.endswith("###paste_native_ga")
            context.add_key_event(imgui.Key.enter, True)
            render.frame()
        copied = [ga for ga in project.group_addresses if ga.name == "Light"]
        if cut:
            assert [(ga.id, ga.address) for ga in copied] == [(light, "2/1/3")]
        else:
            assert [ga.address for ga in copied] == ["1/2/3", "2/1/0"]
        assert project.undo()
        assert [ga.address for ga in project.group_addresses] == ["1/2/3", "2/1/1"]
    finally:
        _Clipboard.copied = None


@pytest.mark.parametrize("width", [800, 400])
def test_single_mouse_click_drills_down_after_double_click_interval(
    project: ProjectService,
    monkeypatch: pytest.MonkeyPatch,
    context: imgui.IO,
    tmp_path: Path,
    width: int,
) -> None:
    ga_id = _add_ga(project, "1/2/3", "Light")
    render = Render(project, monkeypatch)
    shell = render.use_shell(project, monkeypatch, tmp_path, width)
    render.point("1/2/3")
    context.add_mouse_button_event(0, True)
    render.frame()
    context.add_mouse_button_event(0, False)
    render.frame()
    render.frame()
    assert render.rects
    context.delta_time = 0.51
    render.frame()
    render.frame()
    assert not render.rects
    assert shell.tabs.active == f"ga:{ga_id}"
    assert not shell.tabs.tabs[0].pinned


def _touch_long_press(render: Render, touch: TouchGestures, address: str) -> None:
    x, y = render.point(address)
    touch.handle({"p": "down", "x": x, "y": y}, 0.0)
    render.frame()
    touch.handle({"p": "hold", "x": x, "y": y}, 0.5)
    touch.handle({"p": "up", "x": x, "y": y}, 0.6)
    for _ in range(4):
        render.frame()


def _menu_position(monkeypatch: pytest.MonkeyPatch, action: str) -> list[imgui.ImVec2]:
    positions: list[imgui.ImVec2] = []
    menu_item = imgui.menu_item

    def record(
        label: str, shortcut: str, selected: bool, enabled: bool = True
    ) -> tuple[bool, bool]:
        result = menu_item(label, shortcut, selected, enabled)
        if label == action:
            positions[:] = [
                (imgui.get_item_rect_min() + imgui.get_item_rect_max()) * 0.5
            ]
        return result

    monkeypatch.setattr(imgui, "menu_item", record)
    return positions


def _touch_tap(render: Render, touch: TouchGestures, pos: imgui.ImVec2) -> None:
    touch.handle({"p": "down", "x": pos.x, "y": pos.y}, 0.8)
    render.frame()
    touch.handle({"p": "up", "x": pos.x, "y": pos.y}, 0.9)
    for _ in range(5):
        touch.step(0.9)
        render.frame()


def test_group_reads_check_the_generation_at_submission() -> None:
    generation = 1
    sent: list[str] = []

    def clock() -> float:
        nonlocal generation
        generation = 2
        return 1.0

    reads = GroupValueReads(
        lambda: True, sent.append, clock=clock, project_generation=lambda: generation
    )
    reads.schedule(["1/1/1"], generation=1)
    reads.pump()
    assert sent == []

    reads.schedule(["2/1/1"], generation=2)
    reads.schedule(["1/1/2"], generation=1)
    reads.pump()
    assert sent == ["2/1/1"]


@pytest.mark.parametrize("address", ["1", "1/2/3"])
@pytest.mark.parametrize("reachable", [True, False])
def test_group_reads_from_touch_context(
    project: ProjectService,
    monkeypatch: pytest.MonkeyPatch,
    context: imgui.IO,
    address: str,
    reachable: bool,
) -> None:
    _add_ga(project, "1/2/3", "Light")
    _add_ga(project, "1/3/4", "Blind")
    sent: list[str] = []
    now = 0.0
    connected = reachable
    reads = GroupValueReads(lambda: connected, sent.append, clock=lambda: now)
    render = Render(project, monkeypatch, group_reads=reads)
    touch = TouchGestures(ImGuiTouchUi(context))
    tooltips: list[str] = []
    monkeypatch.setattr(imgui, "set_item_tooltip", tooltips.append)
    action = _menu_position(
        monkeypatch, S.GA_READ_VALUES if address == "1" else S.GA_READ_VALUE
    )
    render.frame()
    _touch_long_press(render, touch, address)
    _touch_tap(render, touch, action[0])
    if not reachable:
        assert S.GA_NOT_CONNECTED in tooltips
        connected = True
        reads.pump()
        assert not sent
        return
    if address == "1/2/3":
        assert sent == ["1/2/3"]
        return
    assert not sent
    reads.pump()
    reads.pump()
    assert sent == ["1/2/3"]
    now = 0.1
    reads.pump()
    assert sent == ["1/2/3", "1/3/4"]
    reads.schedule(["1/3/4"])
    connected = False
    reads.pump()
    connected = True
    reads.pump()
    assert sent == ["1/2/3", "1/3/4"]


def test_touch_rename_fits_a_44_pixel_row_without_changing_its_advance(
    project: ProjectService,
    monkeypatch: pytest.MonkeyPatch,
    context: imgui.IO,
    tmp_path: Path,
) -> None:
    from editor_gui import web
    from editor_shell.views_ga.strings import S

    monkeypatch.setattr(web, "touch_used", lambda: True)
    _add_ga(project, "1/2/3", "Light")
    _add_ga(project, "1/2/4", "Blinds")
    render = Render(project, monkeypatch)
    render.use_shell(project, monkeypatch, tmp_path, 400)
    before = render.rects["1/2/4"].start.y
    touch = TouchGestures(ImGuiTouchUi(context))
    rename = _menu_position(monkeypatch, S.GA_TREE_RENAME)
    _touch_long_press(render, touch, "1/2/3")
    assert rename
    inputs: list[tuple[float, float]] = []
    input_text = imgui.input_text

    def record(label: str, value: str, flags: int = 0) -> tuple[bool, str]:
        result = input_text(label, value, flags)
        if label.startswith("##rename_"):
            inputs.append((imgui.get_item_rect_min().y, imgui.get_item_rect_max().y))
        return result

    monkeypatch.setattr(imgui, "input_text", record)
    _touch_tap(render, touch, rename[0])
    assert inputs
    lo, hi = inputs[-1]
    assert hi - lo >= 44.0
    assert lo == render.rects["1/2/3"].start.y
    assert hi == render.rects["1/2/4"].start.y == before


@pytest.mark.parametrize("dialog", ["create", "change", "delete"])
def test_new_dialog_inputs_and_actions_have_touch_height(
    project: ProjectService,
    monkeypatch: pytest.MonkeyPatch,
    context: imgui.IO,
    dialog: str,
) -> None:
    from editor_gui import web

    monkeypatch.setattr(web, "touch_used", lambda: True)
    ga = _add_ga(project, "1/2/3", "Light")
    render = Render(project, monkeypatch)
    render.frame()
    row = render.tree.rows.by_key[("ga", ga)]
    dialogs = render.tree._dialogs  # pyright: ignore[reportPrivateUsage]
    if dialog == "create":
        dialogs.create("address", row.parent)
    elif dialog == "change":
        dialogs.change_address(row)
    else:
        dialogs.delete(row)
    fields: list[float] = []
    buttons: list[float] = []
    input_text, button = imgui.input_text, imgui.button

    def record_input(label: str, value: str, flags: int = 0) -> tuple[bool, str]:
        result = input_text(label, value, flags)
        fields.append(imgui.get_item_rect_size().y)
        return result

    def record_button(label: str, size: imgui.ImVec2 | None = None) -> bool:
        result = button(label, size)
        if "###ga_" in imgui.internal.get_current_window().name:
            buttons.append(imgui.get_item_rect_size().y)
        return result

    monkeypatch.setattr(imgui, "input_text", record_input)
    monkeypatch.setattr(imgui, "button", record_button)
    for _ in range(4):
        render.frame()
    assert (bool(fields) or dialog == "delete") and buttons
    assert min(fields + buttons) >= 44.0


def test_filter_with_matches_has_a_touch_clear_button_beside_new(
    project: ProjectService,
    monkeypatch: pytest.MonkeyPatch,
    context: imgui.IO,
) -> None:
    from editor_gui import web
    from editor_gui.widgets import filter_box

    monkeypatch.setattr(web, "touch_used", lambda: True)
    _add_ga(project, "1/2/3", "Light")
    _add_ga(project, "1/2/4", "Blinds")
    render = Render(project, monkeypatch)
    render.tree.filter = "Light"
    clear: list[imgui.ImVec2] = []
    x_button = filter_box.x_button

    def record(id: str, size: imgui.ImVec2) -> bool:
        clicked = x_button(id, size)
        if id == "##ga_filter_clear":
            assert (size.x, size.y) == (44.0, 44.0)
            clear[:] = [(imgui.get_item_rect_min() + imgui.get_item_rect_max()) * 0.5]
        return clicked

    monkeypatch.setattr(filter_box, "x_button", record)
    render.frame()
    assert "1/2/4" not in render.rects
    assert clear
    _touch_tap(render, TouchGestures(ImGuiTouchUi(context)), clear[0])
    assert "1/2/4" in render.rects
    assert render.tree.filter == ""


def test_slow_frames_between_address_clicks_still_pin(
    project: ProjectService, monkeypatch: pytest.MonkeyPatch, context: imgui.IO
) -> None:
    ga_id = _add_ga(project, "1/2/3", "Kitchen")
    render = Render(project, monkeypatch)
    context.delta_time = 0.07
    render.frame()
    render.point("1/2/3")
    for pin in (False, True):
        context.add_mouse_button_event(0, True)
        render.frame()
        context.add_mouse_button_event(0, False)
        render.frame()
        assert render.host.opens[-1] == ("ga", str(ga_id), "1/2/3 Kitchen", pin)
        for _ in range(4):
            render.frame()


def test_click_outside_breaks_address_double_click(
    project: ProjectService, monkeypatch: pytest.MonkeyPatch, context: imgui.IO
) -> None:
    ga_id = _add_ga(project, "1/2/3", "Kitchen")
    render = Render(project, monkeypatch)
    render.frame()
    point = render.point("1/2/3")
    for x, y in (point, (300, 450), point):
        context.add_mouse_pos_event(x, y)
        render.frame()
        for down in (True, False):
            context.add_mouse_button_event(0, down)
            render.frame()
    assert render.host.opens[-1] == ("ga", str(ga_id), "1/2/3 Kitchen", False)
