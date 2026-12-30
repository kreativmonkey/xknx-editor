"""Group edits on generated projects."""

import random
from dataclasses import replace
from unittest.mock import DEFAULT, patch

import pytest

from editor_concept import contract as c
from editor_concept.errors import ApiError
from editor_concept.model import Model
from editor_concept.model.tests.model_support import (
    APP,
    FUNCTION,
    copy_device,
    loaded,
    request,
    token,
)


def test_copy(model: Model) -> None:
    m = model
    a, b = [d.node_id for d in m.p.devices]
    m.apply(token(m.preview(request(m))))
    loaded(m)
    m.edit_parameter(
        a,
        c.ParameterEdit(
            revision=m.revision, ref_id=FUNCTION, value="2", confirm_lost_links=True
        ),
    )
    loaded(m)
    before = m.group_addresses()
    state, history = m.state(), m.p.history()
    preview = m.preview_same(
        a, c.SameCopy(revision=m.revision, targets=[b], refs=[FUNCTION])
    )
    assert preview["devices"][0]["lost"]
    assert preview["token"], preview
    assert m.group_addresses() == before
    assert (m.state(), m.p.history()) == (state, history)
    m.apply_same(preview["token"])
    assert m.group_addresses() != before
    m.undo(m.revision)
    assert m.group_addresses() == before


def test_bulk(model: Model) -> None:
    m = model
    a, b = [d.node_id for d in m.p.devices]
    original = m.same_devices(a)["rows"]
    ref = next(r["field"]["ref_id"] for r in original if r["field"]["kind"] == "number")
    for value in ("999999", "1"):
        edit = c.SameEdit(
            revision=m.revision,
            targets=[a, b],
            ref_id=ref,
            value=value,
            confirm_lost_links=False,
        )
        if value == "1":
            m.edit_same(a, edit)
            assert next(
                r["values"]
                for r in m.same_devices(a)["rows"]
                if r["field"]["ref_id"] == ref
            ) == ["1", "1"]
            m.undo(m.revision)
            loaded(m)
        else:
            with pytest.raises(ApiError):
                m.edit_same(a, edit)
        assert m.same_devices(a)["rows"] == original


@pytest.mark.parametrize("seed", [741, 912])
def test_random_preview(model: Model, seed: int) -> None:
    m = model
    a, b = [d.node_id for d in m.p.devices]
    [third] = copy_device(m, b)
    loaded(m)
    rng = random.Random(seed)
    rows = m.same_devices(a)["rows"]
    texts = [r["field"]["ref_id"] for r in rows if r["field"]["kind"] == "text"]
    for _ in range(5):
        refs = rng.sample(texts, rng.randint(1, len(texts)))
        for ref in refs:
            m.edit_same(
                a,
                c.SameEdit(
                    targets=[a],
                    revision=m.revision,
                    ref_id=ref,
                    value=str(rng.randrange(10000)),
                    confirm_lost_links=False,
                ),
            )
        loaded(m)
        before = m.same_devices(a)["rows"]
        targets = rng.sample([b, third], rng.randint(1, 2))
        preview = m.preview_same(
            a, c.SameCopy(revision=m.revision, targets=targets, refs=refs)
        )
        assert preview["token"], preview
        assert m.same_devices(a)["rows"] == before
        m.apply_same(preview["token"])
        loaded(m)
        after = m.same_devices(a)["rows"]
        predicted = {device["id"]: device["changes"] for device in preview["devices"]}
        for index, target in enumerate((b, third), 1):
            assert sorted(
                (old["values"][index], new["values"][index])
                for old, new in zip(before, after, strict=True)
                if old["values"][index] != new["values"][index]
            ) == sorted((old, new) for _, old, new in predicted.get(target, []))
        m.undo(m.revision)
        loaded(m)
        assert m.same_devices(a)["rows"] == before


def test_late_refusal(model: Model) -> None:
    m = model
    a, b = [d.node_id for d in m.p.devices]
    [third] = copy_device(m, b)
    loaded(m)
    m.edit_parameter(
        a,
        c.ParameterEdit(
            revision=m.revision, ref_id=FUNCTION, value="2", confirm_lost_links=True
        ),
    )
    loaded(m)
    preview = m.preview_same(
        a, c.SameCopy(revision=m.revision, targets=[b, third], refs=[FUNCTION])
    )
    assert preview["token"]
    before = m.same_devices(a)["rows"], m.p.history()
    revision = m.revision
    with (
        patch.object(
            m.p,
            "edit_params",
            wraps=m.p.edit_params,
            side_effect=[DEFAULT, ValueError("refused")],
        ) as change,
        pytest.raises(ApiError) as err,
    ):
        m.apply_same(preview["token"])
    assert err.value.status == 422 and change.call_count == 2
    assert m.revision == revision
    loaded(m)
    assert (m.same_devices(a)["rows"], m.p.history()) == before


