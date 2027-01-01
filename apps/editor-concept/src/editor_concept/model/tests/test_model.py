"""The browser's operations on a real project with the repository's Gira product."""

from pathlib import Path

import pytest

from editor_concept import contract as c
from editor_concept.errors import ApiError
from editor_concept.model import Model, common
from editor_concept.model.tests.model_support import (
    APP,
    FUNCTION,
    PRODUCT,
    loaded,
    request,
    single,
    token,
)
from xknxeditor.app.runtime import RuntimeHooks, build_runtime
from xknxeditor.prod import MasterData


def test_links(model: Model) -> None:
    m = model
    req = request(m)
    before = m.state()
    plan = m.preview(req)
    assert m.state() == before and not m.group_addresses()
    assert len(plan["rows"]) == 2 and all(len(r["added"]) == 2 for r in plan["rows"])
    key = token(plan)
    step = m.apply(key)
    assert m.state()["undo"] == step["step"]
    gas = m.group_addresses()
    assert [g["links"] for g in gas] == [2, 2]
    with pytest.raises(ApiError) as err:
        m.apply(key)
    assert err.value.code == "stale"
    m.undo(step["revision"])
    assert not m.group_addresses()
    m.redo(m.revision)
    assert m.group_addresses() == gas
    rem = c.RemovalRequest(
        revision=m.revision,
        links=[
            c.ObjectLink(object_id=obj, group_address_id=ga["id"])
            for obj, ga in zip(req["sources"], gas, strict=True)
        ],
    )
    plan = m.preview_removal(rem)
    assert all(len(r["others"]) == len(r["removed"]) == 1 for r in plan["rows"])
    m.apply(token(plan))
    assert [g["links"] for g in m.group_addresses()] == [1, 1]
    m.undo(m.revision)
    assert m.group_addresses() == gas
    with pytest.raises(ApiError) as err:
        m.preview_removal(rem)
    assert err.value.code == "stale"


def test_rename_and_history(model: Model) -> None:
    m = model
    node = m.tree()["spaces"][0]
    edit = c.Details(revision=m.revision, kind="space", id=node["id"], name="West wing")
    key = token(m.preview(request(m)))
    result = m.details(edit)
    assert m.space(node["id"])["name"] == "West wing"
    with pytest.raises(ApiError) as err:
        m.apply(key)
    assert err.value.code == "stale"
    with pytest.raises(ApiError):
        m.details(edit)
    with pytest.raises(ApiError):
        m.undo(edit["revision"])
    with pytest.raises(ApiError):
        m.redo(result["revision"])
    assert m.state()["revision"] == result["revision"]
    m.undo(result["revision"])
    assert m.space(node["id"])["name"] == node["name"]
    with pytest.raises(ApiError):
        m.redo(result["revision"])
    m.redo(m.revision)
    assert m.space(node["id"])["name"] == "West wing"


def test_parameters(model: Model) -> None:
    m = model
    device = loaded(m)[2]["device_id"]
    req = request(m)
    m.apply(token(m.preview(req)))
    loaded(m)
    before = m.group_addresses()
    edit = c.ParameterEdit(
        revision=m.revision, ref_id=FUNCTION, value="2", confirm_lost_links=False
    )
    with pytest.raises(ApiError) as err:
        m.edit_parameter(device, edit)
    assert err.value.code == "loses_links", err.value.text
    assert m.group_addresses() == before
    edit["confirm_lost_links"] = True
    m.edit_parameter(device, edit)
    assert m.group_addresses() != before
    with pytest.raises(ApiError) as err:
        m.edit_parameter(device, edit)
    assert err.value.code == "stale"
    m.undo(m.revision)
    assert m.group_addresses() == before


@pytest.mark.parametrize(
    ("value", "locale", "reason"),
    [
        ("99", "de", "„99“ steht nicht zur Auswahl."),
        ("99", "en", "“99” is not one of the choices."),
        ("viel", "de", "„viel“ ist keine ganze Zahl."),
        ("viel", "en", "“viel” is not a whole number."),
    ],
)
def test_refused_value(
    model: Model,
    monkeypatch: pytest.MonkeyPatch,
    value: str,
    locale: str,
    reason: str,
) -> None:
    device = loaded(model)[2]["device_id"]
    monkeypatch.setattr(common, "get_locale", lambda: locale)
    edit = c.ParameterEdit(
        revision=model.revision, ref_id=FUNCTION, value=value, confirm_lost_links=False
    )
    with pytest.raises(ApiError) as err:
        model.edit_parameter(device, edit)
    assert err.value.text == reason


