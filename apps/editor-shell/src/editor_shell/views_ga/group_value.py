"""Paced reads for the native address trees and detail tabs."""

import time
from collections.abc import Callable
from concurrent.futures import Future
from threading import Event
from typing import Any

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
        read: Callable[[str], Future[Any] | None],
        *,
        cancel: Callable[[Future[Any]], object] = lambda future: future.cancel(),
        gap: float = 0.1,
        clock: Callable[[], float] = time.monotonic,
        project_generation: Callable[[], int] | None = None,
    ) -> None:
        self.connected = connected
        self.read = read
        self._cancel = cancel
        self._disconnected = Event()
        self._in_flight: Future[Any] | None = None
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
            if self._pending_generation != current:
                self.clear()
            self._pending_generation = current
        if self._disconnected.is_set():
            self.clear()
        self._pending = addresses

    def disconnected(self) -> None:
        # Connection callbacks can run on the bus thread. Cancel on the UI thread.
        self._disconnected.set()

    def clear(self) -> None:
        """Discard pending addresses when their project closes."""
        self._disconnected.clear()
        self._pending = []
        self._next_read_at = 0.0
        future, self._in_flight = self._in_flight, None
        if future is not None and not future.done():
            self._cancel(future)

    def pump(self) -> None:
        """Send one queued read when due and discard reads that no longer apply."""
        if not self._pending and self._in_flight is None:
            return
        if self._disconnected.is_set() or not self.connected():
            self.clear()
            return
        now = self._clock()
        if (
            self._project_generation is not None
            and self._pending_generation != self._project_generation()
        ):
            self.clear()
            return
        if (future := self._in_flight) is not None:
            if not future.done():
                return
            self._in_flight = None
            if future.cancelled():
                self.clear()
                return
            self._next_read_at = now + self._gap
        if not self._pending or now < self._next_read_at:
            return
        self._in_flight = self.read(self._pending.pop(0))
        if self._in_flight is None:
            self._next_read_at = now + self._gap
