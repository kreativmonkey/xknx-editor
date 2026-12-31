"""Building changes inside the model's revision and language guard."""

from __future__ import annotations

from typing import TYPE_CHECKING

from editor_concept import contract as c
from editor_concept.errors import ApiError
from xknxeditor.app.plugins.project.messages import S
from xknxeditor.app.plugins.project.service_mixins.plugin_copy import not_copied_text
from xknxeditor.app.plugins.project.space_text import default_name, space_type_name
from xknxeditor.proj.core.space_rules import child_types

from .common import missing, page_locale, refused, tr

if TYPE_CHECKING:
    from .views import Views


def choices(kind: str) -> list[c.Choice]:
    with page_locale():
        return [c.Choice(value=t, label=space_type_name(t)) for t in child_types(kind)]


def create_space(v: Views, edit: c.SpaceCreation) -> int:
    parent = edit["parent_id"]
    if parent is not None and parent not in v.building.spaces:
        missing()
    kind = edit["type"]
    name = edit["name"].strip() or default_name(kind)
    if len(name) > 255:
        refused(
            tr("Use at most 255 characters.", "Höchstens 255 Zeichen sind erlaubt.")
        )
    space = v.p.create_space(parent, kind, name)
    if space is None:
        refused()
    return space


def remove_device(v: Views, id: int, edit: c.DeviceRemoval) -> None:
    if id not in v.building.devices:
        missing()
    if not edit["confirm_lost_key"] and id in v.p.loaded_key_ids():
        raise ApiError(422, "loses_key", S.DELETE_LOADED_KEYS(1).format(count=1))
    v.p.remove_device(id)


def copy_device(
    v: Views, id: int, edit: c.DeviceCopy
) -> tuple[list[int], list[c.Note]]:
    count = edit["count"]
    if not 1 <= count <= 20:
        refused(tr("Choose 1 to 20 copies.", "Wähle 1 bis 20 Kopien."))
    before = v.building.devices
    if id not in before:
        missing()
    segment = v.p.device_segments().get(id)
    room = v.building.space_of.get(id)
    label = tr("Copy device “{}”", "Gerät „{}“ kopieren").format(before[id]["name"])
    lost: list[tuple[str, str]] = []
    notes: list[c.Note] = []
    with v.p.one_undo_step(label, atomic=True):
        ids = v.p.clone_device(
            id,
            count,
            include_links=edit["include_links"],
            segment_id=segment,
            unassigned=segment is None,
            on_lost=lambda name, what: lost.append((name, what)),
        )
        infos = v.p.get_device_infos()
        if len(ids) != count or not all(i in infos for i in ids):
            refused(
                tr(
                    "Could not make all copies.",
                    "Nicht alle Kopien konnten erstellt werden.",
                )
            )
        for i in ids:
            if segment is not None and not infos[i].individual_address:
                refused(
                    tr(
                        "No free address on this line.",
                        "Auf dieser Linie ist keine Adresse frei.",
                    )
                )
            if room is not None and (why := v.p.set_device_space(i, room)):
                refused(why)
        if lost:
            notes.append(c.Note(severity="warning", text=not_copied_text(lost)))
        for i, ip in v.p.new_ip_addresses(before).items():
            notes.append(c.Note(severity="info", text=f"{infos[i].name} · IP {ip}"))
    return ids, notes
