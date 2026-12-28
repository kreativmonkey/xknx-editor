"""Conservative interpretation of product texts, independent of device brands."""

import re
from collections.abc import Iterable

from editor_concept import contract as c
from xknxeditor.app.device import ComObject, Device, object_size_text
from xknxeditor.app.device_channels import com_object_channels
from xknxeditor.app.dpt import DPT

from .common import tr
from .pages import Pages

_STATUS = re.compile(
    r"\b(?:status|feedback|state|rückmeldung|rueckmeldung|schaltzustand|schaltstatus|rückmeldewert)\b",
    re.I,
)
_COMMAND = {
    "1.001": re.compile(
        r"(?:(?:zentral|central) )?(?:switch(?:ing)?|schalten|schaltbefehl|on/off|ein/aus)(?: (?:on/off|ein/aus|[-\u2013] (?:setting|vorgabe)))?",
        re.I,
    ),
    "1.008": re.compile(
        r"(?:(?:shutter|blind|jalousie|rollladen) )?(?:up/down|auf/ab|hoch/runter|fahren)",
        re.I,
    ),
    "3.007": re.compile(
        r"(?:(?:relative|relativ) )?(?:dimming|dimmen)(?: (?:relativ|[-\u2013] default))?",
        re.I,
    ),
    "5.001": re.compile(
        r"(?:absolute position|absolute position of slats|helligkeitswert|brightness value)(?: [-\u2013] (?:setting|vorgabe))?",
        re.I,
    ),
}
_OTHER = {
    "1.003": r"lock|sperren|sperre",
    "9.001": r"messwert|measured value|temperatur|temperature",
    "9.004": r"messwert|measured value|brightness|helligkeit",
    "17.001": r"scene|szene",
}


def code(dpt: DPT) -> str | None:
    if not dpt.major:
        return None
    return dpt.code if dpt.has_subtype else str(dpt.major)


def role(obj: ComObject) -> c.Role:
    flags = obj.flags
    text = obj.function_text.strip()
    if (
        not flags.communication
        or flags.transmit == flags.write
        or not text
        or not obj.dpt.has_subtype
    ):
        return "unknown"
    dpt = obj.dpt.code
    if _STATUS.search(text):
        if dpt in {"1.001", "1.011", "5.001", "1.008", "1.003"} and not re.search(
            r"\b(command|befehl|request|abfrage|setting|vorgabe)\b", text, re.I
        ):
            return "status"
    elif (
        dpt in _COMMAND
        and _COMMAND[dpt].fullmatch(text)
        and not _STATUS.search(obj.name)
        and not re.search(
            r"\b(?:alarm|fault|fehler|störung|stoerung)\b", obj.name, re.I
        )
    ):
        return "command"
    elif dpt in _OTHER and re.fullmatch(_OTHER[dpt], text, re.I):
        return "other"
    return "unknown"


def object_view(obj: ComObject, links: list[c.Link]) -> c.ObjectView:
    assert obj.db_id is not None
    f = obj.flags
    return c.ObjectView(
        id=obj.db_id,
        number=obj.number,
        name=obj.name,
        function=obj.function_text,
        dpt=code(obj.dpt),
        dpt_name=obj.dpt.name if obj.dpt.major else None,
        size=object_size_text(obj.object_size),
        flags="".join(
            k if v else "-"
            for k, v in zip(
                "CRWTU",
                (f.communication, f.read, f.write, f.transmit, f.update),
                strict=True,
            )
        ),
        role=role(obj),
        can_send=f.communication and f.transmit,
        can_receive=f.communication and f.write,
        links=links,
    )


def side(sides: Iterable[c.Side]) -> c.Side:
    known = set(sides) - {"unknown"}
    if "both" in known or len(known) > 1:
        return "both"
    return "control" if "control" in known else "load" if "load" in known else "unknown"


def group(
    device: Device, pages: Pages, space: str, links: dict[int, list[c.Link]]
) -> list[c.Point]:
    channels = com_object_channels(device.get_ui())
    modules = device.get_com_object_modules()
    for key, label in modules.items():
        if key and (device.native_objects is not None or "_CH-" in key):
            for co in device.get_filtered_com_objects([key]):
                channels.setdefault(co.id, (key, label, 0))
    points: dict[str, c.Point] = {}
    for obj in device.get_visible_com_objects():
        if obj.db_id is None:
            continue
        page = pages.objects.get(obj.id)
        if channel := channels.get(obj.id):
            key, label, _ = channel
            reason = tr("ETS channel", "ETS-Kanal")
        elif instance := re.match(r".*?_MI-\d+", obj.id):
            key = instance.group()
            label = modules.get(key) or pages.labels.get(page or "") or obj.name
            reason = tr("Module instance", "Modulinstanz")
        elif page:
            key, label = page, pages.labels[page]
            reason = tr("Parameter page", "Parameterseite")
        else:
            key = label = obj.name or obj.id
            reason = tr("Object name", "Objektname")
        if name := pages.names.get(key):
            label = name
            reason += tr(" · name from parameters", " · Name aus Parametern")
        if key not in points:
            points[key] = c.Point(
                id=f"{device.node_id}:{key}",
                device_id=device.node_id,
                device_name=device.display_name,
                device_address=device.individual_address or None,
                space=space,
                label=label,
                reason=reason,
                side="unknown",
                objects=[],
                main_object_id=None,
            )
        points[key]["objects"].append(object_view(obj, links.get(obj.db_id, [])))
    for point in points.values():
        commands = [o for o in point["objects"] if o["role"] == "command"]
        point["side"] = side("control" if o["can_send"] else "load" for o in commands)
        if len(commands) == 1:
            point["main_object_id"] = commands[0]["id"]
    return list(points.values())
