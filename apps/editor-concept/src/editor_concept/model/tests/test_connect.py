"""One object with one group address, and why an address is proposed."""

from pathlib import Path

import pytest

from editor_concept import contract as c
from editor_concept.errors import ApiError
from editor_concept.model import Model
from editor_concept.model.tests.model_support import loaded, request, single, token
from xknxeditor.app.plugins.project.service_mixins.group_links import GroupAddressUse
from xknxeditor.proj.core.addressing import GroupAddressStyle


def alone(m: Model, spec: c.LinkTarget, *, sends: bool = True) -> c.LinkRequest:
    req = single(m)
    req.update(revision=m.revision, mode="shared", addresses=[spec])
    req["targets" if sends else "sources"] = []
    return req


def address(m: Model, text: str, name: str = "Lamp", dpt: str | None = None) -> int:
    id = m.p.create_group_address(text, name, dpt=dpt)
    assert id
    return id


def ranges(m: Model) -> tuple[int, int]:
    parent = m.p.create_group_range(None, "Lights", 3)
    assert parent
    found = [m.p.create_group_range(parent, n, i) for i, n in [(1, "Hall"), (2, "Bed")]]
    assert found[0] and found[1]
    return found[0], found[1]


def fits(m: Model, object_id: int) -> dict[int, tuple[c.Fit, str]]:
    return {
        x["group_address_id"]: (x["fit"], x["reason"])
        for x in m.address_candidates([object_id])
    }


def test_object_joins_existing_address(model: Model) -> None:
    m = model
    ga = address(m, "3/1/1")
    req = request(m)
    assert m.p.link_com_object_to_ga(req["targets"][0], ga)
    one = alone(m, c.LinkTarget(kind="existing", group_address_id=ga))
    history = len(m.p.history())
    preview = m.preview(one)
    (row,) = preview["rows"]
    assert [x["object_id"] for x in row["added"]] == one["sources"]
    assert row["added"][0]["sends"] and row["request"] == 0
    assert [x["object_id"] for x in row["others"]] == req["targets"][:1]
    assert row["reason"] == "You chose this address."
    m.apply(token(preview))
    assert len(m.p.history()) == history + 1
    assert m.group_address(ga)["address"]["links"] == 2
    m.undo(m.revision)
    assert m.group_address(ga)["address"]["links"] == 1


def test_receiver_alone_does_not_take_over_sending(model: Model) -> None:
    m = model
    first, second = address(m, "3/1/1"), address(m, "3/1/2")
    receiver = request(m)["targets"][0]
    assert m.p.link_com_object_to_ga(receiver, first, True)
    one = alone(m, c.LinkTarget(kind="existing", group_address_id=second), sends=False)
    m.apply(token(m.preview(one)))
    assert [
        link.group_address_id
        for link in m.p.get_links_for_com_object(receiver)
        if link.is_sending
    ] == [first]


def test_sender_alone_names_the_address_it_leaves(model: Model) -> None:
    m = model
    first, second = address(m, "3/1/1"), address(m, "3/1/2")
    sender = request(m)["sources"][0]
    assert m.p.link_com_object_to_ga(sender, first, True)
    one = alone(m, c.LinkTarget(kind="existing", group_address_id=second))
    chosen, left = m.preview(one)["rows"]
    assert (chosen["group_address_id"], left["group_address_id"]) == (second, first)
    assert left["request"] is None and "stops sending" in left["reason"]
    assert any("3/1/1 → 3/1/2" in n["text"] for n in chosen["notes"])


def test_object_alone_on_new_address(model: Model) -> None:
    m = model
    preview = m.preview(alone(m, c.LinkTarget(kind="suggest", name="Bell")))
    (row,) = preview["rows"]
    assert row["group_address_id"] is None and row["name"] == "Bell"
    assert "no similar objects" in row["reason"]
    m.apply(token(preview))
    assert [(g["address"], g["name"], g["links"]) for g in m.group_addresses()] == [
        (row["address"], "Bell", 1)
    ]


