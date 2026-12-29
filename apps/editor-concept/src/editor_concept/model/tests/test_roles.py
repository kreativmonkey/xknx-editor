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
        ("Zeit", "Empfangen", "10.001", "WTU", "value"),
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
        ("Anzeige", "Status für Anzeige", "2.001", "WT", "status"),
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
        (("Setpoint shift", "1.007"), ("Slats adjustment / Stop", "1.007"), "check"),
        (("Sollwertverschiebung", "1.007"), ("Stopp", "1.007"), "check"),
        (("Switch", "1.001"), ("Stop", "1.001"), "check"),
        (("Stopp", "1.001"), ("Schalten", "1.001"), "check"),
        (("Button 2: Output", "1.001"), ("Switch", "1.001"), "fits"),
        (("Stop", "1.007"), ("Lamelleneinstellung / Stopp", "1.007"), "fits"),
        (("Dimmen absolut", "5.001"), ("Absolute Position", "5.001"), "check"),
        (("Switch", "1.001"), ("Absolute Position", "5.001"), "no"),
    ],
)
def test_fit(source: tuple[str, str], target: tuple[str, str], fit: str) -> None:
    a = object_view(obj(1, "A", *source, "T"), [])
    b = object_view(obj(2, "B", *target), [])
    assert conflict(a, b)[0] == fit


@pytest.mark.parametrize("size", ["", "Variable", "LegacyVarData", "1 Bit", "1 Byte"])
@pytest.mark.parametrize("source", [False, True])
def test_fit_only_rejects_mismatched_fixed_sizes(size: str, source: bool) -> None:
    a = object_view(obj(1, "A", "Switch", flags="T"), [])
    b = object_view(obj(2, "B", "Switch"), [])
    (a if source else b)["size"] = size
    fit, reason = conflict(a, b)
    if size == "1 Byte":
        assert (fit, reason) == ("no", "Different object sizes.")
    else:
        assert (fit, reason) == ("fits", "")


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
    # A cell outside the declared rows lands in the last one.
    assert pages.rows["p"][1]["label"] == "K1"
    pages.visit([ui.UiParameter("e", "", "", ui.TextWidget())])
    assert not pages.rows["general"][0]["editable"]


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


def test_unit_pairing_and_safety() -> None:
    pts = points(
        [
            obj(1, "Control_ AC On/Off [DPT_1.001 - 1bit]", "On", "1.001", "WT"),
            obj(2, "Status_ On/Off [DPT_1.011 - 1bit]", "On", "1.011", "RT"),
            obj(3, "Status_ In1 - Dimming", "Fahren", "3.007", "T"),
            obj(4, "Control_ Block remote", "Values", "1.003", "WT"),
        ],
        "",
    )
    assert pts[0]["functions"][0]["objects"] == [1, 2]
    assert pts[1]["main_source_id"] == 3
    assert pts[0]["objects"][-1]["role"] == "lock"
    p = points(
        [
            obj(1, "F1:", "Schalten", flags="WT"),
            obj(2, "F1:", "Prozentwert", "5.001", "T"),
        ]
    )[0]
    assert p["main_source_id"] == p["main_target_id"] == 1


def test_multiple_roles_ambiguous_pairing() -> None:
    p = points(
        [
            obj(1, "Lamp", "Control"),
            obj(2, "Lamp", "Control"),
            obj(3, "Lamp", "Status", flags="T"),
        ],
        "",
    )[0]
    assert all(len(f["objects"]) == 1 for f in p["functions"])
    assert p["main_target_id"] is None


