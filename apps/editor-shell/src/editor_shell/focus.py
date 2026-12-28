"""The panels the app asks to bring to the front (``take_focus_*``: the Editor after a device was
chosen in another view, the Catalog for "Add → Devices…", …): in the shell, which has no docks,
each opens the panel's tab, or the native view that replaces it, and makes it the active one."""

from __future__ import annotations

from collections.abc import Callable

from editor_shell.host import FocusRequest


class FocusRouter:
    def __init__(self, activate: Callable[[FocusRequest], None]) -> None:
        self._activate = activate

    def route(self, req: FocusRequest) -> None:
        self._activate(req)