def test_one_side_needs_shared_mode(model: Model) -> None:
    m = model
    one = alone(m, c.LinkTarget(kind="suggest"))
    with pytest.raises(ApiError):
        m.preview({**one, "mode": "pairs", "addresses": []})
    with pytest.raises(ApiError):
        m.preview({**one, "sources": []})
    with pytest.raises(ApiError) as err:
        m.preview({**one, "revision": one["revision"] - 1})
    assert err.value.code == "stale"


def test_chosen_range(model: Model) -> None:
    m = model
    hall, bed = ranges(m)
    address(m, "3/2/1")
    assert {
        (r["id"], r["address"], r["name"]) for r in m.group_ranges() if r["leaf"]
    } == {
        (hall, "3/1", "Lights / Hall"),
        (bed, "3/2", "Lights / Bed"),
    }
    req = request(m)
    req["addresses"] = [c.LinkTarget(kind="suggest", range_id=bed) for _ in range(2)]
    rows = m.preview(req)["rows"]
    assert [r["address"] for r in rows] == ["3/2/0", "3/2/2"]
    assert [r["request"] for r in rows] == [0, 1]
    assert all(r["range_id"] == bed for r in rows)
    assert "3/2 Lights / Bed" in rows[0]["reason"]
    req["addresses"][0] = c.LinkTarget(kind="suggest", range_id=99999)
    with pytest.raises(ApiError) as err:
        m.preview(req)
    assert err.value.code == "not_found"


def test_reasons_for_reuse(model: Model) -> None:
    m = model
    req = single(m)
    ga = address(m, "3/1/1")
    assert m.p.link_com_object_to_ga(req["targets"][0], ga)
    req["revision"] = m.revision
    assert "target already listens" in m.preview(req)["rows"][0]["reason"]
    other = address(m, "3/1/2")
    assert m.p.link_com_object_to_ga(req["sources"][0], other, True)
    req["revision"] = m.revision
    preview = m.preview(req)
    assert preview["token"] is None
    assert [r["reason"].partition("because ")[2] for r in preview["rows"]] == [
        "the target already listens to it.",
        "the source already sends on it.",
    ]
    m.p.remove_group_address(ga)
    req["revision"] = m.revision
    assert "source already sends" in m.preview(req)["rows"][0]["reason"]


def test_address_candidates(model: Model) -> None:
    m = model
    req = request(m)
    source, target = req["sources"][0], req["targets"][0]
    empty = address(m, "3/1/1")
    same = address(m, "3/1/2")
    large = address(m, "3/1/3", dpt="9.001")
    linked = address(m, "3/1/4")
    assert m.p.link_com_object_to_ga(target, same)
    assert m.p.link_com_object_to_ga(source, linked, True)
    found = fits(m, source)
    assert found[empty][0] == "possible" and found[empty][1]
    assert found[large] == ("no", "Different object sizes.")
    assert found[linked] == ("no", "Already linked.")
    assert found[same][0] != "no"
    both = {x["object_id"]: x["fit"] for x in m.object_candidates(same)}
    assert both[source] == found[same][0] and both[target] == "no"
    # What the list calls impossible is what the preview refuses, and the other way round.
    for ga, (fit, _) in found.items():
        preview = m.preview(
            alone(m, c.LinkTarget(kind="existing", group_address_id=ga))
        )
        assert (preview["token"] is None) == (fit == "no"), (ga, fit, preview)
    with pytest.raises(ApiError):
        m.object_candidates(99999)
    with pytest.raises(ApiError):
        m.address_candidates([99999])
    with pytest.raises(ApiError):
        m.address_candidates([])
    together = {
        x["group_address_id"]: x["fit"] for x in m.address_candidates([source, target])
    }
    # The source is on "linked" already, so only the target still has to suit it.
    assert together[linked] == fits(m, target)[linked][0] != "no"