def test_additional_patterns() -> None:
    for name in ("Status LED", "LED Grün"):
        pts = points([obj(1, "Button", "Toggle", flags="T"), obj(2, name, "Switch")])
        assert pts[0]["objects"][1]["role"] == "other"
    for text in ("Präsenzmeldung (Bit)", "Bewegungsmeldung", "Presence detection"):
        assert role(obj(1, "Detector", text, flags="T")) == "command"
    for text in ("Wertgeber", "Setpoint", "Threshold", "Limit", "Schwellwert"):
        assert role(obj(1, text, "Temperature", "9.001", "RT")) == "unknown"
    for text in ("Lock status", "Sperrstatus"):
        assert role(obj(1, "Statuselement 1", text, "1.003")) == "status"
    for text in ("Status for toggle", "Status für Umschaltung"):
        assert role(obj(1, "F1:", text, "1.011", "WT")) == "status"
    assert role(obj(1, "Temperature", "Sensor", "9.001", "W")) == "unknown"


@pytest.mark.parametrize(
    ("package", "fixture", "expected"),
    [
        (
            "download",
            "systemb",
            [("unit", "status command status command status status")],
        ),
        ("prod", "fan_coil", [("channel", "unknown")]),
        (
            "prod",
            "object_tree",
            [("channel", "unknown unknown unknown"), ("central", "unknown")],
        ),
        ("prod", "padded_ids", [("channel", "unknown")] * 3),
        ("prod", "variable_object_size", [("other", "unknown unknown unknown")]),
    ],
)
def test_application_regressions(
    package: str, fixture: str, expected: list[tuple[str, str]]
) -> None:
    import re
    from pathlib import Path

    from xknxeditor.prod.application import parse_application_xml

    root = Path(__file__).resolve().parents[6]
    data = (
        root / f"packages/{package}/tests/fixtures/{fixture}_application.xml"
    ).read_bytes()
    manufacturer = re.search(rb'<Manufacturer RefId="(M-\w+)"', data)
    assert manufacturer
    app = parse_application_xml(data, manufacturer[1].decode())[0]
    d = Device(1, "", app, "")
    for i, o in enumerate(d.get_visible_com_objects(), start=1):
        o.db_id = i
    pages = Pages()
    pages.visit(d.get_ui())
    pts = group(d, pages, "", {})
    assert [
        (p["kind"], " ".join(o["role"] for o in p["objects"])) for p in pts
    ] == expected
    for p in pts:
        assert p["main_source_id"] is p["main_target_id"] is None
        assert sorted(i for f in p["functions"] for i in f["objects"]) == sorted(
            o["id"] for o in p["objects"]
        )


def test_direction_overrides_and_measurements() -> None:
    for name in ("PM 2: Schalten 1", "LED Grün", "Control_ On/Off"):
        o = obj(1, name, "Output", flags="T")
        o.text_override = name
        assert role(o) == "unknown"
    assert role(obj(1, "Control_ Reset", "Setpoint reset", "1.010", "WT")) == "unknown"
    assert role(obj(1, "Control_ Sensor", "Sensor input", "9.001", "WT")) == "value"
    assert role(obj(1, "Control_ Lock remote", "Values", "1.001", "WT")) == "lock"
    for text in ("Alarm", "Bit Alarm", "Frostalarm Status"):
        assert role(obj(1, "Central", text, "1.005")) == "unknown"
    assert role(obj(1, "Switch", "Status request")) == "unknown"
    assert role(obj(1, "Controller", "Temperatur", "9.001", "T")) == "unknown"


def test_unit_counterexamples() -> None:
    assert (
        len(
            points([obj(1, "Channel A", "Control"), obj(2, "Channel B", "Control")], "")
        )
        == 2
    )
    pts = points(
        [
            obj(1, "Control_ On/Off", "Control", flags="WT"),
            obj(2, "Status_ In1 - Switching", "Values", flags="T"),
        ],
        "",
    )
    assert [pt["kind"] for pt in pts] == ["unit", "channel"]
    assert pts[0]["side"] == "load" and pts[1]["side"] == "control"
    assert (
        points([obj(1, "Zentrale Funktion", "Schalten")], "Kanal A")[0]["kind"]
        == "channel"
    )
    assert (
        points([obj(1, "Allgemein", "Schalten")], "General")[0]["main_target_id"]
        is None
    )


