"""Regression cases for manufacturer texts. W/T always refer to the object."""

import pytest

from editor_concept import contract as c
from editor_concept.model.links import conflict
from editor_concept.model.pages import Pages
from editor_concept.model.points import group, object_view, role
from xknxeditor.app.device import ComObject, ComObjectFlags, Device
from xknxeditor.app.device_channels import ComObjectModule
from xknxeditor.app.dpt import dpt_from_token


def obj(
    i: int, name: str, text: str, dpt: str = "1.001", flags: str = "W"
) -> ComObject:
    return ComObject(
        str(i),
        name,
        dpt_from_token(dpt),
        ComObjectFlags(
            communication=True,
            read="R" in flags,
            transmit="T" in flags,
            write="W" in flags,
            update="U" in flags,
        ),
        function_text=text,
        db_id=i,
        object_size="1 Bit" if dpt.startswith("1.") else "1 Byte",
    )


@pytest.mark.parametrize(
    ("name", "text", "dpt", "flags", "expected"),
    [
        ("Kanal A", "Schalten", "1.001", "W", "command"),
        ("Light", "Switching - Status", "1.001", "W", "status"),
        ("F1:", "Status for toggle", "1.011", "WTU", "status"),
        ("F1:", "Status für Anzeige", "1.011", "WTU", "status"),
        ("Taste", "Schalten, Status", "1.001", "WTU", "status"),
        ("Eingang 1", "Schalten", "1.001", "WTU", "command"),
        ("Statuswert 1", "Schalten", "1.001", "WT", "unknown"),
        ("LED 1 Priorität", "Schalten", "1.001", "WT", "unknown"),
        ("Display 1", "Switch", "1.001", "WT", "unknown"),
        ("Day/Night", "Day = 1 / Night = 0", "1.002", "WTU", "other"),
        ("Zeit", "Empfangen", "10.001", "WTU", "other"),
        ("PM 1: Schalten 1", "PM 1: Ausgang 1", "1.001", "T", "command"),
        ("PM 1: Switch 1", "PM 1: Output 1", "1.001", "T", "command"),
        ("Zähler 1: Schalten", "Zähler 1, Eingang", "1.001", "W", "unknown"),
        ("Status LED A-D: Schalten", "Eingang", "1.001", "W", "unknown"),
        ("Wirkleistung", "Wert", "14.056", "RT", "value"),
        ("Humidity", "Humidity value", "9.007", "RT", "value"),
        ("Current", "Current value", "7.012", "RT", "value"),
        ("Temperatur", "Messwert senden", "9.001", "RT", "value"),
        ("Energy", "Energy consumption", "13.010", "RT", "value"),
        ("Diagnose", "Diagnosetext", "16.001", "RT", "value"),
        ("Time", "Report", "10.001", "RT", "value"),
        ("Temperature", "Value transmitter", "9.001", "RT", "unknown"),
        ("Logic 1", "Temperature", "9.001", "RT", "unknown"),
        ("Start", "Colour temperature", "9.001", "T", "unknown"),
        ("Licht", "Sperrobjekt EIN", "1.003", "W", "lock"),
        ("Hand", "Handbedienung sperren", "1.003", "W", "lock"),
        ("Channel", "Enable/Disable", "1.003", "W", "lock"),
        ("Status 1", "Sperrstatus", "1.003", "W", "status"),
        ("Kanal", "Zwangsführung", "2.001", "W", "lock"),
        ("Logic input", "Forced operation", "2.001", "W", "unknown"),
        ("Logik 1", "Eingang Zwangsführung", "2.001", "W", "unknown"),
        ("Anzeige", "Status für Anzeige", "2.001", "WT", "unknown"),
        ("F1", "Toggle", "1.001", "T", "command"),
        ("F1", "Umschalten", "1.001", "T", "command"),
        ("Channel A", "Motion detection (Bit)", "1.001", "RT", "command"),
        ("Licht", "Dimmen absolut", "5.001", "T", "command"),
        ("Key", "Percentage value", "5.001", "T", "command"),
        ("Kanal A", "Jalousie Auf /Ab", "1.008", "W", "command"),
        ("Kanal A", "Absolute Lamellenposition", "5.001", "W", "command"),
        ("Channel A", "Slats adjustment / Stop", "1.007", "W", "command"),
        ("Kanal A", "Stopp", "1.017", "W", "command"),
        ("Control_ On/Off", "0-Off;1-On", "1.001", "WT", "command"),
        ("Status_ On/Off", "0-Off;1-On", "1.001", "RT", "status"),
        ("Status_ In1 - Switching", "0-Off;1-On", "1.001", "RT", "command"),
        ("Control_ Lock Remote Control", "0-Off", "1.003", "WT", "lock"),
        ("Sensor input", "Sensor input", "9.001", "WT", "value"),
        ("Air", "Sensor", "9.001", "RT", "value"),
        ("Ventilation (set)", "Control", "5.001", "WT", "command"),
        ("F1", "Dimmen - Vorgabe", "3.007", "W", "command"),
        ("Kanal", "Verfahrstatus Auf", "1.011", "RT", "status"),
        ("Jalousie", "Windalarm", "1.005", "W", "lock"),
        ("Blind", "Rain alarm", "1.005", "W", "lock"),
        ("Rollo", "Beschattung freigeben", "1.001", "RWT", "lock"),
        ("Light", "Staircase light", "1.001", "W", "command"),
        ("Licht", "Treppenlicht", "1.001", "W", "command"),
        ("Scene", "Scene", "18.001", "W", "other"),
        ("Licht", "Szene", "17.001", "W", "other"),
        ("Meter", "Reset counter", "1.010", "W", "service"),
        ("Zähler", "Zähler zurücksetzen", "1.010", "W", "service"),
        ("Rollo", "Referenzfahrt starten", "1.008", "W", "service"),
        ("Blind", "Start travel time measurement", "1.010", "W", "service"),
        ("Regler 1 - RTR", "Ein/Aus", "1.001", "RW", "unknown"),
        ("Controller", "On/Off", "1.001", "RW", "unknown"),
        ("X", "Bit Alarm", "1.005", "W", "unknown"),
        ("X", "Zählimpuls", "1.017", "W", "unknown"),
        ("X", "Query", "1.017", "W", "unknown"),
        ("X", "Start/Stopp", "1.010", "W", "unknown"),
        ("X", "Seite umschalten", "17.001", "W", "unknown"),
        ("X", "Matrix umschalten", "17.001", "W", "unknown"),
        ("X", "Treppenlicht mit Zeit", "5.005", "W", "unknown"),
        ("X", "Setpoint offset reset", "1.010", "W", "unknown"),
        ("X", "Status request", "1.001", "W", "unknown"),
        ("X", "Schalten", "5.001", "W", "unknown"),
        ("X", "Switch", "1", "W", "unknown"),
        ("X", "Switch", "1.011", "W", "unknown"),
        ("X", "", "1.001", "T", "unknown"),
    ],
)
def test_role(name: str, text: str, dpt: str, flags: str, expected: str) -> None:
    o = obj(1, name, text, dpt, flags)
    assert role(o) == expected
    o.flags.communication = False
    assert role(o) == "unknown"