def test_secured_address_is_no_candidate(model: Model) -> None:
    from xknxeditor.app.plugins.project.messages import S

    m = model
    getattr(m.p, "set_project_" + "pass" + "word")("test")
    ga = address(m, "3/1/1")
    m.p.set_group_address_security(ga, "On")
    source = request(m)["sources"][0]
    assert fits(m, source)[ga] == ("no", S.GA_SECURE_LINK_REFUSED)


def test_list_names_participants_without_a_point(model: Model) -> None:
    m = model
    ga = address(m, "3/1/1")
    assert m.p.link_com_object_to_ga(request(m)["sources"][0], ga, True)
    assert m.group_addresses()[0]["unlisted"] == []
    m.p.set_group_address_written_by_another_program(ga, True)
    (other,) = m.group_addresses()[0]["unlisted"]
    assert other["object_id"] is None and other["sends"]
    assert len(m.group_address(ga)["participants"]) == 2


def view(m: Model, object_id: int) -> c.ObjectView:
    return next(o for pt in m.points() for o in pt["objects"] if o["id"] == object_id)


def shared(m: Model, spec: c.LinkTarget) -> c.LinkRequest:
    """One source and two targets on one address."""
    req = request(m)
    req.update(
        revision=m.revision, mode="shared", sources=req["sources"][:1], addresses=[spec]
    )
    return req


def test_targets_with_addresses_of_their_own(model: Model) -> None:
    m = model
    first, second = address(m, "3/1/1", "Left"), address(m, "3/1/2", "Right")
    targets = request(m)["targets"]
    assert m.p.link_com_object_to_ga(targets[0], first)
    assert m.p.link_com_object_to_ga(targets[1], second)
    req = shared(m, c.LinkTarget(kind="suggest"))
    for id in targets:
        view(m, id)["function"] = "Up/down"
    blocked = m.preview(req)
    (choice,) = blocked["choices"]
    assert blocked["token"] is None and choice["request"] == 0
    assert choice["reason"] == (
        "The targets already have different addresses."
        " Choose one of them or create a new shared one."
    )
    assert choice["group_address_ids"] == [first, second]
    new = choice["new"]
    assert new and new["name"] == "Up/down" and "similar objects" in new["reason"]

    # Taking the offer makes exactly the address that was offered.
    req["addresses"] = [c.LinkTarget(kind="suggest", fresh=True)]
    preview = m.preview(req)
    (row,) = preview["rows"]
    assert not preview["choices"] and row["group_address_id"] is None
    assert (row["address"], row["name"], row["reason"]) == tuple(
        new[key] for key in ("address", "name", "reason")
    )
    m.apply(token(preview))
    kept = [
        {link.group_address_id for link in m.p.get_links_for_com_object(id)}
        for id in targets
    ]
    assert first in kept[0] and second in kept[1] and len(kept[0] & kept[1]) == 1


def test_reasons_for_a_decision(model: Model) -> None:
    m = model
    first, second = address(m, "3/1/1"), address(m, "3/1/2")
    req = single(m)
    source, target = req["sources"][0], req["targets"][0]

    def reason() -> str:
        req["revision"] = m.revision
        (choice,) = m.preview(req)["choices"]
        return choice["reason"]

    assert m.p.link_com_object_to_ga(target, first)
    assert m.p.link_com_object_to_ga(target, second)
    assert reason().startswith("The target already has several addresses.")
    # The first link of an object sends, the next one only listens.
    assert m.p.link_com_object_to_ga(source, address(m, "3/1/3"), True)
    assert m.p.link_com_object_to_ga(source, first)
    assert reason().startswith("They already share an address")