@pytest.mark.parametrize(
    ("text", "german"),
    [
        ("value '1.5' is not a number", "„1.5“ ist keine Zahl."),
        ("value '300' outside 0..100", "Erlaubt sind Werte von 0 bis 100."),
        ("value '-9' outside -5.5..5.5", "Erlaubt sind Werte von -5.5 bis 5.5."),
        (
            "value 'a..b' does not match the required format",
            "„a..b“ hat nicht das verlangte Format.",
        ),
        ("text longer than 14 characters", "Höchstens 14 Zeichen sind erlaubt."),
        ("The device is locked", "The device is locked"),
    ],
)
def test_reasons(monkeypatch: pytest.MonkeyPatch, text: str, german: str) -> None:
    monkeypatch.setattr(common, "get_locale", lambda: "de")
    assert common.reason(text) == german


def test_refused(model: Model) -> None:
    m = model
    req = request(m)
    before = m.state()
    req["addresses"][1] = c.LinkTarget(kind="new", address="0/0/1")
    assert m.preview(req)["token"] is None
    with pytest.raises(ApiError):
        m.details(c.Details(kind="device", id=1, revision=m.revision, name=" "))
    with pytest.raises(ApiError):
        m.edit_parameter(
            1,
            c.ParameterEdit(
                revision=m.revision,
                ref_id=FUNCTION,
                value="invalid",
                confirm_lost_links=True,
            ),
        )
    assert m.state() == before
    assert not m.group_addresses()


def test_views(model: Model) -> None:
    m = model
    pt = loaded(m)[0]
    assert m.device(pt["device_id"])["pages"]
    assert m.parameters(pt["device_id"])["parameters"]
    assert m.search("switch kithcen")[0]["kind"] == "device"
    assert pt["device_address"] and m.search(pt["device_address"])[0]["exact"]
    source, target = request(m)["sources"], request(m)["targets"]
    assert len(m.candidates(source)) == 6
    # Seen from the target it is the same pair with the same rating.
    there = {x["object_id"]: x for x in m.candidates(source)}[target[0]]
    back = {x["object_id"]: x for x in m.candidates(target, targets=True)}[source[0]]
    assert (there["fit"], there["reason"]) == (back["fit"], back["reason"])
    assert m.check() is not None


def test_project_switch_and_token_eviction(model: Model, tmp_path: Path) -> None:
    m = model
    req = request(m)
    first = token(m.preview(req))
    for _ in range(32):
        last = token(m.preview(req))
    with pytest.raises(ApiError) as err:
        m.apply(first)
    assert err.value.code == "stale"
    m.p.new(tmp_path / "second.xknx")
    assert req["revision"] < m.revision < 2**53
    with pytest.raises(ApiError) as err:
        m.apply(last)
    assert err.value.code == "stale"
    with pytest.raises(ApiError) as err:
        m.preview(req)
    assert err.value.code == "stale"
    assert not m.group_addresses()
    m.p.close()
    assert m.state()["project"] is None
    with pytest.raises(ApiError) as err:
        m.tree()
    assert err.value.code == "no_project"


def test_secure_refusal_rolls_back_whole_batch(
    model: Model, monkeypatch: pytest.MonkeyPatch
) -> None:
    from xknxeditor.app.plugins.project.messages import S

    m = model
    req = request(m)
    ga = m.p.create_group_address("3/1/1", "Third")
    assert ga
    req["revision"] = m.revision
    key = token(m.preview(req))
    history = m.p.history()
    before = m.group_addresses()
    blocked = req["targets"][1]

    def required(id: int) -> bool:
        return id == blocked

    monkeypatch.setattr(m.p, "com_object_requires_security", required)
    assert m.p.link_refusal(blocked, ga) == S.GA_SECURE_REQUIRED
    assert m.p.history() == history and m.revision == req["revision"]
    with pytest.raises(ApiError) as err:
        m.apply(key)
    assert err.value.text == S.GA_SECURE_REQUIRED
    assert m.revision == req["revision"]
    assert m.group_addresses() == before and m.p.history() == history
    assert not m.p.device_links()


