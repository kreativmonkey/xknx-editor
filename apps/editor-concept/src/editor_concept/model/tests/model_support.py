"""The product and the wait for it that the model and the browser test share."""

from pathlib import Path
from time import monotonic, sleep

import pytest

from editor_concept import contract as c
from editor_concept.model import Model
from xknxeditor.app.device import ComObject, ComObjectFlags
from xknxeditor.app.dpt import dpt_from_token

PRODUCT = (
    Path(__file__).resolve().parents[6]
    / "packages/prod/tests/fixtures/gira_2gang_button_interface.knxprod"
)
APP = "M-0008_A-7072-21-5CC3-O000A"
FUNCTION = f"{APP}_MD-1_M-100_MI-1_UP-3_R-6"


def loaded(m: Model) -> list[c.Point]:
    end = monotonic() + 10
    while monotonic() < end:
        pts = m.points()
        if len(pts) >= 4:
            return pts
        m.poll()
        sleep(0.01)
    pytest.fail("Product not loaded")


def request(m: Model) -> c.LinkRequest:
    points = loaded(m)
    send = [o["id"] for pt in points[:2] for o in pt["objects"] if o["can_send"]]
    receive = [o["id"] for pt in points[2:] for o in pt["objects"] if o["can_receive"]]
    assert len(send) == len(receive) == 2
    return c.LinkRequest(
        revision=m.revision,
        mode="pairs",
        sources=send,
        targets=receive,
        addresses=[c.LinkTarget(kind="suggest") for _ in send],
    )


def token(preview: c.LinkPreview) -> str:
    value = preview["token"]
    assert value, preview
    return value


def single(m: Model) -> c.LinkRequest:
    req = request(m)
    req["sources"].pop()
    req["targets"].pop()
    req["addresses"].pop()
    return req


def add_room(m: Model, name: str = "Hall") -> int:
    building = m.tree()["spaces"][0]["id"]
    room = m.p.create_space(building, "Room", name)
    assert room is not None
    return room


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


def copy_device(m: Model, node: int, count: int = 1, links: bool = False) -> list[int]:
    return m.copy_device(
        node, c.DeviceCopy(revision=m.revision, count=count, include_links=links)
    )["device_ids"]
