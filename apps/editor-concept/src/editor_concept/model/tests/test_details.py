"""Name, description, comment and room of an element, edited as one step."""

import threading
from collections.abc import Callable
from time import monotonic, sleep

import pytest

from editor_concept import contract as c
from editor_concept.errors import ApiError
from editor_concept.model import Model
from editor_concept.model.tests.model_support import loaded
from xknxeditor.proj import ProjectWriteError, WriteProblem
from xknxeditor.proj.core.rich_text import Span, parse_rich_text, rich_text_rtf

COMMENT = "Küche: größer\n\nzweite Zeile {x} \\ 🙂"


def device_of(m: Model) -> int:
    return loaded(m)[0]["device_id"]


def add_room(m: Model, name: str = "Hall") -> int:
    building = m.tree()["spaces"][0]["id"]
    room = m.p.create_space(building, "Room", name)
    assert room is not None
    return room


def shown(m: Model, kind: str, id: int) -> tuple[str, str, str]:
    if kind == "device":
        d = m.device(id)
        return d["card"]["name"], d["description"], d["comment"]
    if kind == "space":
        s = m.space(id)
        return s["name"], s["description"], s["comment"]
    g = m.group_address(id)
    return g["address"]["name"], g["description"], g["comment"]


def effective(m: Model) -> int:
    return sum(not step.reverted for step in m.p.history())


def error(call: Callable[[], object]) -> ApiError:
    with pytest.raises(ApiError) as err:
        call()
    return err.value