def test_shared_and_sender_change(model: Model) -> None:
    m = model
    req = request(m)
    req.update(
        mode="shared", addresses=[c.LinkTarget(kind="new", address="2/3/4", name="All")]
    )
    m.apply(token(m.preview(req)))
    (ga,) = m.group_addresses()
    assert ga["links"] == 4
    m.p.set_group_address_written_by_another_program(ga["id"], True)
    req.update(
        revision=m.revision,
        targets=req["targets"][:1],
        sources=req["sources"][:1],
        addresses=[c.LinkTarget(kind="suggest")],
    )
    loaded(m)
    view = m.preview(req)
    assert view["rows"][0]["group_address_id"] == ga["id"]
    assert any(p["object_id"] is None and p["sends"] for p in view["rows"][0]["others"])
    req["addresses"] = [c.LinkTarget(kind="new", address="2/3/5", name="Single")]
    view = m.preview(req)
    assert len(view["rows"]) == 2 and view["rows"][0]["notes"]
    m.apply(token(view))
    source = req["sources"][0]
    links = m.p.get_links_for_com_object(source)
    assert len(links) == 2 and [
        link.group_address_id for link in links if link.is_sending
    ] != [ga["id"]]
    m.undo(m.revision)
    assert [
        link.group_address_id
        for link in m.p.get_links_for_com_object(source)
        if link.is_sending
    ] == [ga["id"]]


def test_device_and_group_names(model: Model) -> None:
    m = model
    id = loaded(m)[0]["device_id"]
    before = m.device(id)["card"]["name"]
    m.details(c.Details(kind="device", id=id, revision=m.revision, name="Hall"))
    assert m.device(id)["card"]["name"] == "Hall"
    m.undo(m.revision)
    assert m.device(id)["card"]["name"] == before
    ga = m.p.create_group_address("1/1/1", "Light")
    assert ga
    m.details(c.Details(kind="group_address", id=ga, revision=m.revision, name="Fan"))
    assert m.group_address(ga)["address"]["name"] == "Fan"
    m.undo(m.revision)
    assert m.search("1/1/1")[0]["title"] == "Light"


def test_table_limits_and_unpaired(model: Model) -> None:
    from xknxeditor.download.tables import GroupTableLimits

    m = model
    req = request(m)
    req["targets"].pop()
    req["addresses"].pop()
    m.p.devices[0].table_limits = GroupTableLimits(addresses=0)
    view = m.preview(req)
    assert view["token"] is None and view["unpaired"] == req["sources"][1:]
    assert view["notes"][0]["severity"] == "error"
    assert not m.group_addresses()


def test_link_preview_exposes_integrations_and_mismatch(model: Model) -> None:
    from xknxeditor.app.integrations import Integration

    class Writer(Integration):
        name = "home_assistant"
        label = "Home Assistant"

        def uses(self) -> frozenset[int]:
            return frozenset({1})

        def senders(self) -> frozenset[int]:
            return self.uses()

    m = model
    m.p.integrations = (Writer(),)
    id = m.p.create_group_address("0/0/1", "Hall", dpt="5.001")
    assert id
    req = request(m)
    req.update(
        mode="shared", addresses=[c.LinkTarget(kind="existing", group_address_id=id)]
    )
    (row,) = m.preview(req)["rows"]
    assert row["others"][0]["device"] == "Home Assistant" and row["others"][0]["sends"]
    assert any("5.001" in n["text"] for n in row["notes"])
    assert not m.p.device_links()
    assert m.preview(req)["token"] is None


def test_reuse_and_already_linked(model: Model) -> None:
    m = model
    req = single(m)
    ga = m.p.create_group_address("2/2/2", "Original")
    other = m.p.create_group_address("2/2/3", "Central")
    assert ga and other
    assert m.p.link_com_object_to_ga(req["sources"][0], ga, True)
    req["revision"] = m.revision
    assert m.preview(req)["rows"][0]["group_address_id"] == ga
    assert m.p.link_com_object_to_ga(req["targets"][0], other)
    req["revision"] = m.revision
    view = m.preview(req)
    assert view["token"] is None
    assert [r["address"] for r in view["rows"]] == ["2/2/2", "2/2/3"]
    (choice,) = view["choices"]
    assert choice["reason"].startswith("Source and target already have different")
    assert view["notes"] == [{"severity": "error", "text": choice["reason"]}]
    assert choice["group_address_ids"] == [ga, other]
    assert m.p.link_com_object_to_ga(req["targets"][0], ga)
    req["revision"] = m.revision
    view = m.preview(req)
    assert view["token"] is None and view["rows"][0]["group_address_id"] == ga


