"""The product and the wait for it that the model and the browser test share."""

from pathlib import Path
from time import monotonic, sleep

import pytest

from editor_concept import contract as c
from editor_concept.model import Model

PRODUCT = (
    Path(__file__).resolve().parents[6]
    / "packages/prod/tests/fixtures/gira_2gang_button_interface.knxprod"
)
APP = "M-0008_A-7072-21-5CC3-O000A"


def loaded(m: Model) -> list[c.Point]:
    end = monotonic() + 10
    while monotonic() < end:
        pts = m.points()
        if len(pts) >= 4:
            return pts
        m.poll()
        sleep(0.01)
    pytest.fail("Product not loaded")