def test_plain_status_only_and_dimming() -> None:
    for text in (
        "Status",
        "Schalten - Status",
        "Schaltstatus",
        "Rückmeldung Schalten",
        "Switching - Status",
    ):
        src = object_view(obj(1, "A", text, "1.011", "T"), [])
        dst = object_view(obj(2, "B", "Status Aktorkanal"), [])
        assert conflict(src, dst)[0] == "fits"
    a = object_view(obj(1, "A", "Temperature", "9.001", "RT"), [])
    b = object_view(obj(2, "B", "Sensor input", "9.002"), [])
    assert conflict(a, b)[0] == "possible" and "unit" in conflict(a, b)[1].lower()


def test_single_channel_ties_and_repeated_prefixes() -> None:
    for name in ("PM", "Zähler", "Counter"):
        pt = points(
            [
                obj(i, f"{name} {i // 2}: Schalten 1", "Output", flags="T")
                for i in range(2, 6)
            ],
            "Operation",
        )
        assert [p["label"] for p in pt] == [f"{name} 1", f"{name} 2"]
    ks = points(
        [
            obj(1, "Taste 1 kurz", "Schalten", flags="T"),
            obj(2, "Taste 1 lang", "Schalten", flags="T"),
            obj(3, "Taste 2 kurz", "Schalten", flags="T"),
            obj(4, "Taste 2 lang", "Schalten", flags="T"),
        ],
        "Tasten",
    )
    assert len(ks) == 2 and all(pt["main_source_id"] is None for pt in ks)


def test_contradictory_directions_stay_unknown() -> None:
    assert role(obj(1, "Control_ Wrong", "Status", flags="WT")) != "command"
    assert role(obj(1, "Status_ Wrong", "Control", flags="WT")) == "unknown"
    assert role(obj(1, "Status_ In1 - Switching", "Input", flags="W")) == "unknown"
    assert role(obj(1, "Lamp", "Switching - Setting", flags="T")) == "unknown"
    assert role(obj(1, "Day", "Voltage", "1.002", "WT")) == "unknown"


def test_extension_is_not_a_main_command() -> None:
    for label in ("Extension input", "Nebenstelleneingang"):
        assert points([obj(1, label, "Switch")])[0]["main_target_id"] is None


def test_direction_pair_label_and_ambiguity() -> None:
    pt = points(
        [obj(1, "Channel A:", "Switch"), obj(2, "Channel A:", "Status", "1.011", "T")]
    )[0]
    assert pt["functions"] == [{"label": "Switch", "objects": [1, 2]}]
    unit = points(
        [
            obj(1, "Control_ Lock", "Start", "1.003", "WT"),
            obj(2, "Status_ Lock", "Value", "1.003", "T"),
        ],
        "",
    )[0]
    assert unit["functions"] == [{"label": "Lock", "objects": [1, 2]}]
    assert unit["main_source_id"] is unit["main_target_id"] is None
    pt = points(
        [
            obj(1, "Sensor", "Control"),
            obj(2, "Sensor", "Status", flags="T"),
            obj(3, "Sensor", "Other"),
        ],
        "",
    )[0]
    assert len(pt["functions"]) == 3


def test_exact_hint_syntax() -> None:
    for name in ("DPST-1.001", "DPT_1-1", "DPT 1.1", "DPT_1.001x"):
        o = obj(1, name, "Switch", "")
        o.object_size = "1 Bit"
        assert not object_view(o, [], {"1.001": "1 Bit"})["dpt_from_text"]


def test_no_input_from_a_user_label() -> None:
    from editor_concept.model.recognition import fixed

    assert fixed("{{0}}", "PM 1: Schalten") == ""
    assert fixed("{{0:...}} - Output", "LED 2 - Output") == " - Output"
    assert fixed("F{{ChNo}}: {{0}}", "F1: Central") == "F1: "
    assert fixed("{{0}}: Schalten", "PM 1: Schalten") == ": Schalten"
    assert fixed("{{0:Counter 3}}: Switch", "Kitchen: Switch") == ": Switch"


