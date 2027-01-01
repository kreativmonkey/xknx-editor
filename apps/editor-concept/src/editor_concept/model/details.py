"""The name, description, comment and room of an element, changed in one undo step."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import TYPE_CHECKING

from editor_concept import contract as c
from xknxeditor.proj.core.rich_text import (
    RichText,
    Span,
    parse_rich_text,
    plain_text,
    rich_text_rtf_like,
)

from .common import busy, missing, refused, tr

if TYPE_CHECKING:
    from .views import Views


def stored_comment(v: Views, kind: c.DetailsKind, id: int) -> str:
    """The comment (RTF) of an element that exists."""
    stored = v.p.comment(kind, id)
    if stored is None:
        busy()  # Another thread holds the project: not the same as no comment.
    return stored


# What other tools write and rich_text does not read: colours, strikethrough, raised and
# lowered text, alignment, links, tables, lists and pictures. An escaped backslash before
# such a word makes it text.
OTHER_FORMATTING = re.compile(
    r"(?<!\\)(?:\\\\)*\\(?:(?:cf|cb|chcbpat|highlight)0*[1-9]\d*|striked?(?!0)1?|super|sub"
    r"|q[crj]|field|trowd|pntext|listtext|pict|object)(?![a-z0-9])"
)


def formatted(text: RichText, stored: str) -> bool:
    return any(
        not span.same_format(Span("")) for paragraph in text for span in paragraph
    ) or (
        stored.lstrip().startswith("{\\rtf")
        and OTHER_FORMATTING.search(stored) is not None
    )


def described(v: Views, kind: c.DetailsKind, id: int, description: str) -> c.Described:
    stored = stored_comment(v, kind, id)
    text = parse_rich_text(stored)
    return c.Described(
        description=description,
        comment=plain_text(text),
        comment_formatted=formatted(text, stored),
    )


def unformatted(text: str) -> RichText:
    # Not parse_rich_text: what looks like RTF is text here.
    return tuple((Span(line),) if line else () for line in text.split("\n"))


def texts(v: Views, kind: c.DetailsKind, id: int) -> tuple[str, str, str]:
    """The stored name and description of an element, and what it is called on the page."""
    if kind == "device":
        device = v.stored.get(id) or missing()
        return device.name, device.description, v.building.devices[id]["name"]
    if kind == "space":
        name = (v.building.spaces.get(id) or missing())["name"]
        return name, v.building.descriptions[id], name
    address = v.addresses.raw.get(id) or missing()
    return address.name, address.description, address.name or address.address


def changes(
    v: Views, edit: c.Details, name: str, description: str
) -> list[Callable[[], None]]:
    """The service calls for what differs. Check the type and location before writing texts."""
    p, kind, id = v.p, edit["kind"], edit["id"]
    result: list[Callable[[], None]] = []
    if "space_type" in edit or "parent_id" in edit:
        if kind != "space":
            refused()
        node = v.building.spaces[id]
        parent = edit.get("parent_id")
        if parent is not None and parent not in v.building.spaces:
            missing()
        new_type = edit.get("space_type", node["type"])

        def retype() -> None:
            if reason := p.set_space_type(id, new_type):
                refused(reason)

        def reparent() -> None:
            if reason := p.move_space(id, parent):
                refused(reason)

        if new_type != node["type"]:
            result.append(retype)
        if parent is not None and node not in v.building.spaces[parent]["children"]:
            result.append(reparent)
    if "space_id" in edit:
        space = edit["space_id"]
        if kind != "device":
            refused(
                tr(
                    "Only devices can be assigned to a location.",
                    "Nur Geräte können einem Standort zugeordnet werden.",
                )
            )
        if space is not None and space not in v.building.spaces:
            missing()

        def move() -> None:
            if reason := p.set_device_space(id, space):
                refused(reason)

        if space != v.building.space_of.get(id):
            result.append(move)
    if "comment" in edit:
        comment = edit["comment"].replace("\r\n", "\n").replace("\r", "\n")
        stored = stored_comment(v, kind, id)
        # The same text keeps its formatting.
        if comment != plain_text(parse_rich_text(stored)):
            rtf = rich_text_rtf_like(unformatted(comment), stored)
            result.append(lambda: p.set_comment(kind, id, rtf))
    if "name" in edit:
        new = edit["name"].strip()
        if not new:
            refused(tr("Enter a name.", "Bitte einen Namen eingeben."))
        if new != name:
            result.append(
                {
                    "device": lambda: p.set_device_name(id, name, new),
                    "space": lambda: p.rename_space(id, new),
                    "group_address": lambda: p.rename_group_address(id, new),
                }[kind]
            )
    if "description" in edit and (text := edit["description"]) != description:
        result.append(
            {
                "device": lambda: p.set_device_description(id, description, text),
                "space": lambda: p.set_space_description(id, text),
                "group_address": lambda: p.set_element_description(kind, id, text),
            }[kind]
        )
    return result


def apply_details(v: Views, edit: c.Details) -> None:
    kind, id = edit["kind"], edit["id"]
    name, description, shown = texts(v, kind, id)
    edits = changes(v, edit, name, description)
    if not edits:
        refused()

    def write() -> bool:
        for change in edits:
            change()
        return True

    label = tr(f'Edit details of "{shown}"', f"Details von „{shown}“ ändern")
    try:
        with v.p.one_undo_step(label, atomic=True, structural=False):
            if not v.p.as_one_event(write):
                refused()
    except Exception:
        # The service sets these on the live device before the step is stored.
        if kind == "device" and (live := v.devices.get(id)):
            live.name, live.description = name, description
        raise