def test_secure_range_and_address(model: Model) -> None:
    m = model
    m.p.set_project_password("test")
    main = m.p.create_group_range(None, "Lights", 3)
    assert main
    middle = m.p.create_group_range(main, "Desk", 1)
    assert middle
    ga = m.p.create_group_address("3/1/1", "Lamp")
    assert ga
    m.p.set_group_address_security(ga, "On")
    req = single(m)
    assert m.p.link_refusal(req["sources"][0], ga)
    req["addresses"] = [c.LinkTarget(kind="existing", group_address_id=ga)]
    assert m.preview(req)["token"] is None
    m.p.set_group_range_security(middle, "On")
    req["revision"] = m.revision
    req["addresses"] = [c.LinkTarget(kind="new", address="3/1/2")]
    view = m.preview(req)
    assert view["token"] is None
    (chosen,) = [r for r in m.group_ranges() if r["id"] == middle]
    assert chosen["name"] == "Lights / Desk" and chosen["address"] == "3/1"
    assert view["rows"][0]["range_id"] == middle


def test_status_and_duplicate_target(model: Model) -> None:
    m = model
    req = request(m)
    ga = m.p.create_group_address("3/1/1", "Status")
    assert ga
    assert m.p.link_com_object_to_ga(req["sources"][0], ga, True)
    req["revision"] = m.revision
    req["targets"][1] = req["targets"][0]
    v = m.points()
    for pt in v:
        for obj in pt["objects"]:
            if obj["id"] == req["targets"][0]:
                obj["can_send"] = True
            if obj["id"] == req["sources"][0]:
                obj["role"] = "status"
    rows = m.preview(req)["rows"]
    assert (
        sum(
            part["sends"]
            for row in rows
            for part in row["added"]
            if part["object_id"] == req["targets"][0]
        )
        == 1
    )
    assert rows[0]["group_address_id"] == ga


def test_participant_size_and_central(model: Model) -> None:
    m = model
    req = single(m)
    ga = m.p.create_group_address("2/2/2", "Original")
    other = m.p.create_group_address("2/2/3", "Central")
    assert ga and other
    for id in (ga, other):
        assert m.p.link_com_object_to_ga(req["targets"][0], id)
    m.p.set_group_address_central(other, True)
    req["revision"] = m.revision
    rows = m.points()
    for pt in rows:
        for obj in pt["objects"]:
            if obj["id"] == req["targets"][0]:
                obj["role"] = "command"
    assert m.preview(req)["rows"][0]["group_address_id"] == ga
    extra = request(m)["targets"][1]
    assert m.p.link_com_object_to_ga(extra, ga)
    req["revision"] = m.revision
    for pt in loaded(m):
        for obj in pt["objects"]:
            if obj["id"] == extra:
                obj["size"] = "1 Byte"
    req["addresses"] = [c.LinkTarget(kind="existing", group_address_id=ga)]
    assert m.preview(req)["token"] is None


def test_retain_products(model: Model, monkeypatch: pytest.MonkeyPatch) -> None:
    from editor_concept.model import views

    m = model
    req = request(m)
    id = loaded(m)[0]["device_id"]
    m.parameters(id)
    key = token(m.preview(req))

    def unexpected(*args: object, **kwargs: object) -> None:
        pytest.fail("Rebuilt a product for an address or name change")

    monkeypatch.setattr(views, "group", unexpected)
    m.apply(key)
    assert sum(len(o["links"]) for pt in m.points() for o in pt["objects"]) == 4
    m.undo(m.revision)
    assert len(m.points()) == 4 and not m.points()[0]["objects"][0]["links"]
    m.redo(m.revision)
    m.details(c.Details(kind="device", id=id, revision=m.revision, name="Sideboard"))
    assert m.points(device=id)[0]["device_name"] == "Sideboard"
    assert any(row["kind"] == "point" for row in m.search("Sideboard"))
    m.p.create_group_address("5/1/1", "Foreign")
    assert len(m.points()) == 4