def test_climate_wired_bidirectional_input_is_a_source() -> None:
    pts = points(
        [
            obj(1, "Control_ On/Off", "0-Off;1-On", flags="WT"),
            obj(2, "Status_ In1 - Switching", "0-Off;1-On", flags="WT"),
        ],
        "",
    )
    assert pts[0]["side"] == "load" and pts[0]["main_source_id"] is None
    assert pts[1]["side"] == "control" and pts[1]["main_source_id"] == 2


@pytest.mark.parametrize(
    ("channel", "suffixes"),
    [
        ("Light channel 1", ["Input", "Output 1", "Output 2 (additional)", "Status"]),
        ("Lichtkanal 1", ["Eingang", "Ausgang 1", "Ausgang 2 (Zusatz)", "Status"]),
    ],
)
def test_channel_identity(channel: str, suffixes: list[str]) -> None:
    pages = Pages(
        objects={str(i): str(i) for i in range(4)},
        labels={str(i): f"Page {i}" for i in range(4)},
    )
    objects = [
        obj(i, f"{channel} - {suffix}", str(i)) for i, suffix in enumerate(suffixes)
    ]
    (pt,) = points(objects, "", pages)
    assert pt["label"] == channel and len(pt["objects"]) == 4
    objects[1].function_text = objects[0].function_text
    assert len(points(objects, "", pages)) > 1


def test_rendered_channel_and_central_names() -> None:
    for name, label in [
        ("Kanal A: Sofa", "Kanal A: Sofa"),
        ("Channel B: ", "Channel B"),
        ("Zentralfunktion 1 () - Eingang", "Zentralfunktion 1 - Eingang"),
        ("Central function 2 (Lounge) - Input", "Central function 2 (Lounge) - Input"),
    ]:
        assert points([obj(1, name, "Switch")], "")[0]["label"] == label


@pytest.mark.parametrize(
    ("name", "text", "dpt", "flags", "expected"),
    [
        ("K 1 - Input", "Door/window status - Disabling", "1.003", "WU", "lock"),
        ("K 1 - Input", "Switching - Disabling", "1.003", "WU", "lock"),
        ("K 1", "Tür-/Fensterstatus - Sperren", "1.003", "WU", "lock"),
        ("F1:", "Send status", "1.001", "T", "command"),
        ("F{{ChNo}}: {{0}}", "Zustand senden", "1.001", "T", "command"),
        ("Patsch-Taste", "Zustand senden", "1.001", "T", "command"),
        ("Slap-button", "Send status", "1.001", "T", "command"),
        ("Button left", "Send state", "1.011", "RT", "unknown"),
        ("Taste rechts", "Zustand senden", "1.011", "RT", "unknown"),
        ("In Betrieb", "Status senden", "1.011", "RT", "status"),
        ("Operation", "Send status", "1.011", "RT", "status"),
        ("Control_ Ambient Temp", "ºC", "9.001", "WT", "value"),
        ("Control_ Window Contact Status", "0-Open", "1.009", "WT", "value"),
        ("Control_ Lock Remote Control", "0-Unlock", "1.002", "WT", "lock"),
        ("Control_ Disable Input 1", "0-False", "1.002", "WT", "lock"),
        ("Control_ Today", "Today's date", "11.001", "WT", "value"),
        ("Control_ Setpoint Temp", "ºC", "9.001", "WT", "command"),
    ],
)
def test_direction_exceptions(
    name: str, text: str, dpt: str, flags: str, expected: str
) -> None:
    assert role(obj(1, name, text, dpt, flags)) == expected


@pytest.mark.parametrize(
    ("name", "text", "dpt"),
    [
        ("Central function", "Outdoor temperature", "9.001"),
        ("Kanal A", "Außentemperatur", "9.001"),
        ("External", "Brightness", "9.004"),
        ("Helligkeit", "Messwert", "9.004"),
        ("Date", "Receive current value", "11.001"),
        ("Uhrzeit", "Empfangen", "10.001"),
        ("Time/Date", "Receive current values", "19.001"),
    ],
)
def test_value_inputs(name: str, text: str, dpt: str) -> None:
    output = object_view(obj(1, "Sensor", "Sensor", dpt, "RT"), [])
    for flags in ("W", "WTU"):
        target = object_view(obj(2, name, text, dpt, flags), [])
        assert target["role"] == "value"
        assert conflict(output, target)[0] == "fits"
        assert conflict(target, object_view(obj(3, name, text, dpt), []))[0] != "fits"