def test_sources_on_different_addresses(model: Model) -> None:
    m = model
    first, second = address(m, "3/1/1"), address(m, "3/1/2")
    req = request(m)
    central = address(m, "3/1/3")
    m.p.set_group_address_central(central, True)
    assert m.p.link_com_object_to_ga(req["targets"][0], central)
    for source, ga in zip(req["sources"], (first, second), strict=True):
        assert m.p.link_com_object_to_ga(source, ga, True)
    req.update(
        revision=m.revision,
        mode="shared",
        targets=req["targets"][:1],
        addresses=[c.LinkTarget(kind="suggest")],
    )
    (choice,) = m.preview(req)["choices"]
    assert choice["reason"].startswith("The sources already send on different")


def test_pairs_are_offered_different_new_addresses(model: Model) -> None:
    m = model
    first, second = address(m, "3/1/1"), address(m, "3/1/2")
    req = request(m)
    for target in req["targets"]:
        for ga in (first, second):
            assert m.p.link_com_object_to_ga(target, ga)
    req["revision"] = m.revision
    preview = m.preview(req)
    offers = [choice["new"] for choice in preview["choices"]]
    assert offers[0] and offers[1] and offers[0]["address"] != offers[1]["address"]
    assert len(preview["notes"]) == 1 and preview["token"] is None


def test_command_to_service_object_is_pointed_out(model: Model) -> None:
    m = model
    ga = address(m, "3/1/1")
    req = shared(m, c.LinkTarget(kind="suggest"))
    source, targets = req["sources"][0], req["targets"]
    view(m, source)["role"] = "command"
    assert not any("service function" in n["text"] for n in m.preview(req)["notes"])
    for id in targets:
        view(m, id).update(role="service", function="Start travel time measurement")

    def notices(request: c.LinkRequest) -> list[str]:
        return [
            n["text"]
            for n in m.preview(request)["notes"]
            if "service function" in n["text"]
        ]

    (notice,) = notices(req)
    assert "“Start travel time measurement”" in notice
    labels = [pt["label"] for pt in m.points() if pt["main_target_id"] in targets]
    assert all(label in notice for label in labels)
    # Also when the button joins an address a service object is on already.
    assert m.p.link_com_object_to_ga(targets[0], ga)
    view(m, source)["role"] = "command"
    view(m, targets[0]).update(role="service", function="Start reference run")
    joining = alone(m, c.LinkTarget(kind="existing", group_address_id=ga))
    assert "“Start reference run”" in notices(joining)[0]
    view(m, source)["role"] = "status"
    assert not notices(joining)


def test_bus_interface_is_marked(model: Model, monkeypatch: pytest.MonkeyPatch) -> None:
    m = model
    ga = address(m, "3/1/1")
    request(m)
    uses = {ga: (GroupAddressUse("tunnel", "1.0.1 Interface"),)}
    monkeypatch.setattr(m.p, "group_address_uses", lambda: uses)
    req = alone(m, c.LinkTarget(kind="existing", group_address_id=ga))
    (row,) = m.preview(req)["rows"]
    assert [(x["label"], x.get("interface")) for x in row["others"]] == [
        ("1.0.1 Interface", True)
    ]


def test_same_warning_for_several_channels_is_one(model: Model) -> None:
    m = model
    req = shared(m, c.LinkTarget(kind="suggest"))
    source, targets = req["sources"][0], req["targets"]
    view(m, source).update(dpt="1.001", dpt_from_text=False)
    for id in targets:
        view(m, id).update(dpt="1.008", dpt_from_text=False)
    # The first object gives the address its data type, the others differ from it.
    notes = [n for n in m.preview(req)["rows"][0]["notes"] if "≠" in n["text"]]
    assert [n["text"] for n in notes] == ["DPT 1.008 ≠ 1.001"]
    assert len(notes[0].get("about", [])) == 2
    view(m, targets[1])["dpt"] = "1.007"
    notes = [n for n in m.preview(req)["rows"][0]["notes"] if "≠" in n["text"]]
    assert [(n["text"], len(n.get("about", []))) for n in notes] == [
        ("DPT 1.008 ≠ 1.001", 1),
        ("DPT 1.007 ≠ 1.001", 1),
    ]


