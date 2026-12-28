"""The editor area's split tree and globally unique tabs within a workspace."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any, Literal, cast

from editor_shell.widgets.editor_tabs import EditorTabs, Tab

Direction = Literal["down", "right"]
LIMIT = 4


@dataclass
class Group:
    id: int
    strip: EditorTabs = field(default_factory=EditorTabs)


@dataclass
class Split:
    id: int
    first: Group | Split
    second: Group | Split
    direction: Direction
    ratio: float = 0.5


def _leaves(node: Group | Split) -> Iterator[Group]:
    if isinstance(node, Group):
        yield node
    else:
        yield from _leaves(node.first)
        yield from _leaves(node.second)


def _splits(node: Group | Split) -> Iterator[Split]:
    if isinstance(node, Split):
        yield node
        yield from _splits(node.first)
        yield from _splits(node.second)


def _replace(
    node: Group | Split, group: Group, replacement: Group | Split | None
) -> Group | Split | None:
    if isinstance(node, Group):
        return replacement if node is group else node
    first = _replace(node.first, group, replacement)
    second = _replace(node.second, group, replacement)
    if first is None or second is None:
        return first or second
    node.first, node.second = first, second
    return node


@dataclass
class GroupLayout:
    root: Group | Split = field(default_factory=lambda: Group(1))
    active: int = 1
    _serial: int = 1
    _recent: list[int] = field(default_factory=lambda: [])
    _changed: bool = field(default=False, init=False, repr=False, compare=False)

    @property
    def dirty(self) -> bool:
        return self._changed or any(g.strip.dirty for g in _leaves(self.root))

    def mark_saved(self) -> None:
        self._changed = False
        for group in _leaves(self.root):
            group.strip.dirty = False

    def recent_groups(self) -> list[Group]:
        """Current group first, followed by most recently focused groups."""
        groups = {group.id: group for group in _leaves(self.root)}
        ids = dict.fromkeys((self.active, *self._recent, *groups))
        return [groups[id] for id in ids if id in groups]

    def leaves(self) -> list[Group]:
        return list(_leaves(self.root))

    def group(self, group_id: int) -> Group:
        group = next((g for g in self.leaves() if g.id == group_id), None)
        if group is None:
            raise ValueError(f"no editor group {group_id}")
        return group

    def owner(self, key: str) -> int | None:
        return next(
            (g.id for g in self.leaves() if any(t.key == key for t in g.strip.tabs)),
            None,
        )

    def activate(self, group_id: int) -> None:
        self.group(group_id)
        if self.active != group_id:
            self._recent = [self.active, *(id for id in self._recent if id != group_id)]
            self.active = group_id
            self._changed = True

    def open(self, key: str, title: str, *, pin: bool) -> None:
        owner = self.owner(key)
        if owner is not None and owner != self.active:
            self.activate(owner)
            self.group(owner).strip.flash(key)
        self.group(self.active).strip.open(key, title, pin=pin)

    def validate_split(
        self, group_id: int, key: str | None
    ) -> tuple[Group, int | None]:
        group = self.group(group_id)
        if len(self.leaves()) >= LIMIT:
            raise ValueError("at most four editor groups")
        source = self.owner(key) if key is not None else None
        if key is not None and source is None:
            raise ValueError(f"no tab {key!r}")
        return group, source

    def split(
        self,
        group_id: int,
        direction: Direction,
        key: str | None = None,
        *,
        before: bool = False,
    ) -> int:
        """Split the target, optionally placing an existing tab in the new pane."""
        group, source = self.validate_split(group_id, key)
        created = Group(self._serial + 1)
        self._serial += 2
        self._changed = True
        sole = source == group_id and len(group.strip.tabs) == 1
        first, second = (created, group) if before != sole else (group, created)
        branch = Split(self._serial, first, second, direction)
        self.root = cast(Group | Split, _replace(self.root, group, branch))
        dest = group.id if sole else created.id
        if key is not None and not sole:
            self.move_tab(key, dest, 0)
        else:
            self.activate(dest)
        return dest

    def move_tab(self, key: str, group_id: int, index: int) -> None:
        dest = self.group(group_id).strip
        owner = self.owner(key)
        if owner is None:
            raise ValueError(f"no tab {key!r}")
        source = self.group(owner).strip
        if source is dest:
            dest.move(key, index)
            return
        tab = next(t for t in source.tabs if t.key == key)
        source.close(key)
        self._insert(dest, tab, index)
        self.activate(group_id)
        if not source.tabs:
            self.close_group(owner)

    @staticmethod
    def _insert(dest: EditorTabs, tab: Tab, index: int) -> None:
        if any(not t.pinned for t in dest.tabs):
            tab.pinned = True
        dest.tabs.insert(max(0, min(index, len(dest.tabs))), tab)
        dest.dirty = True
        dest.activate(tab.key)

    def close_tab(self, key: str) -> None:
        owner = self.owner(key)
        if owner is None:
            raise ValueError(f"no tab {key!r}")
        strip = self.group(owner).strip
        strip.close(key)
        if not strip.tabs:
            self.close_group(owner)

    def close_group(self, group_id: int) -> None:
        """Collapse the split, moving any remaining tabs to the adjacent group."""
        group = self.group(group_id)
        leaves = self.leaves()
        if len(leaves) == 1:
            return
        index = leaves.index(group)
        neighbour = leaves[index + 1 if index + 1 < len(leaves) else index - 1]
        previous = neighbour.strip.active
        for tab in group.strip.tabs:
            self._insert(neighbour.strip, tab, len(neighbour.strip.tabs))
        active = group.strip.active if self.active == group_id else previous
        if active is not None:
            neighbour.strip.activate(active)
        self.root = cast(Group | Split, _replace(self.root, group, None))
        if self.active == group_id:
            self.activate(neighbour.id)
        self._recent = [id for id in self._recent if id != group_id]
        self._changed = True

    def resize(self, split_id: int, ratio: float) -> None:
        if not 0 < ratio < 1:
            raise ValueError("split ratio must be between 0 and 1")
        node = next((node for node in _splits(self.root) if node.id == split_id), None)
        if node is None:
            raise ValueError(f"no editor split {split_id}")
        if node.ratio != ratio:
            node.ratio = ratio
            self._changed = True

    def to_json(self) -> dict[str, Any]:
        def encode(node: Group | Split) -> dict[str, Any]:
            if isinstance(node, Group):
                return {
                    "id": node.id,
                    "tabs": [
                        {"key": t.key, "title": t.title, "pinned": t.pinned}
                        for t in node.strip.tabs
                    ],
                    "active_tab": node.strip.active,
                }
            return {
                "id": node.id,
                "direction": node.direction,
                "ratio": node.ratio,
                "children": [encode(node.first), encode(node.second)],
            }

        return {
            "root": encode(self.root),
            "active": self.active,
            "serial": self._serial,
            "recent": self._recent.copy(),
        }

    @classmethod
    def from_json(
        cls,
        raw: object,
        title: Callable[[str, str], str | None] = lambda _key, saved: saved,
    ) -> GroupLayout:
        """Restore a layout, ignoring duplicates, missing tabs and invalid JSON entries."""
        if not isinstance(raw, dict):
            return cls()
        data = cast(dict[str, Any], raw)
        ids: set[int] = set()
        keys: set[str] = set()
        count = 0

        def decode(value: object, depth: int) -> Group | Split | None:
            nonlocal count
            if not isinstance(value, dict) or depth >= LIMIT or count >= LIMIT:
                return None
            node = cast(dict[str, Any], value)
            id = node.get("id")
            if type(id) is not int or id < 1 or id in ids:
                return None
            ids.add(id)
            raw_children = node.get("children")
            children = (
                cast(list[object], raw_children)
                if isinstance(raw_children, list)
                else []
            )
            if len(children) == 2:
                direction = node.get("direction")
                if direction not in ("down", "right"):
                    return None
                first, second = (decode(child, depth + 1) for child in children)
                if first is None or second is None:
                    return first or second
                raw_ratio = node.get("ratio")
                ratio = (
                    float(raw_ratio)
                    if isinstance(raw_ratio, (int, float)) and 0 < raw_ratio < 1
                    else 0.5
                )
                return Split(id, first, second, direction, ratio)
            tabs = node.get("tabs")
            if not isinstance(tabs, list):
                return None
            count += 1
            group = Group(id)
            dropped = False
            for value in cast(list[object], tabs):
                if not isinstance(value, dict):
                    continue
                entry = cast(dict[str, Any], value)
                key, saved = entry.get("key"), entry.get("title")
                if (
                    not isinstance(key, str)
                    or not isinstance(saved, str)
                    or key in keys
                ):
                    dropped = True
                    continue
                label = title(key, saved)
                if label is None:
                    dropped = True
                    continue
                keys.add(key)
                cls._insert(
                    group.strip,
                    Tab(key, label, entry.get("pinned") is True),
                    len(group.strip.tabs),
                )
            active = node.get("active_tab")
            if isinstance(active, str) and any(
                t.key == active for t in group.strip.tabs
            ):
                group.strip.activate(active)
            elif group.strip.tabs:
                group.strip.activate(group.strip.tabs[0].key)
            return None if dropped and not group.strip.tabs else group

        root = decode(data.get("root"), 0)
        if root is None:
            return cls()
        leaves = list(_leaves(root))
        active = data.get("active")
        serial = data.get("serial")
        recent = data.get("recent")
        group_ids = {group.id for group in leaves}
        result = cls(
            root,
            active
            if type(active) is int and any(g.id == active for g in leaves)
            else leaves[0].id,
            max(max(ids), serial) if type(serial) is int else max(ids),
            list(
                dict.fromkeys(
                    id
                    for id in cast(list[object], recent)
                    if isinstance(id, int) and type(id) is int and id in group_ids
                )
            )
            if isinstance(recent, list)
            else [],
        )
        result.mark_saved()
        return result
