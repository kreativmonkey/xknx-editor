import pytest

from editor_concept.model.points import role
from xknxeditor.app.device import ComObject, ComObjectFlags
from xknxeditor.app.dpt import dpt_from_token


@pytest.mark.parametrize(
    ("text", "dpt", "expected"),
    [
        ("Schalten", "1.001", "command"),
        ("Switching - Status", "1.001", "status"),
        ("Schaltstatus", "1.011", "status"),
        ("Status request", "1.001", "unknown"),
        ("Schalten", "5.001", "unknown"),
        ("", "1.001", "unknown"),
        ("Switch", "1", "unknown"),
        ("Switch", "1.011", "unknown"),
        ("Lock", "1.003", "other"),
    ],
)
def test_role(text: str, dpt: str, expected: str) -> None:
    obj = ComObject(
        "id",
        "Channel A",
        dpt_from_token(dpt),
        ComObjectFlags.default_input(),
        function_text=text,
    )
    assert role(obj) == expected
    obj.flags.transmit = True
    assert role(obj) == "unknown"
    obj.flags.communication = False
    assert role(obj) == "unknown"
