import pytest

from editor_shell.budget import Side, columns


@pytest.mark.parametrize("width", [1000, 1280, 1399, 1400, 1600])
@pytest.mark.parametrize("priority", ("left", "right"))
def test_wide_editor_keeps_half_the_viewport(width: int, priority: Side) -> None:
    budget = columns(width, 520, 560, priority)
    assert budget.editor >= width / 2
    assert bool(budget.left) is (width >= 1400 or priority == "left")
    assert bool(budget.right) is (width >= 1400 or priority == "right")


def test_default_columns_fit_on_a_large_screen() -> None:
    budget = columns(1600, 280, 280, "left")
    assert (budget.left, budget.right) == (280, 280)
