"""One object with one group address, and why an address is proposed."""

import pytest

from editor_concept import contract as c
from editor_concept.errors import ApiError
from editor_concept.model import Model
from editor_concept.model.tests.test_model import request, single, token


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
        for x in m.address_candidates(object_id)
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
    assert {(r["id"], r["address"], r["name"]) for r in m.group_ranges()} == {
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


def test_full_range_is_refused(model: Model) -> None:
    m = model
    hall, _ = ranges(m)
    for i in range(256):
        address(m, f"3/1/{i}")
    with pytest.raises(ApiError) as err:
        m.preview(alone(m, c.LinkTarget(kind="suggest", range_id=hall)))
    assert err.value.text == "This group range is full."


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
        m.address_candidates(99999)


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
