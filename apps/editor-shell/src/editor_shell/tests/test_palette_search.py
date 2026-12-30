"""Search and keyboard input in the shell's command palette."""

from unittest.mock import Mock

import pytest
from editor_gui import web
from imgui_bundle import imgui

from editor_shell.app import ShellApp
from editor_shell.tests.demo import app as app
from editor_shell.tests.support import context as context
from editor_shell.tests.support import data_dir as data_dir


@pytest.mark.usefixtures("context")
@pytest.mark.parametrize(
    ("browser_mac", "modifier", "key", "opens"),
    [
        (False, imgui.Key.mod_ctrl, imgui.Key.k, True),
        (None, imgui.Key.mod_super, imgui.Key.k, True),
        (None, imgui.Key.mod_ctrl, imgui.Key.k, False),
        (True, imgui.Key.mod_ctrl, imgui.Key.k, True),
        (True, imgui.Key.mod_super, imgui.Key.k, False),
        (True, imgui.Key.mod_ctrl, imgui.Key.p, True),
    ],
)
def test_shell_search_shortcuts(
    app: ShellApp,
    monkeypatch: pytest.MonkeyPatch,
    browser_mac: bool | None,
    modifier: imgui.Key,
    key: imgui.Key,
    opens: bool,
) -> None:
    from types import SimpleNamespace

    io = imgui.get_io()
    io.config_mac_osx_behaviors = browser_mac is None
    if browser_mac is not None:
        monkeypatch.setattr(web, "active_hub", SimpleNamespace(client_mac=browser_mac))
    opened = Mock()
    monkeypatch.setattr(app, "_open_palette", opened)
    io.add_key_event(modifier, True)
    io.add_key_event(key, True)
    imgui.new_frame()
    app._handle_shortcuts()  # pyright: ignore[reportPrivateUsage]
    imgui.end_frame()
    assert opened.called is opens


@pytest.mark.usefixtures("context")
def test_palette_finds_project_devices_with_typos(app: ShellApp) -> None:
    from editor_gui.app.palette_search import PaletteItem

    exact = PaletteItem("Tastr E05 Tur", "", lambda: None)
    accent = PaletteItem("Taster E05 Tür", "", lambda: None)
    other = PaletteItem("Taster E06 Tür", "", lambda: None)
    search = app._palette_search  # pyright: ignore[reportPrivateUsage]
    assert search.find("tastr e05 tur", (), [accent, other, exact], 10).rows == [
        exact,
        accent,
    ]
    assert search.find("e05 tuer taster", (), [accent, other], 10).rows == [accent]
