"""Exercise the hosted panels with a real project in a private data folder."""

from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path

import pytest
from editor_gui.scripts.generate_catalog import generate_catalog
from editor_gui.scripts.generate_demo import generate_demo
from editor_gui.widgets import icons
from imgui_bundle import imgui

from editor_shell.app import ShellApp
from editor_shell.host import PanelDefinition
from editor_shell.tests.support import click, frame
from editor_shell.tests.support import context as context
from editor_shell.tests.support import data_dir as data_dir
from xknxeditor.app import cache, master_data, settings


@pytest.fixture
def app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[ShellApp]:
    monkeypatch.setattr(settings, "config_dir", lambda: tmp_path)
    monkeypatch.setattr(cache, "cache_dir", lambda: tmp_path / "cache")

    def offline() -> tuple[bytes, str]:
        raise OSError("No master data in the test catalog")

    monkeypatch.setattr(master_data, "_load_bytes", offline)
    # Keep product rendering active, but skip the GPU upload in headless ImGui.
    monkeypatch.setattr(icons, "_texture", lambda *_args: None)
    monkeypatch.setattr(icons, "_cache", {})
    monkeypatch.setattr(icons, "_pictures", {})
    fixture = (
        Path(__file__).resolve().parents[5]
        / "packages/prod/tests/fixtures/gira_2gang_button_interface.knxprod"
    )
    catalog = tmp_path / "catalog.xknxcatalog"
    demo = tmp_path / "demo.xknx"
    generate_catalog(catalog, [fixture])
    generate_demo(demo, catalog)
    app = ShellApp(catalog)
    app.project_service.open(demo)
    assert app.project_service.devices
    app.project_service.selected_device = app.project_service.devices[0]
    try:
        yield app
    finally:
        app.shutdown()


def _wrap_panel(
    app: ShellApp,
    monkeypatch: pytest.MonkeyPatch,
    wrap: Callable[[PanelDefinition], Callable[[], None]],
) -> list[PanelDefinition]:
    panels = [replace(panel, render=wrap(panel)) for panel in app.panels()]
    monkeypatch.setattr(app, "panels", lambda: panels)
    return panels


@pytest.mark.usefixtures("context")
@pytest.mark.parametrize("width", [1280, 400])
def test_every_panel_balances_the_hosted_id_stack(
    app: ShellApp,
    monkeypatch: pytest.MonkeyPatch,
    width: int,
    caplog: pytest.LogCaptureFixture,
) -> None:
    drawn: list[str] = []

    def check(name: str, render: Callable[[], None]) -> None:
        window = imgui.internal.get_current_window()
        assert window.flags & imgui.WindowFlags_.child_window
        ids = tuple(window.id_stack)
        depth = len(imgui.get_current_context().current_window_stack)
        render()
        assert len(imgui.get_current_context().current_window_stack) == depth
        assert imgui.internal.get_current_window().id_ == window.id_
        assert tuple(window.id_stack) == ids
        drawn.append(name)

    panels = _wrap_panel(
        app, monkeypatch, lambda panel: lambda: check(panel.name, panel.render)
    )
    app.shell.set_inspector(visible=False)
    frame(app.shell, width)
    for panel in panels:
        if panel.name == "operations":
            continue
        drawn.clear()
        app.shell.open_panel(panel.name)
        frame(app.shell, width)
        assert drawn == [panel.name]
    drawn.clear()
    app.shell.open("operations")
    frame(app.shell, width)
    assert drawn.count("operations") == 1
    assert "internal error" not in caplog.text


@pytest.mark.usefixtures("context")
@pytest.mark.parametrize("width", [1600, 800, 400])
def test_a_topology_row_selects_the_device_rendered_in_the_editor(
    app: ShellApp, monkeypatch: pytest.MonkeyPatch, width: int
) -> None:
    from editor_gui.plugins.project.ui import topology

    rows = []
    node = topology.tree_node

    def record(label: str, flags: int = 0) -> bool:
        opened = node(label, flags)
        if "##dev" in label:
            low, high = imgui.get_item_rect_min(), imgui.get_item_rect_max()
            rows.append((low.x, low.y, high.x, high.y))
        return opened

    monkeypatch.setattr(topology, "tree_node", record)
    app.project_service.selected_device = None
    shell = app.shell
    frame(shell, width)
    shell.open("devices")
    frame(shell, width)
    frame(shell, width)
    click(shell, rows[-1], width)
    for _ in range(3):
        frame(shell, width)
    device = app.project_service.devices[0]
    assert app.project_service.selected_device is device
    assert shell.tabs.active == f"panel:editor:device:{device.node_id}"
