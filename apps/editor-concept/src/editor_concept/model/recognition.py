"""Classify fixed manufacturer strings only. Rendered labels are for display."""

import re
from dataclasses import replace

from editor_concept import contract as c
from xknxeditor.app.device import ComObject, Device


def fixed(template: str, rendered: str) -> str:
    # Preserve structural arguments (channel numbers), never TextParameterRef values.
    while match := re.search(r"{{([^{}]+)}}", template):
        prefix = template[: match.start()]
        arg = match[1]
        if arg.split(":")[0].isdigit():
            return prefix + re.sub(r"{{.*?}}", "", template[match.end() :])
        number = re.match(re.escape(prefix) + r"(\d+(?:/\d+)?|[A-Za-z]\b)", rendered)
        template = prefix + (number[1] if number else "") + template[match.end() :]
    return template


def manufacturer(
    o: ComObject, device: Device | None = None, rendered: tuple[str, str] = ("", "")
) -> ComObject:
    if device and device.app:
        idx = device.app.tree_builder().idx
        ref = idx.com_object_refs.get(re.sub(r"_M-\d+_MI-\d+", "", o.id))
        if ref:
            base = idx.com_objects.get(ref.ref_id)
            name = (
                ref.text
                or (base.text if base else None)
                or ref.name
                or (base.name if base else None)
                or ""
            )
            text = ref.function_text or (base.function_text if base else None) or ""
            return replace(
                o,
                name=fixed(name, rendered[0] if o.text_override else o.name),
                function_text=fixed(
                    text, rendered[1] if o.function_text_override else o.function_text
                ),
                text_override=None,
                function_text_override=None,
            )
        return replace(o, name="", function_text="")
    return replace(
        o,
        name="" if o.text_override else o.name,
        function_text="" if o.function_text_override else o.function_text,
    )


STATUS = r"\b(?:status|feedback|state|rückmeldung|rueckmeldung|schaltzustand|schaltstatus|rückmeldewert|verfahrstatus|sperrstatus)\b"
INPUT = r"^status_\s*in\d+\b"
COMMAND = {
    "1.001": r"(?:(?:zentral|central) )?(?:switch(?:ing)?|schalten|schaltbefehl)(?: (?:on/off|ein/aus))?",
    "1.008": r"(?:(?:shutter|blinds?|jalousie|rollladen) )?(?:up/down|auf/ab|hoch/runter|fahren)",
    "3.007": r"(?:(?:relative|relativ) )?(?:dimming|dimmen)(?: (?:relative?|[-\u2013] default))?",
    "5.001": r"absolute (?:position(?: of slats)?|lamellenposition)|helligkeitswert|brightness value",
}
QUANTITY = {
    "9.001": "temperatur|temperature|°c",
    "9.004": "brightness|helligkeit|lux",
    "9.007": "feuchte|humidity",
    "9.008": "co2|co₂|ppm",
}
CLOCK = {
    "10.001": {"time", "uhrzeit", "zeit"},
    "11.001": {"date", "datum"},
    "19.001": {"time/date", "date/time", "uhrzeit/datum", "datum/uhrzeit"},
}
REPORT = {7, 8, 9, 10, 11, 12, 13, 14, 16, 19, 27, 29}
ACTION = r"taster|taste\b|button|\bkey\b|ausgang|output|logik|logic|schalten|switch|toggle|szene|scene|sollwert|setpoint|zwang|forced|\bwert senden|wertgeber|value transmitter|\bin\d+\b|threshold|limit|grenzwert|schwell"


def plain_status(text: str) -> bool:
    return bool(
        re.fullmatch(
            r"status|schaltstatus|(?:schalten|switching|switch) - status|rückmeldung schalten|switch(?:ing)? (?:status|feedback)|feedback switching",
            text.strip(),
            re.I,
        )
    )


def received(o: ComObject) -> bool:
    text = o.function_text.casefold().strip()
    return o.flags.write and (
        o.name.casefold().startswith("control_")
        or text == "control"
        or text.endswith((" - vorgabe", " - setting"))
    )