def test_only_requested_pages(model: Model) -> None:
    from editor_concept.model.views import Views

    v = Views(model.p, model.revision)
    first, second = v.devices
    assert v.prepare(first, parameters=True)
    assert v.prepare(second)
    assert list(v.pages) == [first]


def test_table_and_point_fixture(model: Model) -> None:
    from zipfile import ZipFile

    from editor_concept.model.points import hint_sizes
    from xknxeditor.prod import parse_master_xml

    with ZipFile(PRODUCT) as f:
        assert (
            hint_sizes(parse_master_xml(f.read("knx_master.xml")))["20.105"] == "1 Byte"
        )
    pt = loaded(model)[0]
    assert pt["kind"] == "channel" and pt["main_source_id"] and not pt["main_target_id"]
    assert {o["role"] for o in pt["objects"]} == {"status", "command"}
    assert any(
        row["label"] == "K1 · Use"
        for page in model.device(pt["device_id"])["pages"]
        if page["label"] == "General"
        for row in model.parameters(pt["device_id"], page["id"])["parameters"]
    )


def test_parameter_invalidates_only_changed_product(model: Model) -> None:
    m = model
    pts = loaded(m)
    first, second = pts[0]["device_id"], pts[2]["device_id"]
    old = m.parameters(second)
    original = m.points(device=second)
    m.edit_parameter(
        second,
        c.ParameterEdit(
            revision=m.revision, ref_id=FUNCTION, value="2", confirm_lost_links=True
        ),
    )
    assert m.points(device=first) == pts[:2]
    assert m.points(device=second) != original
    m.undo(m.revision)
    assert loaded(m)[2:] == original
    assert m.parameters(second)["parameters"] == old["parameters"]
    m.redo(m.revision)
    assert m.points(device=second) != original


def test_range_uses_only_peers(model: Model) -> None:
    m = model
    req = single(m)
    for n, name in [(1, "Light"), (2, "Meters")]:
        parent = m.p.create_group_range(None, name, n)
        assert parent and m.p.create_group_range(parent, name, 1)
    target = loaded(m)[2]["device_id"]
    others = [
        o
        for pt in loaded(m)
        if pt["device_id"] == target
        for o in pt["objects"]
        if o["id"] not in req["targets"]
    ]
    for i, o in enumerate(others):
        ga = m.p.create_group_address(
            f"{1 if o['role'] == 'status' else 2}/1/{i + 1}", "Linked"
        )
        assert ga and m.p.link_com_object_to_ga(o["id"], ga)
    req["revision"] = m.revision
    row = m.preview(req)["rows"][0]
    assert row["address"].startswith("1/1/")
    assert row["reason"].startswith("New in 1/1 Light / Light, because similar objects")


def test_revision_releases_address_and_building_indexes(model: Model) -> None:
    from weakref import ref

    from editor_concept.model.views import Addresses, Building

    old_addresses = ref(Addresses(model.p))
    old_structure = ref(Building(model.p, model.revision))
    assert old_addresses() is None and old_structure() is None


def test_link_edit_reads_only_changed_assignments(
    model: Model, monkeypatch: pytest.MonkeyPatch
) -> None:
    from editor_concept.model.views import Addresses, Building

    req = single(model)
    key = token(model.preview(req))

    def unexpected(*args: object, **kwargs: object) -> None:
        pytest.fail("Rebuilt every group address to display the changed points")

    with monkeypatch.context() as context:
        context.setattr(Addresses, "__init__", unexpected)
        context.setattr(Building, "__init__", unexpected)
        model.apply(key)
        assert sum(len(o["links"]) for pt in model.points() for o in pt["objects"]) == 2
    ga = model.group_addresses()[0]
    assert model.search(ga["address"])[0]["title"] == ga["name"]
    assert any(hit["kind"] == "point" for hit in model.search("Kitchen"))
    remove = model.preview_removal(
        c.RemovalRequest(
            revision=model.revision,
            links=[
                c.ObjectLink(object_id=req["targets"][0], group_address_id=ga["id"])
            ],
        )
    )
    with monkeypatch.context() as context:
        context.setattr(Addresses, "__init__", unexpected)
        context.setattr(Building, "__init__", unexpected)
        model.apply(token(remove))
        assert sum(len(o["links"]) for pt in model.points() for o in pt["objects"]) == 1
    model.undo(model.revision)
    assert sum(len(o["links"]) for pt in model.points() for o in pt["objects"]) == 2