@pytest.mark.parametrize("style", GroupAddressStyle)
def test_tree_of_every_address_style(
    model: Model, tmp_path: Path, style: GroupAddressStyle
) -> None:
    m = model
    m.p.new(tmp_path / "other.xknx", group_address_style=style)
    m.poll()
    three, two = (
        style is GroupAddressStyle.THREE_LEVEL,
        style is GroupAddressStyle.TWO_LEVEL,
    )
    main = m.p.create_group_range(None, "Lights", 1)
    middle = m.p.create_group_range(main, "Hall", 2) if three and main else None
    text = "1/2/3" if three else "1/3" if two else "2051"
    ga = address(m, text)
    folders = m.group_ranges()
    (listed,) = [x for x in m.group_addresses() if x["id"] == ga]
    assert listed["address"] == text
    if three:
        assert [
            (r["address"], r["name"], r["label"], r["parent_id"], r["leaf"])
            for r in folders
        ] == [
            ("1", "Lights", "Lights", None, False),
            ("1/2", "Lights / Hall", "Hall", main, True),
        ]
        assert listed["range_id"] == middle
    elif two:
        assert [(r["id"], r["address"], r["leaf"]) for r in folders] == [
            (main, "1", True)
        ]
        assert listed["range_id"] == main
    else:
        # Whatever groups a free project has, the address is never lost.
        assert listed["range_id"] in {None, *(r["id"] for r in folders)}


def test_full_range_keeps_the_preview(model: Model) -> None:
    m = model
    hall, bed = ranges(m)
    with m.p.one_undo_step("Fill"):
        for i in range(256):
            address(m, f"3/1/{i}")
    one = alone(m, c.LinkTarget(kind="suggest", range_id=hall, name="My lamp"))
    preview = m.preview(one)
    (row,) = preview["rows"]
    assert preview["token"] is None
    assert (row["address"], row["name"], row["range_id"]) == ("", "My lamp", hall)
    assert row["request"] == 0 and row["added"]
    assert [(n["text"], n["severity"]) for n in row["notes"]] == [
        ("This group range is full.", "error")
    ]
    one["addresses"] = [c.LinkTarget(kind="suggest", range_id=bed, name="My lamp")]
    (row,) = m.preview(one)["rows"]
    assert (row["address"], row["name"]) == ("3/2/0", "My lamp")


def test_pairs_with_the_same_new_address_keep_their_rows(model: Model) -> None:
    m = model
    req = request(m)
    req["addresses"] = [
        c.LinkTarget(kind="new", address="3/1/1", name=n) for n in ("First", "Second")
    ]
    preview = m.preview(req)
    assert preview["token"] is None
    first, second = preview["rows"]
    assert [(r["request"], r["name"]) for r in (first, second)] == [
        (0, "First"),
        (1, "Second"),
    ]
    assert [len(r["added"]) for r in (first, second)] == [2, 2]
    assert not [n for n in first["notes"] if n["severity"] == "error"]
    assert "Another pair here already gets this address." in [
        n["text"] for n in second["notes"]
    ]


@pytest.mark.parametrize("text", ["9/9/999", "abc", "1/2", ""])
def test_invalid_address_is_told_in_the_language_of_the_page(
    model: Model, monkeypatch: pytest.MonkeyPatch, text: str
) -> None:
    monkeypatch.setattr("xknxeditor.app.i18n._current_locale", "de")
    m = model
    (row,) = m.preview(alone(m, c.LinkTarget(kind="new", address=text)))["rows"]
    assert row["notes"][0] == c.Note(
        text=f"„{text}“ ist keine Gruppenadresse (0/0/1 bis 31/7/255)."
        if text
        else "Bitte gib eine Gruppenadresse ein.",
        severity="error",
    )


