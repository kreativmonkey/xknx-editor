"""Discoverable without loading the graphics backend or the project services."""

from xknxeditor.app.interfaces import Interface, Start
from xknxeditor.app.messages import _


def start(arguments: Start) -> None:
    from editor_gui.classic import run_gui

    from editor_shell.app import ShellApp

    run_gui(
        arguments,
        app_factory=ShellApp,
        configure_layout=ShellApp.configure_layout,
        layout_filename="XKNX_Workspaces.ini",
    )


INTERFACE = Interface(name="new", label=lambda: _("New"), start=start)
