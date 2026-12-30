"""Expansion of the shell's Buildings tree, saved per project."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from xknxeditor.app.settings import load_settings, save_settings
from xknxeditor.proj.core.space_rules import CABINET, ROOM

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

    from xknxeditor.app.plugins.project.service_mixins.views import BuildingsView

_KEY = "building_tree_expansion"
_LARGE_PROJECT = 40


def _walk[T](nodes: list[T], children: Callable[[T], list[T]]) -> Iterator[T]:
    for node in nodes:
        yield node
        yield from _walk(children(node), children)


def _mapping(value: object) -> dict[str, object]:
    return cast("dict[str, object]", value) if isinstance(value, dict) else {}


class BuildingExpansion:
    def __init__(self, path: Callable[[], Path | None]) -> None:
        self._get_path = path
        self._path: Path | None = None
        self._view: BuildingsView | None = None
        self._rooms_open: bool | None = None
        self._defaults: dict[str, bool] = {}
        self._choices: dict[str, bool] = {}

    def prepare(self, view: BuildingsView) -> None:
        path = self._get_path()
        if path != self._path:
            self._path = path
            self._view = None
            self._rooms_open = None
            projects = _mapping(load_settings("app").get(_KEY))
            saved = _mapping(projects.get(str(path)))
            rooms = saved.get("rooms_open")
            if isinstance(rooms, bool):
                self._rooms_open = rooms
            self._choices = {
                key: value
                for key, value in _mapping(saved.get("branches")).items()
                if isinstance(value, bool)
            }
        old = self._view
        if (
            old is not None
            and view.spaces is old.spaces
            and view.trades is old.trades
            and view.unassigned is old.unassigned
        ):
            return
        self._view = view
        spaces = list(_walk(view.spaces, lambda item: item.children))
        if self._rooms_open is None and (spaces or view.unassigned):
            devices = len(view.unassigned) + sum(len(space.devices) for space in spaces)
            self._rooms_open = devices <= _LARGE_PROJECT
        self._defaults = {
            "buildings": True,
            "trades": True,
            **{
                f"space:{space.id}": space.space_type not in (ROOM, CABINET)
                or self._rooms_open is not False
                for space in spaces
            },
            **{
                f"trade:{trade.id}": False
                for trade in _walk(view.trades, lambda item: item.children)
            },
            **{
                f"function:{function.id}": False
                for space in spaces
                for function in space.functions
                if function.group_addresses
            },
        }
        if view.unassigned:
            self._defaults["unassigned"] = False

    def opened(self, branch: str) -> bool:
        return self._choices.get(branch, self._defaults.get(branch, False))

    def state(self) -> dict[str, bool]:
        return {key: self.opened(key) for key in self._defaults}

    def set_open(self, opened: bool, branch: str | None = None) -> None:
        if branch is None:
            self._choices = dict.fromkeys(self._defaults, opened)
        elif branch in self._defaults:
            self._choices[branch] = opened
        else:
            raise ValueError(f"No building tree branch {branch!r}")
        if self._path is None:
            return
        data = load_settings("app")
        projects = _mapping(data.get(_KEY)).copy()
        projects[str(self._path)] = {
            "rooms_open": self._rooms_open,
            "branches": self._choices,
        }
        data[_KEY] = projects
        save_settings("app", data)
