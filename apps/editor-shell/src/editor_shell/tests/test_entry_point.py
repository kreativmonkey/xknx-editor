"""The installed interface is available before the GUI runtime is loaded."""

import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

from xknxeditor.app.interfaces import Start


def test_discovery_is_light_and_translates_on_demand() -> None:
    code = """
import sys
from xknxeditor.app.i18n import set_locale
from xknxeditor.app.interfaces import installed
interface = installed()["new"]
assert interface.label() == "New"
set_locale("de")
assert interface.label() == "Neu"
assert not {"imgui_bundle", "editor_gui.classic", "xknxeditor.app.runtime"} & sys.modules.keys()
"""
    subprocess.run([sys.executable, "-I", "-c", code], check=True, timeout=30)


def test_checked_arguments_reach_the_window(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from editor_gui import classic

    from editor_shell import app
    from editor_shell.interface import INTERFACE

    class Started(Exception):
        pass

    class Window:
        configure_layout = Mock()
        tell_start_options = Mock()
        block_bus_writes_this_start = Mock()

        def __init__(self, path: Path) -> None:
            self.path = path

    window = Window(tmp_path)
    factory = Mock(return_value=window)
    monkeypatch.setattr(app, "ShellApp", factory)
    monkeypatch.setattr(classic, "config_dir", lambda: tmp_path)
    monkeypatch.setattr(classic, "others", Mock(side_effect=Started))
    start = Start(
        ["editor", "--no-connect", "--no-bus-writes"], ["warning"], ["unused"]
    )
    with pytest.raises(Started):
        INTERFACE.run(start)
    window.tell_start_options.assert_called_once_with(start.messages)
    assert window.no_connect
    window.block_bus_writes_this_start.assert_called_once_with()


def test_every_language_has_the_shell_catalog() -> None:
    import ast
    import gettext

    from editor_shell import strings
    from xknxeditor.app.languages import TRANSLATED

    source = Path(strings.__file__)
    messages = {
        node.args[0].value
        for path in source.parent.rglob("strings.py")
        for node in ast.walk(ast.parse(path.read_bytes()))
        if isinstance(node, ast.Call)
        and ast.unparse(node.func) in {"_", "_.plural"}
        and isinstance(node.args[0], ast.Constant)
    }
    assert messages
    for language in TRANSLATED:
        catalog = gettext.translation(
            "editor_shell", source.parent / "locales", [language]
        )
        keys = {key[0] if isinstance(key, tuple) else key for key in catalog._catalog}
        assert not messages - keys, language
