"""The rows of the native Group Addresses tree, cached for a project revision."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

from editor_gui.widgets.dpt_value import dpt_label
from editor_shell.text_search import Query, SearchMode, SearchText, fold, prepare

from xknxeditor.proj.core.addressing import GroupAddressStyle

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from editor_shell.views_ga.expansion import Expansion

    from xknxeditor.app.plugins.project.service import ProjectService
    from xknxeditor.proj.core.service import GroupRangeInfo

CreateKind = Literal["main", "middle", "range", "address"]
RowKind = Literal["ga", "garange"]
RowKey = tuple[RowKind, int]
MatchField = Literal["address", "name", "metadata"]


@dataclass(frozen=True, slots=True)
class TreeMatch:
    row: RowKey
    field: MatchField
    text: str
    query: Query

    @property
    def spans(self) -> tuple[tuple[int, int], ...]:
        return tuple(self.query.spans(self.text))


def creation_kinds(style: GroupAddressStyle) -> tuple[CreateKind, ...]:
    """Creation choices in toolbar order, regardless of whether there is room for them."""
    if style is GroupAddressStyle.FREE:
        return ("range", "address")
    if style is GroupAddressStyle.TWO_LEVEL:
        return ("main", "address")
    return ("main", "middle", "address")


def _mcp_score(pattern: str) -> Callable[[str | SearchText], float | None]:
    """The MCP query keeps the original GA subsequence rule and its tree ordering."""

    def score(field: str | SearchText) -> float | None:
        haystack = iter(fold(field) if isinstance(field, str) else field.folded)
        return 0.0 if all(char in haystack for char in pattern) else None

    return score


@dataclass
class Row:
    key: RowKey
    address: str
    name: str
    depth: int
    parent: Row | None
    group: GroupRangeInfo | None = None
    unlinked: bool = False
    count: int = 0
    range_count: int = 0
    link_count: int = 0
    datapoint_type: str | None = None
    children: list[Row] = field(default_factory=lambda: [])
    address_search: SearchText = field(init=False)
    name_search: SearchText = field(init=False)

    def __post_init__(self) -> None:
        self.address_search = prepare(self.address)
        self.name_search = prepare(self.name)

    @property
    def title(self) -> str:
        return f"{self.address} {self.name}".strip()


class _TreeData:
    """Project rows shared by the sidebar and the editor tree."""

    def __init__(self) -> None:
        self.stamp: tuple[int, int] | None = None
        self.style = GroupAddressStyle.THREE_LEVEL
        self.roots: list[Row] = []
        self.by_key: dict[RowKey, Row] = {}
        self.used: set[str] = set()
        self.types: set[str] = set()

    def sync(self, project: ProjectService) -> None:
        stamp = (project.generation, project.revision)
        if self.stamp == stamp or project.loading:
            return
        self.stamp = stamp
        self.style = project.group_address_style
        self.by_key.clear()
        self.used.clear()
        self.types.clear()
        self.roots = [
            self._range(group, None) for group in project.get_group_range_tree()
        ]

    def _range(self, group: GroupRangeInfo, parent: Row | None) -> Row:
        depth = 0 if parent is None else parent.depth + 1
        address = group.address or f"{group.range_start}-{group.range_end}"
        row = Row(("garange", group.id), address, group.name, depth, parent, group)
        self.by_key[row.key] = row
        row.children.extend(self._range(child, row) for child in group.children)
        row.range_count = sum(1 + child.range_count for child in row.children)
        row.count = sum(child.count for child in row.children) + len(
            group.group_addresses
        )
        for ga in group.group_addresses:
            leaf = Row(
                ("ga", ga.id),
                ga.text,
                ga.name,
                depth + 1,
                row,
                unlinked=not ga.links,
                link_count=len(ga.links),
                datapoint_type=ga.datapoint_type,
            )
            self.by_key[leaf.key] = leaf
            self.used.add(ga.text)
            if ga.datapoint_type:
                self.types.add(ga.datapoint_type)
            row.children.append(leaf)
        row.link_count = sum(child.link_count for child in row.children)
        return row


class TreeRows:
    def __init__(
        self,
        dpt_names: Callable[[], Mapping[str, str]] = dict,
        *,
        data: _TreeData | None = None,
    ) -> None:
        self._data = data if data is not None else _TreeData()
        self.stamp: tuple[int, int] | None = None
        self.closed: set[RowKey] = set()
        self._visible: list[Row] = []
        self._filter: tuple[SearchMode | None, str] | None = None
        self._dpt_names = dpt_names
        self._names: dict[str, str] = {}
        self._labels: dict[str, str] | None = None
        self.best_match: TreeMatch | None = None

    def fork(self) -> TreeRows:
        return TreeRows(self._dpt_names, data=self._data)

    @property
    def style(self) -> GroupAddressStyle:
        return self._data.style

    @property
    def roots(self) -> list[Row]:
        return self._data.roots

    @property
    def by_key(self) -> dict[RowKey, Row]:
        return self._data.by_key

    @property
    def used(self) -> set[str]:
        return self._data.used

    def sync(self, project: ProjectService) -> None:
        self._data.sync(project)
        stamp = self._data.stamp
        if self.stamp == stamp or stamp is None:
            return
        if self.stamp is None or stamp[0] != self.stamp[0]:
            self.closed.clear()
        self.stamp = stamp
        self.closed.intersection_update(self.by_key)
        self._labels = None
        self._filter = None

    def toggle(self, row: Row) -> None:
        self.set_branch_expanded(row, row.key in self.closed)

    def set_branch_expanded(self, row: Row, expanded: bool) -> None:
        if expanded:
            self.closed.discard(row.key)
        else:
            self.closed.add(row.key)
        self._filter = None

    def set_expansion(self, mode: Expansion) -> None:
        self.closed = {
            row.key
            for row in self.by_key.values()
            if row.group is not None
            and (mode == "collapsed" or (mode == "main" and row.parent is not None))
        }
        self._filter = None

    def expand_parents(self, row: Row) -> None:
        while (parent := row.parent) is not None:
            row = parent
            if row.key in self.closed:
                self.closed.remove(row.key)
                self._filter = None

    def visible(self, filter_text: str, *, mode: SearchMode | None = None) -> list[Row]:
        """Filter the tree, using the original MCP query rules when no UI mode is supplied."""
        needle = filter_text.strip()
        key = (mode, needle)
        query = Query(needle, mode=mode) if mode is not None else None
        if query is None:
            pattern = "".join(fold(needle).split())
            numeric = all(char.isdigit() or char in "/.-" for char in pattern)
            digits = (
                "".join(char for char in pattern if char.isdigit()) if numeric else ""
            )
            score_field = _mcp_score(pattern)
            score_address = _mcp_score(digits) if digits else score_field
            filtering = bool(pattern)
        else:
            score_field = score_address = query.score
            filtering = bool(query)
        if filtering:
            names = self._dpt_names()
            if self._labels is None or self._names != names:
                self._names = dict(names)
                self._labels = {
                    token: label
                    for token in self._data.types
                    if (label := dpt_label(token, names))
                }
                self._filter = None
        if self._filter == key:
            return self._visible
        self._filter = key
        visible: list[Row] = []
        self.best_match = None
        best: tuple[RowKey, MatchField, str] | None = None
        best_score = float("-inf")
        metadata_scores = {
            token: (text, score)
            for token, text in (self._labels or {}).items()
            if filtering and (score := score_field(text)) is not None
        }

        def append(row: Row, include: bool) -> None:
            nonlocal best, best_score
            matches_row = include
            if filtering:
                address_score = score_address(row.address_search)
                if address_score is not None:
                    matches_row = True
                    if address_score > best_score:
                        best = (row.key, "address", row.address)
                        best_score = address_score
                name_score = score_field(row.name_search)
                if name_score is not None:
                    matches_row = True
                    if name_score > best_score:
                        best = (row.key, "name", row.name)
                        best_score = name_score
                if row.datapoint_type and (
                    metadata := metadata_scores.get(row.datapoint_type)
                ):
                    text, score = metadata
                    matches_row = True
                    if score > best_score:
                        best = (row.key, "metadata", text)
                        best_score = score
            index = len(visible)
            visible.append(row)
            if filtering or row.key not in self.closed:
                for child in row.children:
                    append(child, matches_row)
            if not matches_row and len(visible) == index + 1:
                visible.pop()

        for row in self.roots:
            append(row, not filtering)
        if best is not None and query is not None:
            row_key, field, text = best
            self.best_match = TreeMatch(row_key, field, text, query)
        self._visible = visible
        return visible
