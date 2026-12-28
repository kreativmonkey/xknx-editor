"""Read display metadata from the project's group-address tree."""

from collections.abc import Iterable
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from xknxeditor.proj.core.service import GroupRangeInfo


def group_name_path(
    roots: Iterable["GroupRangeInfo"],
    *,
    ga_id: int | None = None,
    range_id: int | None = None,
) -> str:
    """Return the slash-separated names of a group address or range, skipping empty names."""

    def walk(
        nodes: Iterable["GroupRangeInfo"], prefix: tuple[str, ...]
    ) -> tuple[str, ...] | None:
        for node in nodes:
            here = (*prefix, node.name)
            if node.id == range_id:
                return here
            if ga_id is not None:
                for ga in node.group_addresses:
                    if ga.id == ga_id:
                        return (*here, ga.name)
            if (found := walk(node.children, here)) is not None:
                return found
        return None

    return "/".join(filter(None, walk(roots, ()) or ()))


def find_group_range(
    nodes: Iterable["GroupRangeInfo"], range_id: int
) -> "GroupRangeInfo | None":
    for node in nodes:
        if node.id == range_id:
            return node
        if (found := find_group_range(node.children, range_id)) is not None:
            return found
    return None
