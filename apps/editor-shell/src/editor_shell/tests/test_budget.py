import pytest

from editor_shell.budget import Side, columns
from editor_shell.shell import Shell
from editor_shell.tests.support import Host, frame
from editor_shell.tests.support import context as context
from editor_shell.tests.support import data_dir as data_dir


@pytest.mark.parametrize("width", [1000, 1280, 1399, 1400, 1600])
@pytest.mark.parametrize("priority", ("left", "right"))
def test_wide_editor_keeps_a_usable_minimum(width: int, priority: Side) -> None:
    budget = columns(width, 520, 560, priority)
    assert budget.editor >= 520
    assert bool(budget.left) is (width >= 1400 or priority == "left")
    assert bool(budget.right) is (width >= 1400 or priority == "right")


def test_default_columns_fit_on_a_large_screen() -> None:
    budget = columns(1600, 280, 280, "left")
    assert (budget.left, budget.right) == (280, 280)


def test_left_column_can_expand_beside_the_inspector() -> None:
    fitted = columns(1600, 520, 320, "left")
    assert fitted.left == 520 and fitted.right == 320
    assert fitted.editor >= 500


def test_split_keeps_two_tabs_visible_before_offering_quick_actions(
    context: None,
) -> None:
    shell = Shell(Host())
    shell.open("catalog", pin=True)
    shell.open("health", pin=True)
    shell.split_group(shell.groups.active, "right")
    frame(shell, 1600)
    first = shell.groups.leaves()[0]
    assert f"group_split_right:{first.id}" not in shell.rects
    assert (
        first.strip.geometry["panel:health"].close[2]
        <= shell.rects[f"group_menu:{first.id}"][0]
    )


@pytest.mark.parametrize("rail", [52, 184])
def test_open_columns_share_the_room_beside_the_rail(rail: int) -> None:
    for width in range(1400, 1601):
        fitted = columns(width, 520, 360, "left", left_rail=rail)
        assert fitted.left >= 280
        assert fitted.right >= 240
        assert fitted.editor >= 520
        assert fitted.left + fitted.right + fitted.editor == width - rail - 56 - 88
        assert fitted.left == min(520, width - rail - 56 - 88 - 520 - 240)