def role(obj: ComObject) -> c.Role:
    o = manufacturer(obj) if obj.text_override or obj.function_text_override else obj
    f = o.flags
    w, t = f.write, f.transmit
    if not f.communication or not (w or t) or not o.dpt.has_subtype:
        return "unknown"
    name = o.name.strip().casefold()
    text = re.sub(r"\s*/\s*", "/", " ".join(o.function_text.casefold().split()))
    both = f"{name} {text}"
    d = o.dpt.code
    if w and (
        re.search(r"\b(?:zurücksetzen|rücksetzen|reset)\b", both)
        or text
        in {
            "referenzfahrt starten",
            "fahrzeitmessung starten",
            "start reference run",
            "start reference drive",
            "start travel time measurement",
        }
    ):
        return (
            "unknown"
            if re.search("setpoint|sollwert|disabl|sperr|status", both)
            else "service"
        )
    if (
        w
        and d == "1.005"
        and re.fullmatch(r"(?:wind|regen|frost|brand|rain|fire)[ -]?alarm", text)
    ):
        return "lock"
    if w and not t and d == "2.001" and re.search("zwang|forced|forcible", text):
        return "unknown" if re.search("logic|logik", both) else "lock"
    if w and name.startswith("control_"):
        if d in {"1.001", "1.002", "1.003"} and re.match(
            r"control_\s*(?:lock|block|enable|disable)\b", name
        ):
            return "lock"
        if d in {"10.001", "11.001", "19.001"} or re.search(
            r"ambient temp|\b(?:contact|status)\b", name
        ):
            return "value"
    if (
        not w
        and text in {"send status", "send state", "zustand senden", "status senden"}
        and re.match(
            r"^(?:f(?:\d|\{)|(?:slap-)?button\b|(?:patsch-)?taste\b|key\b)", name
        )
    ):
        return "command" if d == "1.001" else "unknown"
    if (
        w
        and d == "1.003"
        and not re.search(STATUS, text)
        and re.match("sperr|disabling function", text)
    ):
        return "lock"
    if w and not t and d == "1.003":
        action = text.rsplit(" - ", 1)[-1]
        if re.search(
            "sperr|lock|block|freigeb|enable|disabl", action
        ) and not re.search(STATUS, action):
            return "lock"
    if (
        w
        and d in {"1.001", "1.003"}
        and not re.search(STATUS, text)
        and (re.search(r"(?:sperren|freigeben)$|^(?:block|lock|enable)", text))
    ):
        return "lock"
    if (w and text == "sensor") or (not w and text == "sensor input"):
        return "unknown"
    if text == ("sensor input" if w else "sensor"):
        return "value"
    if (
        d in {"17.001", "18.001"}
        and re.search(r"szene|scene", both)
        and not re.search(STATUS, text)
    ):
        return "other"
    if re.match(INPUT, name):
        return "command" if t else "unknown"
    if (name.startswith("control_") and (not w or re.search(STATUS, text))) or (
        name.startswith("status_") and (w or text == "control")
    ):
        return "unknown"
    if not w and (
        name.startswith("status_") or text == "status" or text.endswith(" - status")
    ):
        return "status"
    if received(o):
        return "command"
    if d in CLOCK and (
        w
        or (text in {"output", "ausgang"} and re.sub(r"\s*/\s*", "/", name) in CLOCK[d])
    ):
        return "value"
    if w and t and d == "1.002" and re.search(r"\b(?:day|night|tag|nacht)\b", text):
        return "other"
    if (
        w
        and o.dpt.major == 9
        and not re.search(ACTION + "|status|feedback|rückmeldung|offset|abgleich", both)
        and (
            re.search("messwert|measured value", text)
            or (d in QUANTITY and re.search(QUANTITY[d], both))
        )
    ):
        return "value"
    if not w and (
        (
            d == "1.001"
            and re.fullmatch(
                r"(?:button|taster|taste|push[ -]?button) \d+[:,] (?:ausgang|output)",
                text,
            )
        )
        or (d == "1.007" and text in {"setpoint shift", "sollwertverschiebung"})
    ):
        return "command"
    direction = bool(
        re.fullmatch(r"(?:.*[:,] )?(?:input|output|eingang|ausgang)(?: \d+)?", text)
    )
    if direction:
        text = re.sub(r" \d+$", "", name.rsplit(": ", 1)[-1])
    if not text:
        return "unknown"
    if (
        w
        and t
        and f.read
        and o.dpt.major == 13
        and re.search(r"zähler|\bcounter\b|\bmeter\b", both)
    ):
        return "value"
    if re.search(STATUS, text):
        if (
            (
                d in {"1.001", "1.011", "1.008", "1.003", "5.001"}
                and (not (w and t) or re.search(r"\bstatus\b", text))
            )
            or (w and t and re.match(r"status\b", text))
        ) and not re.search(
            r"\b(command|befehl|request|abfrage|setting|vorgabe)\b", text
        ):
            return "status"
        if w or o.dpt.major not in REPORT:
            return "unknown"
    if not w and f.read and o.dpt.major in REPORT and not re.search(ACTION, both):
        return "value"
    if (
        (direction and w)
        or re.search(r"\b(?:status|alarm|fault|fehler|störung|stoerung)\b", name)
        or (w and t and re.search("led|status|anzeige|display", name))
    ):
        return "unknown"
    if w and o.dpt.major == 1 and text in {"up/down", "auf/ab", "hoch/runter"}:
        return "command"
    if d in {"1.001", "1.007", "1.009", "1.017"} and re.fullmatch(
        r"(?:(?:lamellenverstellung|lamelleneinstellung|slats? adjustment)/)?stopp?(?:/(?:lamellen auf/zu|slats open/close))?",
        text,
    ):
        return "command"
    if w and d == "1.001" and re.fullmatch("treppenlicht|staircase(?: light)?", text):
        return "command"
    if not w and (
        (
            d == "1.001"
            and re.fullmatch(
                r"(?:umschalten|toggle|(?:motion|presence) detection|bewegungserkennung|präsenzerkennung|bewegungsmeldung|präsenzmeldung)(?: \(bit\))?",
                text,
            )
        )
        or (
            d == "5.001"
            and text
            in {
                "dimmen absolut",
                "dimming absolute",
                "absolute dimming",
                "prozentwert",
                "percentage value",
                "percent value",
            }
        )
    ):
        return "command"
    if d in COMMAND and re.fullmatch(COMMAND[d], text):
        return "command"
    return "unknown"
