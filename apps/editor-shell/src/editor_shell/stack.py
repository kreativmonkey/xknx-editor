"""Persisted panel selection and sizing, shared by both side columns."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from math import isfinite
from typing import ClassVar, Self, cast

MIN_HEIGHT = 120.0
_DEFAULT_HEIGHT = 240.0


@dataclass
class PanelStack:
    min_height: ClassVar[float] = MIN_HEIGHT
    keys: tuple[str, ...]
    panels: tuple[str, ...]
    collapsed: bool = False
    folded: set[str] = field(default_factory=set[str])
    heights: dict[str, float] = field(default_factory=dict[str, float])
    auto_collapsed: bool = False

    @property
    def open_keys(self) -> tuple[str, ...]:
        return () if self.collapsed else self.panels

    def show(self, key: str) -> None:
        self.panels = (key,)
        self.set_collapsed(False)

    def click(self, key: str) -> None:
        if self.open_keys == (key,):
            self.set_collapsed(True)
        else:
            self.show(key)

    def toggle(self) -> None:
        self.set_collapsed(not self.collapsed)

    def set_collapsed(self, collapsed: bool, *, automatic: bool = False) -> None:
        self.collapsed = collapsed
        self.auto_collapsed = collapsed and automatic

    def toggle_extra(self, key: str) -> None:
        if key in self.open_keys:
            self.remove(key)
        elif not self.open_keys:
            self.show(key)
            self.folded.discard(key)
        else:
            self.panels = tuple(k for k in self.keys if k == key or k in self.panels)
            self.folded.discard(key)

    def remove(self, key: str) -> None:
        if self.panels == (key,):
            self.set_collapsed(True)
        else:
            self.panels = tuple(k for k in self.panels if k != key)

    def fold(self, key: str) -> None:
        self.folded.symmetric_difference_update((key,))

    def fit_heights(self, available: float, keys: tuple[str, ...]) -> dict[str, float]:
        """Fit the saved proportions to the available height, with a scrollable minimum."""
        if not keys:
            return {}
        maximum = max(0.0, available - len(keys) * MIN_HEIGHT)
        excess = {
            key: self.heights.get(key, _DEFAULT_HEIGHT) - MIN_HEIGHT for key in keys
        }
        total = sum(excess.values())
        return {
            key: MIN_HEIGHT
            + maximum * (excess[key] / total if total else 1 / len(keys))
            for key in keys
        }

    def resize(
        self, above: str, below: str, height: float, current: Mapping[str, float]
    ) -> None:
        total = current[above] + current[below]
        height = max(MIN_HEIGHT, min(total - MIN_HEIGHT, height))
        self.heights.update(current)
        self.heights.update({above: height, below: total - height})

    def to_json(self) -> dict[str, object]:
        return {
            "panels": list(self.panels),
            "collapsed": self.collapsed,
            "auto_collapsed": self.auto_collapsed,
            "folded": sorted(self.folded),
            "heights": dict(self.heights),
        }

    @classmethod
    def from_json(
        cls,
        raw: object,
        keys: tuple[str, ...],
        default: tuple[str, ...],
        *,
        collapsed: bool = False,
    ) -> Self:
        data = cast(dict[str, object], raw) if isinstance(raw, dict) else {}
        panels, folded = data.get("panels"), data.get("folded")
        heights = data.get("heights")
        stored_heights = (
            cast(dict[str, object], heights) if isinstance(heights, dict) else {}
        )
        collapsed = data["collapsed"] is True if "collapsed" in data else collapsed
        return cls(
            keys,
            tuple(k for k in keys if isinstance(panels, list) and k in panels)
            or default
            or keys[:1],
            collapsed,
            {k for k in keys if isinstance(folded, list) and k in folded},
            {
                k: max(MIN_HEIGHT, float(value))
                for k in keys
                if isinstance(value := stored_heights.get(k), (int, float))
                and isfinite(value)
            },
            auto_collapsed=collapsed and data.get("auto_collapsed") is True,
        )
