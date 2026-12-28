"""``inline_rename``: Enter commits, Escape cancels, losing focus commits a changed text and
cancels an unchanged one, an empty name is an error that keeps the old name."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from imgui_bundle import imgui

from editor_shell.widgets.inline_rename import (
    RenameKind,
    RenameResult,
    inline_rename,
    is_renaming,
)


@pytest.fixture
def context() -> Iterator[None]:
    ctx = imgui.create_context()
    io = imgui.get_io()
    io.display_size = imgui.ImVec2(800, 600)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures
    yield
    imgui.destroy_context(ctx)
    from editor_shell.widgets import inline_rename as module

    module.reset()


def _frame(text: str, *, start: bool = False, id: str = "row") -> RenameResult:
    imgui.new_frame()
    imgui.set_next_window_pos(imgui.ImVec2(0, 0))
    imgui.set_next_window_size(imgui.ImVec2(400, 100))
    imgui.begin("Host")
    result = inline_rename(id, text, start=start)
    imgui.end()
    imgui.end_frame()
    return result


def _type(text: str) -> None:
    io = imgui.get_io()
    io.clear_input_keys()
    for char in text:
        io.add_input_character(ord(char))


def _key(key: imgui.Key, *, down: bool) -> None:
    imgui.get_io().add_key_event(key, down)


def _start(text: str = "Kitchen") -> None:
    assert _frame(text, start=True).kind is RenameKind.NONE
    for _ in range(2):  # the input takes a frame to become active
        assert _frame(text).kind is RenameKind.NONE
    assert is_renaming("row")


@pytest.mark.usefixtures("context")
def test_not_started_does_nothing() -> None:
    assert _frame("Kitchen").kind is RenameKind.NONE
    assert not is_renaming("row")


@pytest.mark.usefixtures("context")
def test_enter_commits_the_new_text_that_replaces_the_selected_name() -> None:
    _start()
    _type("Hall")
    _frame("Kitchen")
    _key(imgui.Key.enter, down=True)
    result = _frame("Kitchen")
    assert result == RenameResult(RenameKind.COMMIT, "Hall")
    assert not is_renaming("row")


@pytest.mark.usefixtures("context")
def test_enter_with_an_unchanged_text_cancels() -> None:
    _start()
    _key(imgui.Key.enter, down=True)
    assert _frame("Kitchen").kind is RenameKind.CANCEL


@pytest.mark.usefixtures("context")
def test_escape_cancels_even_after_typing() -> None:
    _start()
    _type("x")
    _frame("Kitchen")
    _key(imgui.Key.escape, down=True)
    assert _frame("Kitchen").kind is RenameKind.CANCEL
    assert not is_renaming("row")


@pytest.mark.usefixtures("context")
def test_empty_name_is_an_error_and_keeps_the_old_name() -> None:
    _start()
    for _ in range(len("Kitchen")):
        _key(imgui.Key.backspace, down=True)
        _frame("Kitchen")
        _key(imgui.Key.backspace, down=False)
        _frame("Kitchen")
    _key(imgui.Key.enter, down=True)
    result = _frame("Kitchen")
    assert result.kind is RenameKind.ERROR
    assert result.error == "empty"
    assert result.text == ""


@pytest.mark.usefixtures("context")
def test_losing_focus_commits_a_changed_text() -> None:
    _start()
    _type("Hall")
    _frame("Kitchen")
    result = _focus_elsewhere("Kitchen")
    assert result == RenameResult(RenameKind.COMMIT, "Hall")


@pytest.mark.usefixtures("context")
def test_losing_focus_cancels_an_unchanged_text() -> None:
    _start()
    result = _focus_elsewhere("Kitchen")
    assert result.kind is RenameKind.CANCEL


def _focus_elsewhere(text: str) -> RenameResult:
    """Click on empty space outside the input: the input loses its focus."""
    io = imgui.get_io()
    io.add_mouse_pos_event(700, 500)
    io.add_mouse_button_event(0, True)
    result = _frame(text)
    io.add_mouse_button_event(0, False)
    if result.kind is RenameKind.NONE:
        result = _frame(text)
    return result


@pytest.mark.usefixtures("context")
@pytest.mark.parametrize("escape", [True, False])
def test_outside_rename_survives_untouched_edit(escape: bool) -> None:
    _start()
    if escape:
        _key(imgui.Key.escape, down=True)
        result = _frame("External")
    else:
        result = _focus_elsewhere("External")
    assert result.kind is RenameKind.CANCEL


@pytest.mark.usefixtures("context")
def test_resume_buffer_after_skipped_frames() -> None:
    _start()
    _type("Hall")
    _frame("Kitchen")
    for _ in range(2):
        imgui.new_frame()
        imgui.end_frame()
    for _ in range(3):
        assert _frame("Kitchen").kind is RenameKind.NONE
    _key(imgui.Key.enter, down=True)
    assert _frame("Kitchen") == RenameResult(RenameKind.COMMIT, "Hall")
