"""Conservative classes from manufacturer texts, never from user labels."""

import re
from typing import Literal

type DeviceClass = Literal[
    "button",
    "presence",
    "switch",
    "blind",
    "dimmer",
    "climate",
    "weather",
    "system",
    "unknown",
]

_PATTERNS: dict[DeviceClass, str] = {
    "button": r"(?:glas|sensor|wand)?taster|tastsensor|push[ -]?button",
    "presence": r"(?:bewegungs|präsenz|praesenz)melder|(?:motion|presence|occupancy) (?:detector|sensor)",
    "switch": r"schaltaktor|switch(?:ing)? actuator",
    "blind": r"(?:jalousie|rollladen|rolladen)aktor|(?:shutter|blinds?) actuator",
    "dimmer": r"(?:universal)?dimm(?:er|aktor)|dimming actuator|dali[ -]gateway",
    "climate": r"heizungs?aktor|raumtemperaturregler|thermostat|heating actuator|hvac controller|fan[ -]coil actuator",
    "weather": r"wetterstation|weather station",
    "system": r"spannungsversorgung|power supply|linienkoppler|bereichskoppler|(?:line|area) coupler|(?:ip|usb)[ -](?:interface|router|schnittstelle)",
}
_RULES: dict[DeviceClass, re.Pattern[str]] = {
    kind: re.compile(rf"\b(?:{pattern})\b", re.I) for kind, pattern in _PATTERNS.items()
}


def device_class(*names: str) -> DeviceClass:
    """Use a class when the catalog explicitly identifies one device kind."""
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
    matches: list[DeviceClass] = [
        kind for kind, rule in _RULES.items() if rule.search(text)
    ]
    return matches[0] if len(matches) == 1 else "unknown"