def test_override_preserves_rendered_module_argument(model: Model) -> None:
    from editor_concept.model.recognition import manufacturer

    device = model.p.devices[0]
    o = device.get_visible_com_objects()[0]
    original = manufacturer(o, device)
    assert original.name.startswith("K 1 ")
    o.name = o.text_override = "Desk"
    from editor_concept.model.pages import Pages

    pages = Pages()
    pages.visit(device.get_ui())
    assert manufacturer(o, device, pages.rendered[o.id]).name == original.name


def test_fixture_languages_agree(model: Model) -> None:
    from editor_concept.model.pages import Pages
    from editor_concept.model.points import group
    from xknxeditor.app.device import Device
    from xknxeditor.app.i18n import in_locale

    def roles(lang: str) -> list[c.Role]:
        with in_locale(lang):
            app = model.runtime.api.catalog.get_application(APP)
            assert app
            device = Device(1, "Fixture", app, "1.1.1")
            for i, o in enumerate(device.get_visible_com_objects(), start=1):
                o.db_id = i
            pages = Pages()
            pages.visit(device.get_ui())
            return [
                o["role"] for p in group(device, pages, "", {}) for o in p["objects"]
            ]

    assert roles("de") == roles("en") == ["status", "command"] * 2


@pytest.mark.parametrize("kind", ["existing", "new", "off"])
def test_required_security_for_complete_row(
    model: Model, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    from xknxeditor.app.plugins.project.messages import S

    m = model
    req = single(m)
    if kind == "off":
        folder = m.p.create_group_range(None, "Light", 3)
        assert folder
        m.p.set_group_range_security(folder, "Off")
    if kind == "existing":
        ga = m.p.create_group_address("3/1/1", "Lamp")
        assert ga
        req["addresses"] = [c.LinkTarget(kind="existing", group_address_id=ga)]
    else:
        req["addresses"] = [c.LinkTarget(kind="new", address="3/1/1")]
    req["revision"] = m.revision
    secure = (
        {d.node_id for d in m.p.devices}
        if kind == "off"
        else {loaded(m)[0]["device_id"]}
    )
    monkeypatch.setattr(m.p, "secure_device_ids", lambda: secure)
    monkeypatch.setattr(
        m.p, "com_object_requires_security", req["sources"].__contains__
    )
    view = m.preview(req)
    assert view["token"] is None
    assert any(
        n["severity"] == "error" and S.GA_SECURE_REQUIRED in n["text"]
        for n in view["rows"][0]["notes"]
    )
    assert not m.p.device_links()


def test_shared_non_sending_needs_choice(model: Model) -> None:
    m = model
    req = single(m)
    x = m.p.create_group_address("3/1/1", "First")
    y = m.p.create_group_address("3/1/2", "Other")
    assert x and y
    src = req["sources"][0]
    assert m.p.link_com_object_to_ga(src, x, True)
    assert m.p.link_com_object_to_ga(src, y)
    assert m.p.link_com_object_to_ga(req["targets"][0], y)
    req["revision"] = m.revision
    view = m.preview(req)
    assert view["token"] is None and len(view["notes"]) == 1
    assert view["choices"][0]["group_address_ids"] == [x, y]
    shared = next(row for row in view["rows"] if row["group_address_id"] == y)
    assert any("does not send" in n["text"] for n in shared["notes"])


def test_sizes_across_pairs(model: Model) -> None:
    m = model
    ga = m.p.create_group_address("3/1/1", "Lamp")
    assert ga
    req = request(m)
    req["addresses"] = [c.LinkTarget(kind="existing", group_address_id=ga)] * 2
    for pt in loaded(m):
        for o in pt["objects"]:
            o["dpt"] = None
            if o["id"] in (req["sources"][0], req["targets"][0]):
                o["size"] = "4 Bytes"
    view = m.preview(req)
    assert view["token"] is None
    assert any(
        "4 Bytes" in n["text"] and n["severity"] == "error"
        for n in view["rows"][0]["notes"]
    )


def test_secured_range_note(model: Model, monkeypatch: pytest.MonkeyPatch) -> None:
    m = model
    m.p.set_project_password("test")
    main = m.p.create_group_range(None, "Lights", 3)
    assert main
    m.p.set_group_range_security(main, "On")
    monkeypatch.setattr(
        m.p, "secure_device_ids", lambda: {d.node_id for d in m.p.devices}
    )
    req = single(m)
    req["addresses"] = [c.LinkTarget(kind="new", address="3/1/1")]
    view = m.preview(req)
    assert view["token"]
    assert any("KNX Data Secure" in n["text"] for n in view["rows"][0]["notes"])


def test_save_as_promotes_trial_only_at_destination(
    model: Model, tmp_path: Path
) -> None:
    from editor_concept.files import is_trial
    from xknxeditor.proj.core.service import give_copy_new_guid

    m = model
    trial = tmp_path / "house.xknx"
    m.p.close()
    give_copy_new_guid(trial)
    assert is_trial(trial)
    m.p.open(trial)
    backup = tmp_path / "backup.xknx"
    m.p.copy_to(backup)
    assert is_trial(backup)
    dest = tmp_path / "Mine.xknx"
    assert m.p.save_as(dest) == dest
    assert is_trial(trial) and not is_trial(dest)
    assert len(loaded(m)) == 4


def test_search_phrase_rank(model: Model) -> None:
    for i, name in enumerate(
        ["Kanal Licht", "C für Kanal", "Bad Kanal C", "Kanal C (Bad)"], 1
    ):
        assert model.p.create_group_address(f"1/1/{i}", name)
    hits = [h["title"] for h in model.search("Kanal C") if h["kind"] == "group_address"]
    assert hits == ["Kanal C (Bad)", "Bad Kanal C", "C für Kanal", "Kanal Licht"]
    assert model.search("1/1/1")[0]["title"] == "Kanal Licht"


def test_shared_name_from_sender(model: Model) -> None:
    req = request(model)
    req.update(
        mode="shared",
        sources=req["sources"][:1],
        addresses=[c.LinkTarget(kind="suggest")],
    )
    source = next(
        o
        for pt in model.points()
        for o in pt["objects"]
        if o["id"] == req["sources"][0]
    )
    source["function"] = "All lights"
    receivers = [
        o for pt in model.points() for o in pt["objects"] if o["id"] in req["targets"]
    ]
    for o, function in zip(receivers, ("Ceiling", "Wall"), strict=True):
        o["function"] = function
    assert model.preview(req)["rows"][0]["name"] == "All lights"
    # What all targets do says more than what the push button does.
    for o in receivers:
        o["function"] = "Shutter up/down"
    assert model.preview(req)["rows"][0]["name"] == "Shutter up/down"
    req["addresses"] = [c.LinkTarget(kind="new", address="1/2/3", name="Custom")]
    assert model.preview(req)["rows"][0]["name"] == "Custom"


def test_requesting_receiver(model: Model) -> None:
    req = request(model)
    model.apply(token(model.preview(req)))
    src = next(
        o for pt in loaded(model) for o in pt["objects"] if o["id"] == req["sources"][0]
    )
    src.update(role="value", can_receive=True, flags="C-WTU")
    ga = src["links"][0]
    assert ga["sending"]
    participants = model.group_address(ga["group_address_id"])["participants"]
    value = next(p for p in participants if p["object_id"] == src["id"])
    assert not value["sends"]
    assert "request" in value["label"].lower()
    src["can_receive"] = False
    assert any(
        p["sends"] for p in model.group_address(ga["group_address_id"])["participants"]
    )


@pytest.mark.parametrize(
    "locale,undo,redo", [("en", "Undone", "Redone"), ("de", "Rückgängig", "Wiederholt")]
)
def test_history_feedback(
    model: Model, monkeypatch: pytest.MonkeyPatch, locale: str, undo: str, redo: str
) -> None:
    from xknxeditor.app import i18n

    monkeypatch.setattr(i18n, "_current_locale", locale)
    node = model.tree()["spaces"][0]
    change = model.details(
        c.Details(revision=model.revision, kind="space", id=node["id"], name="West")
    )
    step = change["step"]
    assert model.undo(model.revision)["step"] == f"{undo}: {step}"
    assert model.state()["redo"] == step
    assert model.redo(model.revision)["step"] == f"{redo}: {step}"
    assert model.state()["undo"] == step


def test_empty_unsupported_parameters() -> None:
    from editor_concept.model.pages import Pages
    from xknxeditor.prod.parser_v2 import ui

    pages = Pages()
    blank = ui.UiParameter("empty", "", "", None)
    pages.visit([blank, ui.UiTab((blank,), id="empty-page", text="Empty")])
    assert not pages.roots
    pages.visit(
        [
            ui.UiParameter("hidden", "_internal", " ", None),
            ui.UiParameter("value", "", "0", None),
            ui.UiParameter("help", "", "", None, help_context="Details"),
            ui.UiParameter("label", "Display", "", None),
        ]
    )
    assert [row["ref_id"] for row in pages.rows["general"]] == [
        "value",
        "help",
        "label",
    ]


def test_master_data_hint(
    model: Model, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sqlite3
    from contextlib import closing

    from xknxeditor.app import i18n, master_data

    device = loaded(model)[0]["device_id"]
    path = tmp_path / "house.xknx"
    model.p.close()
    monkeypatch.setattr(master_data, "master_xml_bytes", lambda: None)
    runtime = build_runtime(
        tmp_path / "other.xknxcatalog", RuntimeHooks(), master=MasterData(None)
    )
    try:
        runtime.project.open(path)
        m = Model(runtime)
        for locale, expected in [("en", "KNX master data"), ("de", "KNX-Stammdaten")]:
            monkeypatch.setattr(i18n, "_current_locale", locale)
            problem = m.device(device)["card"]["problem"]
            assert problem and expected in problem and "internet" in problem.lower()
        runtime.project.close()
        with closing(sqlite3.connect(path)) as db:
            db.execute("DELETE FROM product_data")
            db.commit()
        runtime.project.open(path)
        assert m.device(device)["card"]["problem"] == "Produktdaten fehlen."
    finally:
        runtime.close()


def test_check_pending(model: Model) -> None:
    findings = model.check()
    pending = [f for f in findings if f.get("pending")]
    assert len(pending) == 2
    assert all(f["severity"] == "info" and f["device_id"] for f in pending)


def test_channel_name(model: Model) -> None:
    pt = loaded(model)[0]
    field = pt.get("name_parameter")
    assert field
    assert field["ref_id"] == f"{APP}_MD-1_M-100_MI-1_P-1_R-1"
    assert field["maximum"] == 40
    edit = c.ParameterEdit(
        revision=model.revision,
        ref_id=field["ref_id"],
        value="Tür oben",
        confirm_lost_links=False,
    )
    model.edit_parameter(pt["device_id"], edit)
    updated = loaded(model)[0]
    assert "Tür oben" in updated["label"]
    assert not updated.get("name_parameter")
    assert "Tür oben" not in loaded(model)[1]["label"]
    assert "Tür oben" in model.preview(single(model))["rows"][0]["added"][0]["label"]
    rows = model.parameters(pt["device_id"], f"{APP}_MD-1_PB-1")["parameters"]
    assert (
        next(r["value"] for r in rows if r["ref_id"] == field["ref_id"]) == "Tür oben"
    )
    with pytest.raises(ApiError) as err:
        model.edit_parameter(pt["device_id"], edit)
    assert err.value.code == "stale"
    model.undo(model.revision)
    assert loaded(model)[0]["label"] == pt["label"]


def test_history_navigation(model: Model) -> None:
    device = loaded(model)[2]["device_id"]
    plan = model.preview(request(model))
    model.apply(token(plan))
    loaded(model)
    history = model.history(model.revision)
    step = history.steps[0]
    kind = [t.kind for t in step.targets]
    assert history.destination(step.id, kind.index("com_object"))["kind"] == "links"
    assert history.destination(step.id, kind.index("group_address"))["kind"] == "groups"
    model.edit_parameter(
        device,
        c.ParameterEdit(
            revision=model.revision, ref_id=FUNCTION, value="2", confirm_lost_links=True
        ),
    )
    loaded(model)
    history = model.history(model.revision)
    step = history.steps[0]
    index = next(i for i, t in enumerate(step.targets) if t.ref_id == FUNCTION)
    assert history.destination(step.id, index)["find"] == FUNCTION
    target = history.describe(step.targets[index])
    assert target["after"] != "2"
    assert history.part(False, "switch kitchen", 0)["total"]
    step.targets[index].ref_id = "currently-hidden"
    assert history.destination(step.id, index) == {
        "kind": "device",
        "id": device,
        "hidden": True,
    }
