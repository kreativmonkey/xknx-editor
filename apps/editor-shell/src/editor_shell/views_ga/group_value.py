"""Paced reads for the native address trees and detail tabs."""

import time
from collections.abc import Callable

from editor_shell.views_ga.strings import S
from imgui_bundle import imgui


def read_menu_item(label: str, connected: bool, available: bool = True) -> bool:
    clicked = imgui.menu_item(label, "", False, connected and available)[0]
    if not connected:
        imgui.set_item_tooltip(S.GA_NOT_CONNECTED)
    return clicked


class GroupValueReads:
    """Pace recursive reads in tree order."""

    def __init__(
        self,
        connected: Callable[[], bool],
        read: Callable[[str], object],
        *,
        gap: float = 0.1,
        clock: Callable[[], float] = time.monotonic,
        project_generation: Callable[[], int] | None = None,
    ) -> None:
        self.connected = connected
        self.read = read
        self._gap = gap
        self._clock = clock
        self._project_generation = project_generation
        self._pending_generation: int | None = None
        self._pending: list[str] = []
        self._next_read_at = 0.0

    def schedule(self, addresses: list[str], *, generation: int | None = None) -> None:
        """Replace pending reads, unless the addresses came from a stale project."""
        if self._project_generation is not None:
            current = self._project_generation()
            if generation is not None and generation != current:
                return
            self._pending_generation = current
        self._pending = addresses
        self._next_read_at = 0.0

    def clear(self) -> None:
        """Discard pending addresses when their project closes."""
        self._pending = []

    def pump(self) -> None:
        """Send one queued read when due and discard reads that no longer apply."""
        if not self._pending:
            return
        if not self.connected():
            self.clear()
            return
        now = self._clock()
        if (
            self._project_generation is not None
            and self._pending_generation != self._project_generation()
        ):
            self.clear()
            return
        if now < self._next_read_at:
            return
        self.read(self._pending.pop(0))
        self._next_read_at = now + self._gap
