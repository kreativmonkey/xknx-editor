"""Drive native Group Addresses detail tabs through the real shell and project."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from editor_gui import web
from editor_gui.web.touch import ImGuiTouchUi, TouchGestures
from editor_gui.widgets import dpt_select
from editor_gui.widgets.strings import S as WIDGETS
from editor_shell.app import ShellApp as KnxGuiApp
from editor_shell.shell import Shell
from editor_shell.tests.demo import app as app
from editor_shell.tests.demo import linked_demo as linked_demo
from editor_shell.tests.support import (
    Rect,
    center,
    click,
    frame,
    settle_popup,
    tap,
)
from editor_shell.views import group_addresses_view
from editor_shell.widgets.inline_rename import reset
from imgui_bundle import imgui

from xknxeditor.app.device import Device
from xknxeditor.app.dpt_formats import translated_master_names
from xknxeditor.prod import parse_master_xml
from xknxeditor.proj.core.addressing import GroupAddressStyle

_MASTER = b"""<KNX xmlns="http://knx.org/xml/project/23">
  <MasterData Id="MD-1" Version="1" Signature="">
    <DatapointTypes>
      <DatapointType Id="DPT-1" Number="1" Name="1.xxx" SizeInBit="1">
        <DatapointSubtypes>
          <DatapointSubtype Id="DPST-1-1" Number="1" Name="1.001" Text="Switch"/>
        </DatapointSubtypes>
      </DatapointType>
    </DatapointTypes>
    <Languages>
      <Language Identifier="de-DE">
        <TranslationUnit RefId="MD-1">
          <TranslationElement RefId="DPST-1-1">
            <Translation AttributeName="Text" Text="Schalten"/>
          </TranslationElement>
        </TranslationUnit>
      </Language>
    </Languages>
  </MasterData>