def test_input_as_source() -> None:
    for text, dpt in [
        ("Day/Night", "1.002"),
        ("Status for display", "1.011"),
        ("Control", "1.001"),
    ]:
        a = object_view(obj(1, "A", text, dpt, "WTU"), [])
        b = object_view(obj(2, "A", text, dpt, "WTU"), [])
        assert conflict(a, b)[0] != "fits"
    assert role(obj(1, "Temperature", "Setpoint", "9.001", "W")) == "unknown"
    assert role(obj(1, "Brightness", "Threshold", "9.004", "W")) == "unknown"


@pytest.mark.parametrize(
    ("text", "dpt", "expected"),
    [
        ("Stopp / Lamellen Auf/Zu", "1.009", "command"),
        ("Stop / Slats Open/Close", "1.009", "command"),
        ("Lamelleneinstellung / Stopp", "1.007", "command"),
        ("Stopp", "1.017", "command"),
        ("Scene", "18.001", "other"),
        ("Szene", "17.001", "other"),
        ("Setpoint shift", "1.007", "command"),
        ("Sollwertverschiebung", "1.007", "command"),
        ("Taster 3: Ausgang", "1.001", "command"),
        ("Button 2: Output", "1.001", "command"),
        ("Logic 2: Output", "1.001", "unknown"),
        ("Logik 2: Ausgang", "1.001", "unknown"),
        ("Taster 2: Ausgang", "5.001", "unknown"),
    ],
)
def test_button_output(text: str, dpt: str, expected: str) -> None:
    assert role(obj(1, "{{0}}", text, dpt, "T")) == expected


def test_channel_feedback_pairs() -> None:
    objects = [
        obj(1, "A", "Switch"),
        obj(2, "A", "Status", "1.011", "RT"),
        obj(3, "A", "Active power", "14.056", "RT"),
        obj(4, "A", "Absolute Position", "5.001"),
        obj(5, "A", "Status aktuelle Position", "5.001", "T"),
        obj(6, "A", "Absolute position of slats", "5.001"),
        obj(7, "A", "Status cur. position of slats", "5.001", "T"),
        obj(8, "A", "Status upper position", "1.011", "T"),
    ]
    funcs = points(objects)[0]["functions"]
    assert {tuple(f["objects"]) for f in funcs} == {(1, 2), (3,), (4, 5), (6, 7), (8,)}
    objects.append(obj(9, "A", "Schaltstatus", "1.011", "T"))
    assert [1, 2] not in [f["objects"] for f in points(objects)[0]["functions"]]
    objects[4].object_size = "2 Bytes"
    assert [4, 5] not in [f["objects"] for f in points(objects)[0]["functions"]]
    assert len(points([objects[0], objects[7]])[0]["functions"]) == 2


def test_unit_total_and_central() -> None:
    (unit,) = points(
        [
            obj(1, "Control_ On/Off", "Control"),
            obj(2, "Status_ Total energy", "Energy", "13.010", "RT"),
            obj(3, "Status_ Central", "Status", "1.011", "T"),
        ],
        "",
    )
    assert unit["kind"] == "unit" and len(unit["objects"]) == 3


def test_wired_input_has_no_main_target() -> None:
    (pt,) = points([obj(1, "Status_ In1 - Switching", "Values", flags="WT")], "")
    assert pt["main_source_id"] == 1 and pt["main_target_id"] is None


