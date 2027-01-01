"""Conservative classes from manufacturer texts, never from user labels."""

import re
from collections.abc import Set

from editor_concept import contract as c

_PATTERNS: dict[c.DeviceClass, str] = {
    "button": r"(?:glas|sensor|wand)?taster|tastsensor|push[ -]?button",
    "presence": r"(?:bewegungs|präsenz|praesenz)melder|(?:motion|presence|occupancy) (?:detector|sensor)",
    "switch": r"schaltaktor|switch(?:ing)? actuator",
    "blind": r"(?:jalousie|rollladen|rolladen)aktor|jal\.?/rol\.?[ -]?akt|(?:shutter|blinds?) actuator",
    "dimmer": r"(?:universal)?dimm(?:er|aktor)|dimming actuator|dali[ -]gateway",
    "climate": r"heizungs?aktor|raumtemperaturregler|thermostat|heating actuator|hvac controller|fan[ -]coil actuator",
    "weather": r"wetterstation|weather station",
    "system": r"spannungsversorgung|power supply|linienkoppler|bereichskoppler|(?:line|area) coupler|(?:ip|usb)[ -](?:interface|router|schnittstelle)",
}
_RULES: dict[c.DeviceClass, re.Pattern[str]] = {
    kind: re.compile(rf"\b(?:{pattern})\b", re.I) for kind, pattern in _PATTERNS.items()
}


def device_class(*names: str, commands: Set[str] = frozenset()) -> c.DeviceClass:
    """Only specific command DPTs can disambiguate a generic actuator."""
    text = "\n".join(names)
    if re.search(
        r"button interface|tasterschnittstelle|universal[ -]?(?:actuator|aktor)",
        text,
        re.I,
    ):
        return "unknown"
    # Expand shared suffixes, e.g. Schalt-/Jalousieaktor or switch/blind actuator.
    text = re.sub(
        r"\b(\w+)\s*-?\s*/\s*(\w+)(aktor| actuator)\b",
        r"\1\3 / \2\3",
        text,
        flags=re.I,
    )
    matches: list[c.DeviceClass] = [
        kind for kind, rule in _RULES.items() if rule.search(text)
    ]
    if matches:
        return matches[0] if len(matches) == 1 else "unknown"
    if re.search(r"\b(?:aktor|actuator)\b", text, re.I):
        if commands == {"1.008"}:
            return "blind"
        if "3.007" in commands and commands <= {"1.001", "3.007", "5.001"}:
            return "dimmer"
    return "unknown"