</KNX>"""


class Detail:
    def __init__(self, app: KnxGuiApp, monkeypatch: pytest.MonkeyPatch) -> None:
        self.app = app
        self.project = app.project_service
        self.monitor = app._monitor_plugin.service  # pyright: ignore[reportPrivateUsage]
        self.group_reads = app.group_reads  # pyright: ignore[reportPrivateUsage]
        self.shell = app.shell = Shell(
            app,
            natives=(
                group_addresses_view(
                    self.project,
                    lambda _message: None,
                    lambda: translated_master_names(
                        app.connection_service.master, "de-DE"
                    ),
                    group_reads=self.group_reads,
                    latest_value=self.monitor.latest_text,
                ),
            ),
        )
        self.width = 1600
        self.buttons: dict[str, Rect] = {}
        self.rows: dict[str, Rect] = {}
        self.menu_items: dict[str, Rect] = {}
        self.fields: dict[str, Rect] = {}
        self.disabled: set[str] = set()
        self.text: list[str] = []
        self.nav_buttons: dict[str, int] = {}
        button = imgui.button
        input_text = imgui.input_text
        input_text_with_hint = imgui.input_text_with_hint
        input_multiline = imgui.input_text_multiline
        selectable = imgui.selectable
        menu_item = imgui.menu_item

        def rect() -> Rect:
            low, high = imgui.get_item_rect_min(), imgui.get_item_rect_max()
            return low.x, low.y, high.x, high.y

        def draw_button(label: str, size: imgui.ImVec2 | None = None) -> bool:
            result = button(label, size)
            text = label.split("##")[0].split("  ")[-1] or label
            text = " ".join(text.splitlines())
            self.buttons[text] = rect()
            if "###" in label:
                self.buttons[label.partition("###")[2]] = self.buttons[text]
            self.nav_buttons[text] = imgui.get_item_id()
            if imgui.get_item_flags() & imgui.ItemFlags_.disabled:
                self.disabled.add(text)
            return result

        def draw_input(label: str, value: str, flags: int = 0) -> tuple[bool, str]:
            result = input_text(label, value, flags)
            self.fields[label] = rect()
            return result

        def draw_hinted_input(
            label: str, hint: str, value: str, flags: int = 0
        ) -> tuple[bool, str]:
            result = input_text_with_hint(label, hint, value, flags)
            self.fields[label] = rect()
            return result

        def draw_multiline(
            label: str, value: str, size: imgui.ImVec2
        ) -> tuple[bool, str]:
            result = input_multiline(label, value, size)
            self.fields[label] = rect()
            return result

        def draw_selectable(
            label: str, selected: bool, flags: int = 0, size: imgui.ImVec2 | None = None
        ) -> tuple[bool, bool]:
            self.text.append(label)
            result = selectable(label, selected, flags, size or imgui.ImVec2())
            self.rows[label] = rect()
            return result

        def unformatted(value: str) -> None:
            self.text.append(value)
            text_unformatted(value)

        def draw_menu(
            label: str, shortcut: str, selected: bool, enabled: bool = True
        ) -> tuple[bool, bool]:
            result = menu_item(label, shortcut, selected, enabled)
            self.menu_items[label] = rect()
            return result

        def wrapped(value: str) -> None:
            self.text.append(value)
            text_wrapped(value)

        def colored(color: imgui.ImVec4, value: str) -> None:
            self.text.append(value)
            text_colored(color, value)

        def plain(value: str) -> None:
            self.text.append(value)
            text(value)

        text, text_unformatted, text_wrapped, text_colored = (
            imgui.text,
            imgui.text_unformatted,
            imgui.text_wrapped,
            imgui.text_colored,
        )
        monkeypatch.setattr(imgui, "button", draw_button)
        monkeypatch.setattr(imgui, "input_text", draw_input)
        monkeypatch.setattr(imgui, "input_text_with_hint", draw_hinted_input)
        monkeypatch.setattr(imgui, "input_text_multiline", draw_multiline)
        monkeypatch.setattr(imgui, "selectable", draw_selectable)
        monkeypatch.setattr(imgui, "menu_item", draw_menu)
        monkeypatch.setattr(imgui, "text", plain)
        monkeypatch.setattr(imgui, "text_unformatted", unformatted)
        monkeypatch.setattr(imgui, "text_wrapped", wrapped)
        monkeypatch.setattr(imgui, "text_colored", colored)

    def draw(self) -> None:
        self.text.clear()
        self.buttons.clear()
        self.rows.clear()
        self.menu_items.clear()
        self.fields.clear()
        self.disabled.clear()
        self.nav_buttons.clear()
        frame(self.shell, self.width)
        self.app._focus_panels()  # pyright: ignore[reportPrivateUsage]

    def open(self, kind: str, ident: int, *, pin: bool = False) -> str:
        key = f"{kind}:{ident}"
        self.shell.open(key, pin=pin)
        self.draw()
        self.draw()
        return key

    def press(self, label: str) -> None:
        settle_popup(self.draw)
        click(self.shell, self.buttons[label], self.width)
        self.draw()
        self.draw()
        settle_popup(self.draw)

    def rename_child(self, address: str) -> None:
        click(self.shell, self.rows[address], self.width, button=1)
        self.draw()
        click(self.shell, self.menu_items["Rename"], self.width)
        self.draw()
        self.draw()

    def key(self, key: imgui.Key) -> None:
        io = imgui.get_io()
        io.add_key_event(key, True)
        self.draw()
        io.add_key_event(key, False)
        self.draw()

    def type(self, text: str) -> None:
        imgui.get_io().add_input_characters_utf8(text)
        self.draw()

    def add_address(self, address: str, name: str) -> int:
        ga_id = self.project.create_group_address(address, name)
        assert ga_id is not None
        return ga_id


@pytest.fixture
def detail(app: KnxGuiApp, monkeypatch: pytest.MonkeyPatch) -> Iterator[Detail]:
    ctx = imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures
    io.config_flags |= imgui.ConfigFlags_.nav_enable_keyboard
    try:
        yield Detail(app, monkeypatch)
    finally:
        reset()
        imgui.destroy_context(ctx)


def test_address_title_renames_and_promotes_its_preview(detail: Detail) -> None:
    ga = detail.add_address("4/2/3", "Kitchen light")
    key = detail.open("ga", ga)
    assert "Kitchen light" in detail.text
    assert not detail.shell.tabs.tabs[0].pinned
    detail.press("Rename (F2)")
    detail.type("Hall light")
    detail.key(imgui.Key.enter)
    assert "Hall light" in detail.text
    assert detail.shell.tabs.active == key
    assert detail.shell.tabs.tabs[0].pinned
    assert detail.shell.tabs.tabs[0].title == "4/2/3 Hall light"


@pytest.mark.parametrize("before", [False, True])
@pytest.mark.parametrize("kind", ["ga", "garange"])
def test_split_details_keep_their_own_draft_and_focus(
    detail: Detail, kind: str, before: bool
) -> None:
    project = detail.project
    other = detail.add_address("4/2/3", "Kitchen light")
    ga = detail.add_address("4/2/4", "Hall light")
    main = next(
        group for group in project.get_group_range_tree() if group.address == "4"
    )
    detail.open("ga", other, pin=True)
    assert detail.shell.split_group(detail.shell.groups.active, "right", before=before)
    key = detail.open(kind, ga if kind == "ga" else main.id, pin=True)
    assert "Kitchen light" in detail.text
    assert ("Hall light" if kind == "ga" else main.name) in detail.text

    before_edit = project.cursor
    if kind == "ga":
        detail.press("Change")
        assert "##new_group_address" in detail.fields
        detail.type("4/2/5")
        detail.press("Change Address")
        address = project.get_group_address(ga)
        assert address is not None and address.address == "4/2/5"
    else:
        detail.press("+ New Middle Group")
        assert "4/0" in detail.text
        detail.type("Outdoor lights")
        detail.key(imgui.Key.enter)
        assert "Outdoor lights" in detail.text
    assert project.cursor == before_edit + 1
    assert project.undo()
    detail.draw()
    address = project.get_group_address(ga)
    assert address is not None and address.address == "4/2/4"
    assert "Outdoor lights" not in detail.text
    assert detail.shell.tabs.active == key


def test_live_validation_and_address_change_preserve_linked_objects(
    detail: Detail, linked_demo: tuple[list[int], int]
) -> None:
    nodes, ga = linked_demo
    project = detail.project
    detail.app.connection_service.master = parse_master_xml(_MASTER)
    project.set_group_address_dpt(ga, "DPST-1-1")
    detail.add_address("1/0/2", "Occupied")
    key = detail.open("ga", ga)
    assert any("1.001 Schalten" in text for text in detail.text)
    assignments = project.get_assignments_for_ga(ga)
    assert len(assignments) == 2
    detail.press("Change")
    assert "Change Address" in detail.disabled
    detail.type("1/0/2")
    assert "Change Address" in detail.disabled
    assert "The group address is already in use." in detail.text
    detail.press("Cancel")
    detail.press("Change")
    detail.type("1/6/3")
    action = "Create Middle Group 1/6 and Move"
    assert action in detail.buttons and action not in detail.disabled
    detail.press(action)
    assert detail.shell.tabs.active == key
    assert detail.shell.tabs.tabs[0].title == "1/6/3 Demo switch"
    assert "Linked Group Objects (2)" in detail.text
    assert sum(text.count("1/6/3") for text in detail.text) == 1
    assert project.get_assignments_for_ga(ga) == assignments
    first = next(
        link
        for link in project.device_links()
        if link.group_address_id == ga
        if link.device_id == nodes[0]
    )
    detail.press(f"linked_device_{first.com_object_id}")
    assert project.selected_device is not None
    assert project.selected_device.node_id == nodes[0]
    assert detail.shell.tabs.active == f"panel:editor:device:{nodes[0]}"
    detail.shell.navigate("back")
    detail.draw()
    assert detail.shell.tabs.active == key


@pytest.mark.parametrize("width", [1280, 800, 400])
def test_inspector_docks_or_opens_as_a_sheet(
    detail: Detail, monkeypatch: pytest.MonkeyPatch, width: int
) -> None:
    from editor_gui import web

    monkeypatch.setattr(web, "touch_used", lambda: width < 1000)
    detail.width = width
    ga = detail.add_address("5/0/40", "Ceiling light")
    detail.open("ga", ga)
    assert detail.shell.state()["inspector"]["page"] == "group_address"
    if width == 1280:
        assert "Change" not in detail.buttons
        click(detail.shell, detail.shell.rects["right_rail:inspector"], width)
        detail.draw()
        assert "Change" in detail.buttons
        click(detail.shell, detail.shell.rects["right_collapse"], width)
        detail.draw()
        assert "Change" not in detail.buttons
    else:
        assert "Change" not in detail.buttons
        left, top, right, bottom = detail.buttons["Inspector"]
        assert right - left >= 44 and bottom - top >= 44
        detail.press("Inspector")
        sheet = next(
            window
            for window in imgui.get_current_context().windows
            if window.active and window.name == "###xknx_inspector_sheet"
        )
        assert "Change" in detail.buttons
        if width == 400:
            assert sheet.pos.x == 0 and sheet.size.x == width
            detail.press("Back")
        else:
            assert sheet.pos.x > width / 2 and sheet.size.x < width / 2
            detail.press("Close")
        assert "Change" not in detail.buttons


def test_docked_inspector_width_persists_after_drag(detail: Detail) -> None:
    from editor_shell.widgets.splitter import last_rect

    from xknxeditor.app import settings

    detail.open("ga", detail.add_address("1/0/1", "Dimmer"))
    original = detail.shell.right_width
    left, top, right, bottom = last_rect()
    x, y = (left + right) / 2, (top + bottom) / 2
    io = imgui.get_io()
    io.add_mouse_pos_event(x, y)
    detail.draw()
    io.add_mouse_button_event(0, True)
    detail.draw()
    io.add_mouse_pos_event(x - 35, y)
    detail.draw()
    io.add_mouse_button_event(0, False)
    detail.draw()
    width = settings.load_settings("app")["shell_right_width"]
    assert width > original
    assert Shell(detail.app).right_width == width


def test_narrow_inspector_identifies_the_address_and_has_touch_dpt_options(
    detail: Detail,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    detail.app.connection_service.master = parse_master_xml(_MASTER)
    detail.width = 400
    monkeypatch.setattr(web, "_touch", [True])
    detail.open("ga", detail.add_address("1/0/1", "Kitchen light"))
    combo_rects: list[Rect] = []
    original = dpt_select.begin_combo

    def measure(label: str, preview: str) -> bool:
        opened = original(label, preview)
        if not opened:
            low, high = imgui.get_item_rect_min(), imgui.get_item_rect_max()
            combo_rects.append((low.x, low.y, high.x, high.y))
        return opened

    monkeypatch.setattr(dpt_select, "begin_combo", measure)
    detail.press("Inspector")
    assert "Kitchen light" in detail.text
    assert "1/0/1" in detail.text
    click(detail.shell, combo_rects[-1], detail.width)
    detail.draw()
    options = [
        rect
        for label, rect in detail.rows.items()
        if label.endswith("##DPST-1-1") or label == "-"
    ]
    assert len(options) == 2
    assert all(
        right - left >= 44 and bottom - top >= 44
        for left, top, right, bottom in options
    )


def test_inspector_datapoint_type_edit_is_one_undo_step(detail: Detail) -> None:
    ga = detail.add_address("1/0/1", "Switch")
    detail.open("ga", ga)
    before = detail.project.cursor
    click(detail.shell, detail.fields["##inspector_dpt"], detail.width)
    detail.type("1.001")
    detail.press("Change")
    address = detail.project.get_group_address(ga)
    assert address is not None and address.datapoint_type == "DPST-1-1"
    assert detail.project.cursor == before + 1
    assert detail.project.undo()
    address = detail.project.get_group_address(ga)
    assert address is not None and address.datapoint_type is None


def test_quick_create_stays_in_range_and_undo_only_removes_the_row(
    detail: Detail,
) -> None:
    project = detail.project
    ga = detail.add_address("4/2/3", "Kitchen light")
    group = next(
        group for group in project.get_group_range_tree() if group.address == "4"
    )
    middle = group.children[0]
    old_key = detail.open("ga", ga, pin=True)
    key = detail.open("garange", middle.id)
    assert "4/2/0 \u2013 4/2/255" in detail.text
    detail.press("+ New Group Address")
    assert "4/2/0" in detail.text
    detail.type("Discard me")
    detail.key(imgui.Key.escape)
    assert "4/2/0" not in detail.text
    assert len(project.get_group_range_tree()[-1].children[0].group_addresses) == 1
    detail.press("+ New Group Address")
    detail.type("Stair light")
    detail.key(imgui.Key.enter)
    assert "Stair light" in detail.text
    assert "4/2/0" in detail.text
    assert detail.shell.tabs.active == key
    assert (
        imgui.get_current_context().nav_id == detail.nav_buttons["+ New Group Address"]
    )
    assert project.undo()
    detail.draw()
    assert "Stair light" not in detail.text
    assert [tab.key for tab in detail.shell.tabs.tabs] == [old_key, key]


def test_main_group_quick_create_opens_child_and_delete_closes_its_tab(
    detail: Detail,
) -> None:
    project = detail.project
    ga = detail.add_address("4/2/3", "Kitchen light")
    group = next(
        group for group in project.get_group_range_tree() if group.address == "4"
    )
    main_key = detail.open("garange", group.id, pin=True)
    detail.press("+ New Middle Group")
    assert "4/0" in detail.text
    detail.key(imgui.Key.enter)
    middle, existing = project.get_group_range_tree()[-1].children
    assert middle.name == "New middle group"
    assert detail.shell.tabs.active == main_key
    detail.press("")
    assert detail.shell.tabs.active == f"garange:{existing.id}"
    assert not detail.shell.tabs.tabs[-1].pinned
    detail.shell.tabs.pin(f"garange:{existing.id}")
    detail.press("")
    assert detail.shell.tabs.active == f"ga:{ga}"
    detail.shell.activate(f"garange:{existing.id}")
    detail.draw()
    detail.press("Delete…")
    assert "1 group address" in detail.text
    detail.press("Delete")
    assert [tab.key for tab in detail.shell.tabs.tabs] == [main_key]
    assert project.get_group_address(ga) is None
    assert project.undo()
    detail.draw()
    assert project.get_group_address(ga) is not None
    assert [tab.key for tab in detail.shell.tabs.tabs] == [main_key]


def test_full_range_explains_disabled_quick_create_on_touch(
    detail: Detail, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(web, "touch_used", lambda: True)
    detail.width = 400
    project = detail.project
    project.new(tmp_path / "full.xknx", group_address_style=GroupAddressStyle.FREE)
    span = project.create_free_group_range(None, "One address", 10, 10)
    assert span is not None
    assert project.create_group_address_in(span, 10, "Occupied") is not None
    detail.open("garange", span)
    assert "+ New Group Address" in detail.disabled
    assert "All group addresses in this range are in use." in detail.text
    assert "Occupied" in detail.text
    _x, y, _right, bottom = detail.buttons["Delete…"]
    assert bottom - y >= 44


def test_undo_removes_a_native_address_tab(detail: Detail) -> None:
    ga = detail.add_address("4/2/3", "Temporary")
    key = detail.open("ga", ga, pin=True)
    assert detail.shell.tabs.active == key
    assert detail.project.undo()
    detail.draw()
    assert detail.shell.tabs.active is None
    assert not detail.shell.tabs.tabs


@pytest.mark.parametrize("enter", [imgui.Key.enter, imgui.Key.keypad_enter])
def test_keyboard_delete_opens_with_cancel_focused_and_requires_confirmation(
    detail: Detail, enter: imgui.Key
) -> None:
    ga = detail.add_address("4/2/3", "Kitchen light")
    group = detail.project.get_group_range_tree()[-1].children[0]
    key = detail.open("garange", group.id, pin=True)
    left, top, _, bottom = detail.buttons["Delete…"]
    click(detail.shell, (left - 100, top, left - 100, bottom), detail.width)
    detail.key(imgui.Key.tab)
    assert imgui.get_current_context().nav_id == detail.nav_buttons["Delete…"]
    io = imgui.get_io()
    io.add_key_event(enter, True)
    for _ in range(30):
        detail.draw()
    io.add_key_event(enter, False)
    detail.draw()

    assert detail.project.get_group_address(ga) is not None
    assert detail.shell.tabs.active == key
    assert imgui.get_current_context().nav_id == detail.nav_buttons["Cancel"]
    assert "Delete" in detail.buttons
    io.add_key_event(imgui.Key.mod_shift, True)
    detail.key(imgui.Key.tab)
    io.add_key_event(imgui.Key.mod_shift, False)
    assert imgui.get_current_context().nav_id == detail.nav_buttons["Delete"]
    detail.key(enter)
    assert detail.project.get_group_address(ga) is None
    assert detail.shell.tabs.active is None


def test_free_range_delete_explains_the_whole_cascade(
    detail: Detail,
    tmp_path: Path,
) -> None:
    project = detail.project
    project.new(tmp_path / "cascade.xknx", group_address_style=GroupAddressStyle.FREE)
    parent = project.create_free_group_range(None, "Parent", 100, 199)
    assert parent is not None
    child = project.create_free_group_range(parent, "Child", 110, 150)
    assert child is not None
    grandchild = project.create_free_group_range(child, "Grandchild", 120, 130)
    assert grandchild is not None
    addresses = [
        project.create_group_address_in(range_id, raw, f"Address {raw}")
        for range_id, raw in ((parent, 100), (child, 110), (grandchild, 120))
    ]
    assert all(address is not None for address in addresses)
    detail.open("garange", parent)
    assert "2 group ranges · 3 group addresses" in detail.text
    detail.press("Delete…")
    assert (
        "This deletes the group, all groups and addresses it contains, and their links."
        in detail.text
    )
    assert "0 group object links" in detail.text
    detail.press("Delete")
    assert project.get_group_range_tree() == []
    assert project.group_addresses == []


@pytest.mark.parametrize("width", [200, 400])
@pytest.mark.parametrize("draft", [True, False], ids=["new", "existing"])
def test_touch_child_name_editor_has_room_to_type(
    detail: Detail, monkeypatch: pytest.MonkeyPatch, width: int, draft: bool
) -> None:
    monkeypatch.setattr(web, "touch_used", lambda: True)
    detail.width = width
    detail.add_address("4/2/3", "Kitchen light")
    group = detail.project.get_group_range_tree()[-1].children[0]
    key = detail.open("garange", group.id)
    if draft:
        detail.press("+ New Group Address")
    else:
        detail.rename_child("4/2/3")
    ((left, top, right, bottom),) = detail.fields.values()
    assert right - left >= 128
    assert bottom - top >= 44
    assert 0 <= left < right <= width
    detail.type("Stair light")
    detail.key(imgui.Key.enter)
    assert any(ga.name == "Stair light" for ga in detail.project.group_addresses)
    assert detail.shell.tabs.active == key


def test_touch_link_detail_reveals_hidden_object_name_dpt_and_flags(
    detail: Detail, linked_demo: tuple[list[int], int], monkeypatch: pytest.MonkeyPatch
) -> None:
    detail.width = 400
    monkeypatch.setattr(web, "touch_used", lambda: True)
    nodes, ga = linked_demo
    project = detail.project
    device = project.find_device_by_node_id(nodes[0])
    assert device is not None
    first = next(
        link
        for link in project.device_links()
        if link.group_address_id == ga
        if link.device_id == nodes[0]
    )
    obj = next(obj for obj in device.com_objects if obj.db_id == first.com_object_id)
    obj.name = "Long name of an inactive group object that is clipped in the table"
    obj.function_text = ""
    monkeypatch.setattr(Device, "get_visible_com_objects", lambda _device: [])
    key = detail.open("ga", ga)
    touch = TouchGestures(ImGuiTouchUi(imgui.get_io()))
    tap(
        detail.shell,
        touch,
        detail.buttons[f"linked_object_{first.com_object_id}"],
        detail.width,
    )
    detail.draw()
    assert f"#{obj.number} {obj.name}" in detail.text
    assert any("Kitchen switch" in text for text in detail.text)
    assert "Data Type" in detail.text
    assert any(text.startswith("1.001") for text in detail.text)
    assert "Flags" in detail.text
    for label in ("Communication", "Read", "Write", "Transmit", "Update"):
        assert any(text.startswith(label) for text in detail.text)
    detail.press("Close")
    assert detail.shell.tabs.active == key
    middle = detail.project.get_group_range_tree()[0].children[0]
    detail.open("garange", middle.id)
    detail.press("Delete…")
    assert "2 group object links" in detail.text


@pytest.mark.parametrize("draft", [True, False], ids=["new", "existing"])
@pytest.mark.parametrize(("before", "after"), [(480, 400), (400, 480)])
def test_child_name_edit_survives_the_breakpoint_and_commits_once(
    detail: Detail,
    monkeypatch: pytest.MonkeyPatch,
    draft: bool,
    before: int,
    after: int,
) -> None:
    monkeypatch.setattr(web, "touch_used", lambda: True)
    detail.width = before
    ga = detail.add_address("4/2/3", "Kitchen light")
    group = detail.project.get_group_range_tree()[-1].children[0]
    key = detail.open("garange", group.id)
    baseline = [(row.id, row.name) for row in detail.project.group_addresses]
    if draft:
        detail.press("+ New Group Address")
    else:
        detail.rename_child("4/2/3")
    detail.type("First input")
    context = imgui.get_current_context()
    active = context.active_id
    assert active
    detail.width = after
    detail.draw()
    detail.draw()
    assert [(row.id, row.name) for row in detail.project.group_addresses] == baseline
    assert detail.fields and context.active_id == active
    detail.type(" Second input")
    detail.key(imgui.Key.enter)
    addresses = {row.id: row.name for row in detail.project.group_addresses}
    if draft:
        assert addresses.pop(ga) == "Kitchen light"
        assert list(addresses.values()) == ["First input Second input"]
    else:
        assert addresses == {ga: "First input Second input"}
    assert detail.shell.tabs.active == key
    assert detail.project.undo()
    detail.draw()
    assert [(row.id, row.name) for row in detail.project.group_addresses] == baseline


def test_link_actions_draw_hashes_as_literal_text(
    detail: Detail, linked_demo: tuple[list[int], int], monkeypatch: pytest.MonkeyPatch
) -> None:
    nodes, ga = linked_demo
    names = ["## Channel 4", "Bus ## Input"]
    links = {
        link.device_id: link
        for link in detail.project.device_links()
        if link.group_address_id == ga
    }
    numbered_names = {}
    for node, name in zip(nodes, names, strict=True):
        device = detail.project.find_device_by_node_id(node)
        assert device is not None
        obj = next(
            obj for obj in device.com_objects if obj.db_id == links[node].com_object_id
        )
        obj.name = name
        obj.function_text = ""
        device.name = name
        numbered_names[node] = f"#{obj.number} {name}"
    labels: list[str] = []
    add_text = imgui.ImDrawList.add_text

    def record(draw: imgui.ImDrawList, *args: Any, **kwargs: Any) -> None:
        labels.extend(arg for arg in args if isinstance(arg, str))
        add_text(draw, *args, **kwargs)

    monkeypatch.setattr(imgui.ImDrawList, "add_text", record)
    tips: list[str] = []
    monkeypatch.setattr(imgui, "set_tooltip", tips.append)
    monkeypatch.setattr(web, "touch_used", lambda: False)
    detail.shell.open("groupAddresses")
    detail.open("ga", ga)
    imgui.get_io().add_mouse_pos_event(*center(detail.rows[f"##ga_{ga}"]))
    detail.draw()
    assert any(all(f"  —  {name}" in tip for name in names) for tip in tips)
    for node, name in zip(nodes, names, strict=True):
        assert numbered_names[node] in labels
        assert any(label.endswith(f"  {name}") for label in labels)
    for node in nodes:
        detail.press(f"linked_object_{links[node].com_object_id}")
        assert numbered_names[node] in detail.text
        sending = WIDGETS.GA_SENDING if links[node].is_sending else WIDGETS.GA_RECEIVING
        assert sending in detail.text
        detail.press("Close")
    child_name = (
        "## Channel 4 A Group Address With a Deliberately Long Name for This Table"
    )
    detail.project.rename_group_address(ga, child_name)
    detail.width = 400
    middle = detail.project.get_group_range_tree()[0].children[0]
    detail.open("garange", middle.id)
    assert any(
        label.startswith("## Channel 4") and label.endswith("…")
        for label in detail.text
    )
    detail.press("")
    assert child_name in detail.text


@pytest.mark.parametrize("draft", [False, True])
def test_loading_preserves_detail_rename(detail: Detail, draft: bool) -> None:
    from editor_mcp.tests.server_support import _hold_project_lock

    ga = detail.add_address("4/2/3", "Kitchen light")
    if draft:
        group = detail.project.get_group_range_tree()[-1].children[0]
        detail.open("garange", group.id)
        detail.press("+ New Group Address")
    else:
        detail.open("ga", ga)
        detail.press("Rename (F2)")
    detail.type("Hall")
    with _hold_project_lock(detail.app._mcp._context()):
        detail.draw()
        detail.draw()
    for _ in range(3):
        detail.draw()
    detail.type(" light")
    detail.key(imgui.Key.enter)
    assert any(
        address.name == "Hall light" for address in detail.project.group_addresses
    )


@pytest.mark.parametrize("address", [True, False])
def test_loading_resumes_inspector_field(detail: Detail, address: bool) -> None:
    from editor_mcp.tests.server_support import _hold_project_lock

    ga = detail.add_address("4/2/3", "Kitchen light")
    group = detail.project.get_group_range_tree()[-1].children[0]
    if address:
        detail.open("ga", ga)
        detail.press("Change")
        detail.type("4/2/")
    else:
        detail.open("garange", group.id)
        click(detail.shell, detail.fields["##range_description"], detail.width)
        detail.draw()
        detail.type("Floor ")
    with _hold_project_lock(detail.app._mcp._context()):
        detail.draw()
        detail.draw()
    for _ in range(3):
        detail.draw()
    detail.type("5")
    if address:
        detail.press("Change Address")
        changed = detail.project.get_group_address(ga)
        assert changed is not None and changed.address == "4/2/5"
    else:
        detail.press("Rename (F2)")
        assert (
            detail.project.get_group_range_tree()[-1].children[0].description
            == "Floor 5"
        )


def test_link_and_unlink_from_an_address(
    detail: Detail, linked_demo: tuple[list[int], int]
) -> None:
    nodes, ga = linked_demo
    project = detail.project
    device = project.find_device_by_node_id(nodes[0])
    assert device is not None
    existing = {link.com_object_id for link in project.get_assignments_for_ga(ga)}
    obj = next(
        co
        for co in device.get_visible_com_objects()
        if co.db_id is not None and co.db_id not in existing
    )
    detail.open("ga", ga)
    cursor = project.cursor
    detail.press("Link Object…")
    detail.press(f"pick_object_{obj.db_id}")
    detail.press("Link Object")
    assert project.cursor == cursor + 1
    assert {link.com_object_id for link in project.get_assignments_for_ga(ga)} == (
        existing | {obj.db_id}
    )

    click(
        detail.shell,
        detail.buttons[f"linked_object_{obj.db_id}"],
        detail.width,
        button=1,
    )
    detail.draw()
    click(detail.shell, detail.menu_items["Unlink"], detail.width)
    detail.draw()
    assert project.cursor == cursor + 2
    assert {
        link.com_object_id for link in project.get_assignments_for_ga(ga)
    } == existing
    assert project.undo()
    detail.draw()
    detail.press(f"##unlink_{obj.db_id}")
    assert {
        link.com_object_id for link in project.get_assignments_for_ga(ga)
    } == existing


def test_frozen_link_header_cannot_open_an_unlink_menu(
    detail: Detail, linked_demo: tuple[list[int], int]
) -> None:
    _, ga = linked_demo
    project = detail.project
    linked = {link.com_object_id for link in project.get_assignments_for_ga(ga)}
    for device in project.devices:
        for obj in device.get_visible_com_objects():
            if obj.db_id is not None and obj.db_id not in linked:
                assert project.link_com_object_to_ga(obj.db_id, ga)
    detail.open("ga", ga, pin=True)
    for _ in range(3):
        frame(detail.shell, detail.width, 370)
    x, y = center(
        next(
            rect for key, rect in detail.buttons.items() if key.startswith("##unlink_")
        )
    )
    x += 130
    io = imgui.get_io()
    io.add_mouse_pos_event(x, y)
    frame(detail.shell, detail.width, 370)
    io.add_mouse_wheel_event(0, -1)
    for _ in range(4):
        frame(detail.shell, detail.width, 370)
    detail.menu_items.clear()
    click(detail.shell, (x, y - 26, x, y - 26), detail.width, button=1, height=370)
    frame(detail.shell, detail.width, 370)
    assert "Size Column to Fit" in detail.menu_items
    assert "Unlink" not in detail.menu_items


def test_link_menu_cannot_retarget_when_another_address_opens(
    detail: Detail, linked_demo: tuple[list[int], int]
) -> None:
    _, first = linked_demo
    project = detail.project
    second = detail.add_address("2/2/2", "Second target")
    obj = project.get_assignments_for_ga(first)[0].com_object_id
    assert project.link_com_object_to_ga(obj, second)
    detail.open("ga", first, pin=True)
    click(detail.shell, detail.buttons[f"##unlink_{obj}"], detail.width, button=1)
    detail.draw()
    assert "Unlink" in detail.menu_items
    detail.open("ga", second, pin=True)
    if "Unlink" in detail.menu_items:
        click(detail.shell, detail.menu_items["Unlink"], detail.width)
    assert project.get_assignments_for_ga(second)
    assert "Unlink" not in detail.menu_items


@pytest.mark.parametrize("modal", [False, True])
def test_link_actions_cannot_unlink_a_replacement_assignment(
    detail: Detail, linked_demo: tuple[list[int], int], modal: bool
) -> None:
    _, ga = linked_demo
    project = detail.project
    original = project.get_assignments_for_ga(ga)[0]
    detail.open("ga", ga)
    if modal:
        detail.press(f"linked_object_{original.com_object_id}")
        assert "Unlink" in detail.buttons
        stale = detail.buttons["Unlink"]
    else:
        click(
            detail.shell,
            detail.buttons[f"##unlink_{original.com_object_id}"],
            detail.width,
            button=1,
        )
        detail.draw()
        stale = detail.menu_items["Unlink"]

    project.unlink_com_object_from_ga(original.id)
    replacement = project.link_com_object_to_ga(original.com_object_id, ga)
    assert replacement is not None and replacement != original.id
    detail.draw()
    assert "Unlink" not in (detail.buttons if modal else detail.menu_items)
    click(detail.shell, stale, detail.width)
    assert replacement in {link.id for link in project.get_assignments_for_ga(ga)}


def test_picker_distinguishes_and_filters_objects_by_number(
    detail: Detail, linked_demo: tuple[list[int], int], monkeypatch: pytest.MonkeyPatch
) -> None:
    from editor_shell.views_ga import link_picker

    nodes, ga = linked_demo
    project = detail.project
    device = project.find_device_by_node_id(nodes[0])
    assert device is not None
    linked = {link.com_object_id for link in project.get_assignments_for_ga(ga)}
    first, second = [
        co
        for co in device.get_visible_com_objects()
        if co.db_id is not None and co.db_id not in linked
    ][:2]
    first.name = second.name = "Same switch"
    first.function_text = second.function_text = ""
    first.dpt = second.dpt
    labels: dict[str, str] = {}
    button = link_picker.literal_text_button

    def record(id: str, label: str, size: imgui.ImVec2) -> bool:
        labels[id] = label
        return button(id, label, size)

    monkeypatch.setattr(link_picker, "literal_text_button", record)
    detail.open("ga", ga)
    detail.press("Link Object…")
    first_id, second_id = f"pick_object_{first.db_id}", f"pick_object_{second.db_id}"
    assert labels[first_id].startswith(f"#{first.number} ")
    assert labels[second_id].startswith(f"#{second.number} ")
    field = detail.fields["##link_object_filter"]
    click(detail.shell, field, detail.width)
    labels.clear()
    detail.type(f"#{second.number} same switch")
    assert second_id in labels and first_id not in labels


def test_linked_objects_resolve_only_visible_rows(
    detail: Detail, linked_demo: tuple[list[int], int], monkeypatch: pytest.MonkeyPatch
) -> None:
    from dataclasses import replace

    from editor_shell.views_ga import detail as view

    from xknxeditor.app.device import ComObject
    from xknxeditor.app.plugins.project.service import ProjectService
    from xknxeditor.proj.core.service import DeviceLinkInfo

    _, ga = linked_demo
    example = next(
        link for link in detail.project.device_links() if link.group_address_id == ga
    )
    links = [replace(example, com_object_id=index) for index in range(1, 241)]
    monkeypatch.setattr(detail.project, "device_links", lambda: links)
    calls = 0
    resolve = view.link_target

    def count(
        project: ProjectService, link: DeviceLinkInfo
    ) -> tuple[Device | None, ComObject | None]:
        nonlocal calls
        calls += 1
        return resolve(project, link)

    monkeypatch.setattr(view, "link_target", count)
    detail.open("ga", ga)
    for _ in range(3):
        frame(detail.shell, detail.width, 380)
    calls = 0
    frame(detail.shell, detail.width, 380)
    assert 0 < calls < 25


def test_linked_object_column_fits_an_object_below_the_viewport(
    detail: Detail, linked_demo: tuple[list[int], int], monkeypatch: pytest.MonkeyPatch
) -> None:
    from editor_shell.views_ga import detail as view

    _, ga = linked_demo
    project = detail.project
    linked = {link.com_object_id for link in project.get_assignments_for_ga(ga)}
    for device in project.devices:
        for obj in device.get_visible_com_objects():
            if obj.db_id is not None and obj.db_id not in linked:
                assert project.link_com_object_to_ga(obj.db_id, ga)
    last = next(
        link for link in reversed(project.device_links()) if link.group_address_id == ga
    )
    device = project.find_device_by_node_id(last.device_id)
    assert device is not None
    obj = next(co for co in device.com_objects if co.db_id == last.com_object_id)
    obj.name = (
        "Long group object name used to measure a linked row outside the viewport"
    )
    obj.function_text = ""

    header: Rect = (0, 0, 0, 0)
    draw_headers = view.data_table_headers

    def capture_header() -> None:
        nonlocal header
        draw_headers()
        table = imgui.internal.get_current_table()
        if (
            table.columns_count == 5
            and imgui.internal.table_get_column_name(table, 2) == "Object"
        ):
            area = imgui.internal.table_get_cell_bg_rect(table, 2)
            header = (*area.min, *area.max)

    monkeypatch.setattr(view, "data_table_headers", capture_header)
    detail.shell.open(f"ga:{ga}")
    for _ in range(4):
        frame(detail.shell, detail.width, 370)
    assert f"linked_object_{obj.db_id}" not in detail.buttons
    before = header[2] - header[0]
    click(detail.shell, header, detail.width, button=1, height=370)
    frame(detail.shell, detail.width, 370)
    click(
        detail.shell, detail.menu_items["Size Column to Fit"], detail.width, height=370
    )
    for _ in range(4):
        frame(detail.shell, detail.width, 370)
    assert header[2] - header[0] > before + 50


def test_device_width_is_remeasured_when_label_order_changes(
    detail: Detail, linked_demo: tuple[list[int], int]
) -> None:
    from editor_gui.widgets.device_rows import DeviceLabels
    from editor_shell.views_ga.detail import GroupAddressDetail
    from editor_shell.views_ga.link_drop import LinkDrop

    nodes, ga = linked_demo
    project = detail.project
    device = project.find_device_by_node_id(nodes[0])
    assert device is not None
    device.product_name = device.description = "Switch"
    device.name = "Long device name for checking the linked column widths"
    links = [
        link
        for link in project.device_links()
        if link.group_address_id == ga and link.device_id == nodes[0]
    ]
    assert len(links) == 1
    labels = DeviceLabels(shell=True)
    view = GroupAddressDetail(
        project,
        lambda _kind, _parent: "",
        lambda _text: None,
        dict,
        link_drop=LinkDrop(project, None, None),
        device_labels=labels,
    )
    revision = project.revision
    imgui.get_io().display_size = imgui.ImVec2(800, 600)
    imgui.new_frame()
    imgui.begin("Linked objects")
    try:
        before = view._linked_column_widths(links, {}, wide=False)[0]  # pyright: ignore[reportPrivateUsage]
        labels.set_order("name_first")
        after = view._linked_column_widths(links, {}, wide=False)[0]  # pyright: ignore[reportPrivateUsage]
        assert project.revision == revision
        assert after > before
    finally:
        imgui.end()
        imgui.end_frame()