@pytest.mark.parametrize(
    ("name", "text", "dpt", "flags", "expected"),
    [
        ("Channel A", "Zähler: Leistung (Wh)", "13.010", "RWT", "value"),
        ("Meter", "Energy", "13.010", "RWT", "value"),
        ("A", "Rückmeldung Betriebsstunden", "7.007", "RT", "value"),
        ("A", "Operating hours feedback", "7.007", "RT", "value"),
        ("F1:", "Status aktueller Sollwert", "9.001", "WTU", "status"),
        ("F1:", "Status heating/cooling", "1.100", "WTU", "status"),
        ("A", "Status request", "9.001", "WTU", "unknown"),
        ("A", "Energy", "13.010", "RWT", "unknown"),
    ],
)
def test_additional_reports(
    name: str, text: str, dpt: str, flags: str, expected: str
) -> None:
    assert role(obj(1, name, text, dpt, flags)) == expected


def test_central_duplicates_distinct() -> None:
    pages = Pages(objects={"1": "p", "2": "p"}, labels={"p": "General"})
    pts = points(
        [
            obj(1, "Central function", "Switch"),
            obj(2, "Central function", "Status", "1.011", "RT"),
        ],
        "",
        pages,
    )
    assert len({pt["label"] for pt in pts}) == 2


def test_additional_is_not_main() -> None:
    for label in ("Output 2 (additional)", "Ausgang 2 (Zusatz)"):
        pt = points(
            [
                obj(1, "Output 1", "Dimmen absolut", "5.001", "T"),
                obj(2, label, "Switch", flags="T"),
            ]
        )[0]
        assert pt["main_source_id"] == 1


@pytest.mark.parametrize(
    ("de", "en", "dpt", "flags", "expected"),
    [
        ("Jalousie Auf /Ab", "Blinds up/down", "1.008", "W", "command"),
        ("Prozentwert", "Percent value", "5.001", "T", "command"),
        ("Dimmen relativ", "Dimming relative", "3.007", "T", "command"),
        ("Referenzfahrt starten", "Start reference drive", "1.010", "W", "service"),
        ("Sperrobjekt", "Lock object", "1.003", "WTU", "lock"),
        (
            "Sperren - Aktivieren / Deaktivieren",
            "Disabling function - Activate / Deactivate",
            "1.003",
            "W",
            "lock",
        ),
    ],
)
def test_translation_pairs(
    de: str, en: str, dpt: str, flags: str, expected: str
) -> None:
    assert (
        role(obj(1, "A", de, dpt, flags))
        == role(obj(1, "A", en, dpt, flags))
        == expected
    )


def test_common_rendered_label_across_directions() -> None:
    for name in ("Light channel 1 (Desk)", "Lichtkanal 1: Tisch"):
        (pt,) = points(
            [
                obj(1, name + " - Input", "Block", "1.003"),
                obj(2, name + " - Output 1", "Switch", flags="T"),
            ],
            "",
        )
        assert pt["label"] == name


def test_repeated_general_page_uses_object_name() -> None:
    pages = Pages(
        objects={"1": "p1", "2": "p2"}, labels={"p1": "General", "p2": "General"}
    )
    pts = points([obj(1, "Gateway", "Status"), obj(2, "Lighting", "Status")], "", pages)
    assert [pt["label"] for pt in pts] == ["General · Gateway", "General · Lighting"]


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("Scene", "Input"),
        ("Szene", "Eingang"),
        ("Scene Group", "Main scene trigger"),
        ("Gruppe", "Szene abrufen"),
    ],
)
def test_scene_match(name: str, text: str) -> None:
    a = object_view(obj(1, "Key", "Scene", "18.001", "T"), [])
    b = object_view(obj(2, name, text, "17.001"), [])
    assert b["role"] == "other"
    fit, reason = conflict(a, b)
    assert fit == "possible" and "sav" in reason.lower()
    assert conflict(a, object_view(obj(2, name, text, "18.001"), []))[0] == "fits"
    assert role(obj(3, "Voltage exceedance", "Output", "17.001", "T")) == "unknown"
    override = obj(4, "Scene", "Output", "17.001", "T")
    override.text_override = "Scene"
    assert role(override) == "unknown"