def points(
    objects: list[ComObject], channel: str = "Channel A", pages: Pages | None = None
) -> list[c.Point]:
    d = Device(1, "Test", None, "1.1.1")
    d.native_objects = objects
    if channel:
        d.native_modules = [
            ComObjectModule("a", channel, None, frozenset(o.id for o in objects))
        ]
    return group(d, pages or Pages(), "", {})


def test_direction_rank_and_ties() -> None:
    blind = obj(1, "Kanal A", "Jalousie Auf /Ab", "1.008")
    position = obj(2, "Kanal A", "Absolute Position", "5.001")
    stop = obj(3, "Kanal A", "Stop", "1.017")
    (point,) = points([position, blind, stop])
    assert (point["kind"], point["main_target_id"], point["main_source_id"]) == (
        "channel",
        1,
        None,
    )
    assert point["functions"][0]["objects"] == [1]
    blind.function_text = "?"
    assert points([blind, position])[0]["main_target_id"] is None
    switch = obj(4, "A", "Switch")
    assert points([switch, obj(5, "A", "Unknown")])[0]["main_target_id"] == 4
    assert points([switch, obj(6, "A", "Switch")])[0]["main_target_id"] is None
    assert points([obj(7, "A", "Schalten", flags="WT")])[0]["side"] == "control"


def test_keys_and_led() -> None:
    keys = [obj(i, f"F{i}:", "Toggle", flags="T") for i in range(1, 4)]
    slap = obj(4, "Slap-button short", "Switch", flags="T")
    led = obj(5, "LED Green", "Switch")
    pts = points([*keys, slap, led], "Operation / Display")
    assert {pt["main_source_id"] for pt in pts} == {None, 1, 2, 3, 4}
    assert all(pt["main_target_id"] is None for pt in pts)
    assert (
        next(o for pt in pts for o in pt["objects"] if o["id"] == 5)["role"] == "other"
    )


def test_unit_and_input() -> None:
    pts = points(
        [
            obj(1, "Control_ On/Off", "Values", flags="WT"),
            obj(2, "Status_ On/Off", "Values", flags="RT"),
            obj(3, "Status_ In2 - Switching", "Values", flags="T"),
            obj(4, "Control_ Lock", "Lock", "1.003"),
        ],
        "",
    )
    (unit,) = [pt for pt in pts if pt["kind"] == "unit"]
    assert unit["main_target_id"] is unit["main_source_id"] is None
    assert unit["side"] == "load" and unit["functions"][0]["objects"] == [1, 2]
    assert next(pt for pt in pts if pt["kind"] == "channel")["side"] == "control"


def test_central_and_channel() -> None:
    pts = points(
        [
            obj(1, "Central function", "Switch"),
            obj(2, "Total power", "Active power", "14.056", "RT"),
        ],
        "General",
    )
    assert [pt["kind"] for pt in pts] == ["other", "central"]
    assert pts[-1]["main_target_id"] is None
    assert (
        points([obj(1, "Kanal A", "Sperren Zentrale Objekte", "1.003")])[0]["kind"]
        == "channel"
    )