@pytest.mark.parametrize("kind", ["device", "space", "group_address"])
def test_each_text_and_all_together(
    model: Model, kind: c.DetailsKind, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = model
    monkeypatch.setattr("xknxeditor.app.i18n._current_locale", "de")
    if kind == "device":
        id = device_of(m)
    elif kind == "space":
        id = m.tree()["spaces"][0]["id"]
    else:
        made = m.p.create_group_address("1/1/1", "Licht")
        assert made
        id = made
    before = shown(m, kind, id)
    assert before[1:] == ("", "")
    for index, edit in enumerate(
        [
            c.Details(revision=m.revision, kind=kind, id=id, name=" Süd "),
            c.Details(revision=m.revision, kind=kind, id=id, description="Größe"),
            c.Details(revision=m.revision, kind=kind, id=id, comment=COMMENT),
        ]
    ):
        steps = effective(m)
        edit["revision"] = m.revision
        result = m.details(edit)
        assert result["revision"] == m.revision
        assert result["step"] and not result["step"].startswith("Set")
        assert effective(m) == steps + 1
        expected = list(before)
        expected[index] = ["Süd", "Größe", COMMENT][index]
        assert shown(m, kind, id) == tuple(expected)
        m.undo(m.revision)
        assert shown(m, kind, id) == before
    every = c.Details(
        revision=m.revision,
        kind=kind,
        id=id,
        name="Süd",
        description="Größe",
        comment=COMMENT.replace("\n", "\r\n"),
    )
    steps = effective(m)
    result = m.details(every)
    assert result["step"] == f"Details von „{before[0]}“ ändern"
    assert effective(m) == steps + 1
    assert shown(m, kind, id) == ("Süd", "Größe", COMMENT)
    assert error(lambda: m.details(every)).code == "stale"
    m.undo(m.revision)
    assert shown(m, kind, id) == before
    m.redo(m.revision)
    assert shown(m, kind, id) == ("Süd", "Größe", COMMENT)
    m.details(c.Details(revision=m.revision, kind=kind, id=id, comment=""))
    assert shown(m, kind, id)[2] == ""


def test_move_device(model: Model) -> None:
    m = model
    id, hall = device_of(m), add_room(m)
    assert m.device(id)["space_id"] is None
    assert id in [n["id"] for n in m.tree()["unplaced"]]
    views = [m.parameters(id, p["id"]) for p in m.device(id)["pages"]]
    page, row = next(
        (view, p)
        for view in views
        for p in view["parameters"]
        if p["editable"] and p["choices"]
    )
    value = next(o["value"] for o in row["choices"] if o["value"] != row["value"])
    m.edit_parameter(
        id,
        c.ParameterEdit(
            revision=m.revision,
            ref_id=row["ref_id"],
            value=value,
            confirm_lost_links=True,
        ),
    )
    end = monotonic() + 10
    while not m.device(id)["card"]["loaded"] and monotonic() < end:
        m.poll()
        sleep(0.01)
    obj = m.device(id)["points"][0]["objects"][0]["id"]
    ga = m.p.create_group_address("1/1/1", "Light")
    assert ga and m.p.link_com_object_to_ga(obj, ga) is not None
    before = m.device(id)
    parameters = m.parameters(id, page["page"])["parameters"]
    links = [o["links"] for pt in before["points"] for o in pt["objects"]]
    assert any(links)

    m.details(
        c.Details(
            revision=m.revision, kind="device", id=id, name="Moved", space_id=hall
        )
    )
    after = m.device(id)
    assert after["space_id"] == hall
    assert after["path"][-1] == "Hall"
    assert {pt["space"] for pt in after["points"]} == {"Hall"}
    assert [o["links"] for pt in after["points"] for o in pt["objects"]] == links
    assert m.parameters(id, page["page"])["parameters"] == parameters
    assert [d["name"] for d in m.space(hall)["devices"]] == ["Moved"]
    assert id not in [n["id"] for n in m.tree()["unplaced"]]
    assert any("Hall" in hit["context"] for hit in m.search("Moved"))

    m.undo(m.revision)
    assert m.device(id)["space_id"] is None
    assert m.device(id)["card"]["name"] == before["card"]["name"]
    m.redo(m.revision)
    assert m.device(id)["space_id"] == hall
    result = m.details(
        c.Details(revision=m.revision, kind="device", id=id, space_id=None)
    )
    assert result["step"]
    assert m.device(id)["space_id"] is None
    assert m.space(hall)["devices"] == []


def test_refused_room_changes_nothing(model: Model) -> None:
    m = model
    id, building = device_of(m), m.tree()["spaces"][0]["id"]
    m.details(c.Details(revision=m.revision, kind="device", id=id, description="Old"))
    m.undo(m.revision)
    before, revision, history = m.device(id), m.revision, m.p.history()
    reason = m.p.set_device_space(id, building)
    refusal = error(
        lambda: m.details(
            c.Details(
                revision=revision,
                kind="device",
                id=id,
                name="New",
                description="New",
                comment="New",
                space_id=building,
            )
        )
    )
    assert (refusal.status, refusal.code, refusal.text) == (422, "refused", reason)
    assert (m.device(id), m.revision, m.p.history()) == (before, revision, history)
    # The step undone before can still be made again.
    m.redo(revision)
    assert m.device(id)["description"] == "Old"


def test_failed_save_keeps_the_shown_name(
    model: Model, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = model
    id = device_of(m)
    before = m.device(id)
    names = {pt["device_name"] for pt in before["points"]}

    def fail(*_: object) -> None:
        raise ProjectWriteError(WriteProblem.FULL, "disk full")

    with monkeypatch.context() as patch:
        patch.setattr("xknxeditor.proj.core.event_store.EventStore._store_as_one", fail)
        edit = c.Details(
            revision=m.revision, kind="device", id=id, name="New", description="New"
        )
        assert error(lambda: m.details(edit)).text == "disk full"
    assert m.device(id) == before
    assert {pt["device_name"] for pt in m.points(device=id)} == names
    device = m.p.find_device_by_node_id(id)
    assert device and (device.name, device.description) == (
        before["card"]["name"],
        before["description"],
    )


def test_refused_edits(model: Model) -> None:
    m = model
    id, building = device_of(m), m.tree()["spaces"][0]["id"]
    revision = m.revision
    name = m.device(id)["card"]["name"]
    cases: list[tuple[c.Details, str]] = [
        (c.Details(revision=revision, kind="device", id=id), "refused"),
        (c.Details(revision=revision, kind="device", id=id, name="  "), "refused"),
        (
            c.Details(
                revision=revision,
                kind="device",
                id=id,
                name=name,
                description="",
                comment="",
                space_id=None,
            ),
            "refused",
        ),
        (
            c.Details(
                revision=revision, kind="space", id=building, name="X", space_id=None
            ),
            "refused",
        ),
        (
            c.Details(
                revision=revision, kind="device", id=id, name="X", space_id=99999
            ),
            "not_found",
        ),
        (c.Details(revision=revision, kind="device", id=99999, name="X"), "not_found"),
        (c.Details(revision=revision, kind="space", id=99999, name="X"), "not_found"),
        (
            c.Details(revision=revision, kind="group_address", id=99999, name="X"),
            "not_found",
        ),
    ]
    for edit, code in cases:
        refusal = error(lambda edit=edit: m.details(edit))
        assert refusal.code == code, edit
        assert refusal.text
    assert m.revision == revision
    assert m.device(id)["card"]["name"] == name


def test_formatted_comment(model: Model) -> None:
    m = model
    id = device_of(m)
    formatted = ((Span("Achtung", bold=True), Span(" Süd")), (Span("zwei"),))
    m.p.set_comment("device", id, rich_text_rtf(formatted))
    view = m.device(id)
    assert (view["comment"], view["comment_formatted"]) == ("Achtung Süd\nzwei", True)
    # Sending the same text back must not drop its formatting.
    m.details(
        c.Details(
            revision=m.revision,
            kind="device",
            id=id,
            comment=view["comment"],
            description="Changed",
        )
    )
    assert parse_rich_text(m.p.comment("device", id) or "") == formatted
    m.details(c.Details(revision=m.revision, kind="device", id=id, comment="plain"))
    view = m.device(id)
    assert (view["comment"], view["comment_formatted"]) == ("plain", False)
    # A text that looks like RTF is text.
    m.details(
        c.Details(revision=m.revision, kind="device", id=id, comment="{\\rtf1 x}")
    )
    assert m.device(id)["comment"] == "{\\rtf1 x}"


@pytest.mark.parametrize(
    ("body", "text", "formatted"),
    [
        ("{\\cf1 red}", "red", True),
        ("{\\highlight2 marked}", "marked", True),
        ("{\\strike gone}", "gone", True),
        ("a\\super 2", "a2", True),
        ("\\qc middle", "middle", True),
        ("\\trowd a\\cell b\\cell\\row", "ab", True),
        (
            '{\\field{\\*\\fldinst HYPERLINK "http://x"}{\\fldrslt link}}',
            "link",
            True,
        ),
        ("{\\cf0\\strike0\\ql plain}", "plain", False),
        # Text that only looks like a control word.
        ("\\\\cf1 \\\\strike", "\\cf1 \\strike", False),
    ],
)
def test_formatting_of_other_tools(
    model: Model, body: str, text: str, formatted: bool
) -> None:
    id = device_of(model)
    model.p.set_comment("device", id, "{\\rtf1\\ansi " + body + "\\par}")
    view = model.device(id)
    assert (view["comment"], view["comment_formatted"]) == (text, formatted)


def test_comment_while_the_project_is_held(model: Model) -> None:
    m = model
    id = device_of(m)
    m.details(c.Details(revision=m.revision, kind="device", id=id, comment="kept"))
    m.device(id)
    held, release = threading.Event(), threading.Event()

    def hold() -> None:
        with m.p.io_lock:
            held.set()
            release.wait(10)

    thread = threading.Thread(target=hold)
    thread.start()
    try:
        assert held.wait(10)
        assert error(lambda: m.device(id)).status == 423
    finally:
        release.set()
        thread.join()
    assert m.device(id)["comment"] == "kept"


def test_second_session_and_rooms(model: Model) -> None:
    """Another client's edit shows without a request through this model."""
    m, other = model, Model(model.runtime)
    id, hall = device_of(m), add_room(m)
    assert other.device(id)["comment"] == ""
    m.details(
        c.Details(
            revision=m.revision, kind="device", id=id, comment="new", space_id=hall
        )
    )
    view = other.device(id)
    assert (view["comment"], view["space_id"]) == ("new", hall)
    building = other.tree()["spaces"][0]
    room = building["children"][0]
    assert (building["holds_devices"], room["holds_devices"]) == (False, True)
    assert [n["holds_devices"] for n in room["children"]] == [False]
    assert [n["holds_devices"] for n in other.tree()["unplaced"]] == [False]


def test_tree_device_texts(model: Model) -> None:
    id = device_of(model)
    model.details(
        c.Details(
            revision=model.revision, kind="device", id=id, description="Flur links"
        )
    )
    leaf = next(n for n in model.tree()["unplaced"] if n["id"] == id)
    assert leaf["description"] == "Flur links"
    assert model.search("Flur links")[0]["id"] == str(id)
    assert leaf["product"] == model.device(id)["card"]["product"]
