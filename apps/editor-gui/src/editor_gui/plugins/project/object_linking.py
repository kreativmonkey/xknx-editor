"""Project operations shared by the Mass Linker and its MCP entry point."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from editor_gui.plugins.project.strings import S

if TYPE_CHECKING:
    from editor_gui.device import ComObject
    from editor_gui.plugins.logger.service import LogService
    from editor_gui.plugins.project.service import ProjectService


class _PairRejected(Exception):
    """The project rejected a step in creating a group address for a pair."""


@dataclass
class MassLinker:
    """Apply a batch as one undo step, retaining successful rows."""

    project: ProjectService
    log: LogService

    def link_existing(
        self, pairs: list[tuple[ComObject, int]]
    ) -> tuple[int, list[str]]:
        """Link objects to existing group addresses, preserving any sending link."""
        count = 0
        with self.project.one_undo_step(
            lambda: S.ML_LINK_GA_CO_DONE(count).format(count=count), structural=False
        ):
            count, errors = _link_existing(self.project, pairs)
            self.log.info(
                "mass link object->GA",
                plugin="project",
                linked=count,
                errors=len(errors),
            )
        return count, errors

    def link_pairs(
        self, specs: list[tuple[ComObject, ComObject, str, str]]
    ) -> tuple[int, list[str]]:
        """Create a group address per source and target, with optional address and name."""
        count = 0
        with self.project.one_undo_step(
            lambda: S.ML_LINK_CO_CO_DONE(count).format(count=count), structural=False
        ):
            count, errors = link_object_pairs(self.project, specs)
            self.log.info(
                "mass link object<->object",
                plugin="project",
                linked=count,
                errors=len(errors),
            )
        return count, errors


def _link_existing(
    project: ProjectService, pairs: list[tuple[ComObject, int]]
) -> tuple[int, list[str]]:
    count = 0
    errors: list[str] = []
    link_state: dict[int, tuple[set[int], bool]] = {}
    for co, ga_id in pairs:
        if co.db_id is None:
            errors.append(f"{co.name}: no persistent id")
            continue
        if co.db_id not in link_state:
            existing = project.get_links_for_com_object(co.db_id)
            link_state[co.db_id] = (
                {link.group_address_id for link in existing},
                any(link.is_sending for link in existing),
            )
        linked_addresses, has_sender = link_state[co.db_id]
        if ga_id in linked_addresses:
            errors.append(f"{co.name}: already linked")
            continue
        # First *sending* link only: keep an existing sender rather than adding a second.
        link_id = project.link_com_object_to_ga(
            co.db_id, ga_id, is_sending=not has_sender
        )
        if link_id is None:
            errors.append(f"{co.name}: link failed")
            continue
        linked_addresses.add(ga_id)
        if not has_sender:
            link_state[co.db_id] = (linked_addresses, True)
        count += 1
    return count, errors


def link_object_pairs(
    project: ProjectService,
    specs: list[tuple[ComObject, ComObject, str, str]],
) -> tuple[int, list[str]]:
    """Create and link one group address per pair, rolling back rejected pairs."""
    errors: list[str] = []
    count = 0
    used_addresses: set[str] = set()
    for src, tgt, address, name in specs:
        if src.db_id is None or tgt.db_id is None:
            errors.append(f"{src.name} <-> {tgt.name}: no persistent id")
            continue
        if src.db_id == tgt.db_id:
            errors.append(f"{src.name}: cannot link an object to itself")
            continue
        addr = address.strip() or None
        name = name.strip() or (src.name or "GA")
        if addr is not None and addr in used_addresses:
            # Two rows target the same explicit address; skip the later ones instead of
            # creating a partially-applied batch (some GAs made, later ones failing).
            errors.append(f"{name}: address {addr} used twice in this batch, skipped")
            continue
        try:
            with project.rollback_on_error(group=True):
                ga_id = project.create_group_address(addr, name)
                if ga_id is None:
                    raise _PairRejected(f"{name}: create failed")
                token = src.dpt.token
                if token is not None:
                    project.set_group_address_dpt(ga_id, token)
                src_existing = project.get_links_for_com_object(src.db_id)
                src_link = project.link_com_object_to_ga(
                    src.db_id,
                    ga_id,
                    is_sending=not any(link.is_sending for link in src_existing),
                )
                if src_link is None:
                    raise _PairRejected(f"{name}: link failed, rolled back")
                if (
                    project.link_com_object_to_ga(tgt.db_id, ga_id, is_sending=False)
                    is None
                ):
                    raise _PairRejected(f"{name}: link failed, rolled back")
        except _PairRejected as exc:
            errors.append(str(exc))
            continue
        if addr is not None:
            used_addresses.add(addr)
        count += 1
    return count, errors