def test_stale_copy(model: Model) -> None:
    m = model
    a, b = [d.node_id for d in m.p.devices]
    m.edit_parameter(
        a,
        c.ParameterEdit(
            revision=m.revision, ref_id=FUNCTION, value="2", confirm_lost_links=True
        ),
    )
    loaded(m)
    preview = m.preview_same(
        a, c.SameCopy(revision=m.revision, targets=[b], refs=[FUNCTION])
    )
    assert preview["token"]
    m.undo(m.revision)
    with pytest.raises(ApiError) as error:
        m.apply_same(preview["token"])
    assert error.value.code == "stale"


def test_dependent_value(model: Model) -> None:
    m = model
    a, b = [d.node_id for d in m.p.devices]
    enable = f"{APP}_P-99_R-110"
    gate = f"{APP}_UP-733_R-217"
    for ref, value in ((enable, "1"), (gate, "3")):
        m.edit_parameter(
            a,
            c.ParameterEdit(
                revision=m.revision, ref_id=ref, value=value, confirm_lost_links=False
            ),
        )
        loaded(m)
    blocked = m.preview_same(
        a, c.SameCopy(revision=m.revision, targets=[b], refs=[gate])
    )
    assert blocked["token"] is None
    assert blocked["devices"][0]["refused"] == [gate]
    preview = m.preview_same(
        a, c.SameCopy(revision=m.revision, targets=[b], refs=[gate, enable])
    )
    assert preview["token"], preview
    m.apply_same(preview["token"])
    loaded(m)
    assert next(
        row["values"]
        for row in m.same_devices(a)["rows"]
        if row["field"]["ref_id"] == gate
    ) == ["3", "3"]


def test_more_devices_than_cached_pages(model: Model) -> None:
    m = model
    a, b = [d.node_id for d in m.p.devices]
    ids = [a, b, *copy_device(m, b, 5)]
    loaded(m)
    for device in m.p.devices:
        device.release_dynamic_ui()
    data = m.same_devices(a)
    assert len(data["devices"]) == len(ids) == m.device(a)["same_count"]
    assert all(len(row["values"]) == len(ids) for row in data["rows"])
    ref = next(
        r["field"]["ref_id"] for r in data["rows"] if r["field"]["kind"] == "text"
    )
    m.edit_same(
        a,
        c.SameEdit(
            revision=m.revision,
            targets=ids[1:],
            ref_id=ref,
            value="Hall",
            confirm_lost_links=False,
        ),
    )
    loaded(m)
    assert (
        next(
            row["values"]
            for row in m.same_devices(a)["rows"]
            if row["field"]["ref_id"] == ref
        )
        == [""] + ["Hall"] * 6
    )
    m.undo(m.revision)
    loaded(m)
    assert m.same_devices(a)["rows"] == data["rows"]


def test_plugin_device_is_named_and_excluded(model: Model) -> None:
    m = model
    a, b = [d.node_id for d in m.p.devices]
    original = m.p.copy_device_config

    def clipboard(node: int):
        clip = original(node)
        assert clip
        return (
            replace(clip, addin_data=((APP, "channel", b"data", None),))
            if node == b
            else clip
        )

    with patch.object(m.p, "copy_device_config", side_effect=clipboard):
        view = m.same_devices(a)
        assert "Plug-in" in view["devices"][1]["problem"]
        assert not any(row["editable"][1] for row in view["rows"])
        with pytest.raises(ApiError, match="Plug-in"):
            m.preview_same(
                a, c.SameCopy(revision=m.revision, targets=[b], refs=[FUNCTION])
            )


def test_product_without_pages(model: Model) -> None:
    from xknxeditor.app.device import Device

    a, b = model.p.devices
    get_ui = Device.get_ui
    with patch.object(
        Device, "get_ui", lambda device: [] if device is b else get_ui(device)
    ):
        view = model.same_devices(a.node_id)
        assert view["devices"][1]["problem"]