def test_prefix_and_ambiguous_names() -> None:
    objects = [
        obj(i, "Wasser Keller: Schalten", f"Zähler {i // 2}, Eingang")
        for i in range(2, 6)
    ]
    for o in objects:
        o.text_override = o.name
    assert {p["label"] for p in points(objects, "Zähler")} == {"Zähler 1", "Zähler 2"}
    assert (
        len(
            points(
                [obj(1, "Statustext 1", "Input"), obj(2, "Statustext 2", "Input")],
                "Display",
            )
        )
        == 1
    )
    assert (
        len(
            points(
                [obj(i, f"Preset {i // 2} [switch]", "Control") for i in range(4)],
                "General",
            )
        )
        == 1
    )


def test_merge_and_labels() -> None:
    pages = Pages(
        objects={"1": "p1", "2": "p2"}, labels={"p1": "Page 1", "p2": "Page 2"}
    )
    first = obj(1, "Kanal A:", "Schalten")
    second = obj(2, "Kanal A:", "Stopp", "1.017")
    assert len(points([first, second], "", pages)) == 1
    second.function_text = "Schalten"
    second.dpt = first.dpt
    assert len(points([first, second], "", pages)) == 2
    pages.names["a"] = "Desk"
    assert points([first], "Channel A", pages)[0]["label"] == "Channel A · Desk"
    assert points([first], "Channel A (Desk)", pages)[0]["label"] == "Channel A (Desk)"


@pytest.mark.parametrize(
    ("source", "target", "fit"),
    [
        (("Status", "1.011"), ("Switching - Status", "1.001"), "fits"),
        (("Inverted status", "1.011"), ("Status", "1.001"), "possible"),
        (("Status upper position", "1.011"), ("Status", "1.001"), "possible"),
        (("Status", "1.011"), ("Switch", "1.001"), "check"),
        (("Switch", "1.001"), ("Shutter up/down", "1.008"), "possible"),
        (("Toggle", "1.001"), ("Switch", "1.001"), "fits"),
        (("Dimmen absolut", "5.001"), ("Absolute Position", "5.001"), "check"),
        (("Switch", "1.001"), ("Absolute Position", "5.001"), "no"),
    ],
)
def test_fit(source: tuple[str, str], target: tuple[str, str], fit: str) -> None:
    a = object_view(obj(1, "A", *source, "T"), [])
    b = object_view(obj(2, "B", *target), [])
    assert conflict(a, b)[0] == fit


def test_table_and_ambiguous_names() -> None:
    from xknxeditor.namespaces.intermediate.parameter_block_layout_t import (
        ParameterBlockLayout,
    )
    from xknxeditor.prod.parser_v2 import ui

    pages = Pages()
    pages.visit(
        [
            ui.UiParameterBlock(
                "p",
                (
                    ui.UiParameter("a", "_internal", "", ui.TextWidget(), cell="1,1"),
                    ui.UiParameter("b", "", "", ui.TextWidget(), cell="2,2"),
                    ui.UiParameter("c", "Beschreibung", "Desk", ui.TextWidget()),
                    ui.UiParameter("d", "Beschreibung", "", ui.TextWidget()),
                ),
                layout=ParameterBlockLayout.TABLE,
                row_labels=("K1",),
                column_headers=("Use",),
            )
        ]
    )
    assert not pages.names
    assert pages.rows["p"][0]["label"] == "K1 · Use"
    assert not pages.rows["p"][1]["editable"]


def test_hint_and_override() -> None:
    o = obj(1, "DPT_1.001", "Switch", "")
    o.object_size = "1 Bit"
    for name in ("DPST-1-1", "DPT 1.001", "DPT_1.001"):
        o.name = name
        v = object_view(o, [], {"1.001": "1 Bit"})
        assert v["dpt_from_text"] and v["dpt"] == "1.001" and not o.dpt.major
        assert not object_view(o, [], {"1.001": "1 Byte"})["dpt_from_text"]
    o.name += " DPT 1.011"
    assert not object_view(o, [], {"1.001": "1 Bit"})["dpt_from_text"]
    o.name = o.text_override = "Control_ DPT_1.001"
    assert not object_view(o, [], {"1.001": "1 Bit"})["dpt_from_text"]
    o.dpt = dpt_from_token("1.001")
    o.function_text = o.function_text_override = "Switch"
    assert role(o) == "unknown"


def test_duplicate_labels() -> None:
    d = Device(1, "Gateway", None, "")
    d.native_objects = [
        obj(i, f"[S{i}.1] ... - Input", "Switching - Setting") for i in [1, 2]
    ]
    d.native_modules = [
        ComObjectModule(str(i), "[1] ...", None, frozenset({str(i)})) for i in [1, 2]
    ]
    assert len({p["label"] for p in group(d, Pages(), "", {})}) == 2