@pytest.mark.parametrize(
    ("name", "text", "dpt"),
    [
        ("Uhrzeit", "Ausgang", "10.001"),
        ("Datum", "Ausgang", "11.001"),
        ("Uhrzeit/Datum", "Ausgang", "19.001"),
        ("Time", "Output", "10.001"),
        ("Date", "Output", "11.001"),
        ("Date / Time", "Output", "19.001"),
        ("Time/Date", "Output", "19.001"),
    ],
)
def test_clock_pairs(name: str, text: str, dpt: str) -> None:
    a = object_view(obj(1, name, text, dpt, "RT"), [])
    b = object_view(obj(2, name, "Input", dpt, "WTU"), [])
    assert a["role"] == "value"
    assert conflict(a, b)[0] == "fits"
    assert role(obj(3, "Button", "Output", dpt, "T")) == "unknown"


@pytest.mark.parametrize("text", ["Up / Down", "Auf/Ab", "Hoch/Runter"])
def test_move_input_subtype(text: str) -> None:
    assert role(obj(1, "Motor", text, "1.003")) == "command"
    assert role(obj(1, "Motor", text, "1.003", "T")) == "unknown"
    assert role(obj(1, "Motor", "Enable Up/Down", "1.003")) == "lock"
    assert role(obj(1, "Motor", text, "5.001")) == "unknown"


@pytest.mark.parametrize(
    ("name", "text"),
    [("Central function", "Voltage error"), ("Zentrale Funktion", "Spannungsfehler")],
)
def test_central_report(name: str, text: str) -> None:
    items = points([obj(1, name, text, "1.005", "RT"), obj(2, name, "Switch")], "")
    assert [pt["kind"] for pt in items] == ["other", "central"]
    assert items[0]["objects"][0]["id"] == 1


@pytest.mark.parametrize("text", ["Status Szene", "Status of scene"])
def test_scene_feedback(text: str) -> None:
    assert role(obj(1, "F1", text, "17.001", "WTU")) == "status"


def test_named_stop_output() -> None:
    a = object_view(obj(1, "Stop", "Output", "1.001", "T"), [])
    b = object_view(obj(2, "A", "Switch"), [])
    assert a["role"] == "command"
    assert conflict(a, b)[0] == "check"


def test_size_only_explains_check() -> None:
    a = object_view(obj(1, "Taste", "Auf/Ab", "1.008", "T"), [])
    b = object_view(obj(2, "Ausgang", "Behang Auf-Ab fahren"), [])
    b.update(dpt=None, role="unknown")
    fit, reason = conflict(a, b)
    assert fit == "check" and "DPT" in reason and "manuell" not in reason
    assert "manually" not in reason


@pytest.mark.parametrize(
    ("caption", "value", "expected"),
    [
        ("Zusatztext:", " Nord ", "Nord"),
        ("Additional text", "North", "North"),
        ("Additional text", "Default", None),
        ("Zusatztext", " ", None),
        ("Zusatztext", "desk", None),
        ("Zusatztext anzeigen", "North", None),
        ("Text", "North", None),
    ],
)
def test_additional_text(caption: str, value: str, expected: str | None) -> None:
    from xknxeditor.prod.parser_v2 import ui

    note = ui.UiParameter("n", caption, value, ui.TextWidget(), "Default")
    name = ui.UiParameter("c", "Description", "Desk", ui.TextWidget(), "")
    pages = Pages()
    pages.visit(
        [
            ui.UiTab(
                (name, ui.UiParameterBlock("p", (note,))), id="a", text="Channel A"
            ),
            ui.UiTab((name,), id="b", text="Channel B"),
            ui.UiTab((note, note), id="c", text="Channel C"),
        ]
    )
    point = points([obj(1, "Kanal A:", "Schalten")], pages=pages)[0]
    assert point.get("additional_text") == expected
    assert pages.roots[0].get("additional_text") == expected
    assert not any(p.get("additional_text") for p in pages.roots[1:])
