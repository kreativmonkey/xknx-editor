"""Preview an address edit against the current tree. The project rechecks on save."""

from typing import NamedTuple

from editor_shell.views_ga.strings import S

from xknxeditor.app.plugins.project.service import ProjectService
from xknxeditor.proj.core.addressing import GroupAddressStyle, format_ga, parse_ga


class GaCheck(NamedTuple):
    code: str
    message: str
    creates_range: bool


def validate(project: ProjectService, ga_id: int, text: str) -> GaCheck:
    style = project.group_address_style
    limits = {
        GroupAddressStyle.THREE_LEVEL: (31, 7, 255),
        GroupAddressStyle.TWO_LEVEL: (31, 2047),
        GroupAddressStyle.FREE: (65535,),
    }[style]
    text = text.strip()
    try:
        parts = tuple(int(part) for part in text.split("/", 3))
    except ValueError:
        return GaCheck("format", S.GA_CHECK_FORMAT, False)
    if len(parts) > 3:
        return GaCheck("format", S.GA_CHECK_FORMAT, False)
    if len(parts) != len(limits):
        return GaCheck("style_forbids", S.GA_CHECK_STYLE_FORBIDS, False)
    if not any(parts) or any(
        not 0 <= part <= limit for part, limit in zip(parts, limits, strict=True)
    ):
        return GaCheck("out_of_range", S.GA_CHECK_OUT_OF_RANGE, False)
    value = parse_ga(text, style)
    if format_ga(value, style) != text:
        return GaCheck("format", S.GA_CHECK_FORMAT, False)
    if any(ga.id != ga_id and ga.address == text for ga in project.group_addresses):
        return GaCheck("in_use", S.GA_CHECK_IN_USE, False)
    creates = False
    if style is not GroupAddressStyle.FREE:
        root = next(
            (
                group
                for group in project.get_group_range_tree()
                if group.range_start <= value <= group.range_end
            ),
            None,
        )
        if root is None:
            return GaCheck("no_main_group", S.GA_CHECK_NO_MAIN_GROUP, False)
        creates = style is GroupAddressStyle.THREE_LEVEL and not any(
            child.range_start <= value <= child.range_end for child in root.children
        )
    return GaCheck("ok", S.GA_CHECK_OK, creates)


def create_address(
    project: ProjectService, parent: int, name: str, address: str
) -> int | None:
    try:
        return project.create_group_address_in(
            parent, parse_ga(address, project.group_address_style), name
        )
    except ValueError:
        return None