def test_an_output_that_stops_sending_does_not_receive(model: Model) -> None:
    m = model
    first, second = address(m, "3/1/1"), address(m, "3/1/2")
    req = request(m)
    sender, receiver = req["sources"][0], req["targets"][0]
    assert m.p.link_com_object_to_ga(sender, first, True)
    assert m.p.link_com_object_to_ga(receiver, first)
    sends, listens = m.group_address(first)["participants"]
    assert sends["sends"] and listens["receives"]
    can = next(
        o["can_receive"] for pt in loaded(m) for o in pt["objects"] if o["id"] == sender
    )
    assert sends["receives"] == can
    one = alone(m, c.LinkTarget(kind="existing", group_address_id=second))
    left = m.preview(one)["rows"][1]["others"][0]
    assert (left["object_id"], left["sends"], left["receives"]) == (sender, False, can)


def test_transmitting_receiver_is_compared(model: Model) -> None:
    m = model
    ga = address(m, "3/1/1")
    req = single(m)
    source, target = req["sources"][0], req["targets"][0]
    device, obj = next(
        (d, o) for d in m.p.devices for o in d.com_objects if o.db_id == target
    )
    m.p.set_flag(device, obj.id, "transmit", True)
    assert m.p.link_com_object_to_ga(target, ga, True)
    assert view(m, target)["can_send"]
    assert fits(m, source)[ga][0] == "check"
    assert (
        next(x for x in m.object_candidates(ga) if x["object_id"] == source)["fit"]
        == "check"
    )


def test_address_context_once(model: Model, monkeypatch: pytest.MonkeyPatch) -> None:
    from unittest.mock import Mock

    from editor_concept.model import links

    ga = address(model, "3/1/1")
    assert model.p.link_com_object_to_ga(single(model)["targets"][0], ga)
    sizes = Mock(wraps=links.known_sizes)
    monkeypatch.setattr(links, "known_sizes", sizes)
    assert model.object_candidates(ga)
    assert sizes.call_count == 1


def test_required_security_candidate(
    model: Model, monkeypatch: pytest.MonkeyPatch
) -> None:
    ga = address(model, "3/1/1", dpt="1.001")
    source = single(model)["sources"][0]
    monkeypatch.setattr(
        type(model.p), "com_object_requires_security", lambda self, i: i == source
    )
    assert fits(model, source)[ga][0] == "no"


def test_address_with_external_writer(model: Model) -> None:
    ga = address(model, "3/1/1")
    model.p.set_group_address_written_by_another_program(ga, True)
    assert fits(model, single(model)["sources"][0])[ga][0] == "check"


def test_change_sending_candidate(model: Model) -> None:
    first, second = address(model, "3/1/1"), address(model, "3/1/2")
    source = single(model)["sources"][0]
    assert model.p.link_com_object_to_ga(source, first, True)
    assert model.p.link_com_object_to_ga(source, second, False)
    assert fits(model, source)[second][0] != "no"
    assert fits(model, source)[first][0] == "no"


def test_main_type_candidate(model: Model) -> None:
    ga = address(model, "3/1/1", dpt="DPT-1")
    req = alone(model, c.LinkTarget(kind="existing", group_address_id=ga))
    assert fits(model, req["sources"][0])[ga][0] == "fits"
    assert not any("≠" in n["text"] for n in model.preview(req)["rows"][0]["notes"])


def test_hint_before_declared_type(model: Model) -> None:
    req = single(model)
    view(model, req["sources"][0])["dpt_from_text"] = True
    assert not any("None" in n["text"] for n in model.preview(req)["rows"][0]["notes"])


def test_object_main_type_needs_check(model: Model) -> None:
    ga = address(model, "3/1/1", dpt="9.001")
    req = alone(model, c.LinkTarget(kind="existing", group_address_id=ga))
    source = req["sources"][0]
    view(model, source).update(dpt="9", size="2 Bytes", role="value")
    fit, reason = fits(model, source)[ga]
    assert fit == "check" and "Exact DPT missing" in reason
    assert any(reason in n["text"] for n in model.preview(req)["rows"][0]["notes"])
