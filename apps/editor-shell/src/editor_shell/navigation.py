"""The locations visited in the current project, in navigation order."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from editor_shell.host import MonitorAction

Direction = Literal["back", "forward"]
Selection = tuple[str, str]
_LIMIT = 50


@dataclass(frozen=True)
class Location:
    workspace: str
    view: str
    tab: str | None
    selection: Selection | None
    title: str = field(compare=False)
    pinned: bool = field(compare=False)
    stacked: bool = field(compare=False)
    monitor: MonitorAction | None = None
    group: int = 1

    def same_view(self, other: Location) -> bool:
        return (self.workspace, self.view, self.tab, self.group) == (
            other.workspace,
            other.view,
            other.tab,
            other.group,
        ) and (self.monitor is None or self.monitor == other.monitor)


class NavigationHistory:
    def __init__(self) -> None:
        self._entries: list[Location] = []
        self._index = -1

    def record(self, location: Location) -> None:
        if self._index >= 0 and self._entries[self._index] == location:
            self._entries[self._index] = location
            return
        self._entries[self._index + 1 :] = [location]
        self._entries = self._entries[-_LIMIT:]
        self._index = len(self._entries) - 1

    def refresh(self, location: Location) -> None:
        """Track selection within a view before a cross-panel jump can change it."""
        if self._index >= 0 and self._entries[self._index].same_view(location):
            self._entries[self._index] = location

    def _target(
        self, direction: Direction, valid: Callable[[Location], bool]
    ) -> int | None:
        indices = (
            range(self._index - 1, -1, -1)
            if direction == "back"
            else range(self._index + 1, len(self._entries))
        )
        return next((index for index in indices if valid(self._entries[index])), None)

    def can_go(self, direction: Direction, valid: Callable[[Location], bool]) -> bool:
        return self._target(direction, valid) is not None

    def navigate(
        self, direction: Direction, valid: Callable[[Location], bool]
    ) -> Location | None:
        target = self._target(direction, valid)
        if target is None:
            return None
        self._index = target
        return self._entries[target]
