"""Rename in place: the name of a list row or tree node turns into a text input after a
double-click or F2 and goes away again on Enter, Escape or when it loses the focus.

The caller draws the input instead of the name while :func:`is_renaming` and calls
:func:`inline_rename` every frame; the result says what to do with the new name.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from imgui_bundle import imgui


class RenameKind(Enum):
    NONE = "none"  # still editing, or not editing
    COMMIT = "commit"  # take over ``text``
    CANCEL = "cancel"  # keep the old name
    ERROR = "error"  # ``error`` says why ``text`` is not usable; keep the old name


@dataclass(frozen=True)
class RenameResult:
    kind: RenameKind
    text: str = ""
    error: str | None = None


NONE = RenameResult(RenameKind.NONE)
CANCEL = RenameResult(RenameKind.CANCEL)


@dataclass
class _Edit:
    buffer: str
    original: str
    frame: int
    seen_active: bool = False
    resuming: bool = False


_edits: dict[str, _Edit] = {}


def is_renaming(id: str) -> bool:
    return id in _edits


def cancel_rename(id: str) -> None:
    """Discard an edit when its row disappears or its project closes."""
    _edits.pop(id, None)


def reset() -> None:
    """Forget every edit (a new imgui context, or a test)."""
    _edits.clear()


def _finish(id: str, text: str, *, accept_unchanged: bool = False) -> RenameResult:
    original = _edits.pop(id).original
    if text == original and not accept_unchanged:
        return CANCEL
    text = text.strip()
    if not text:
        return RenameResult(RenameKind.ERROR, "", "empty")
    if text == original and not accept_unchanged:
        return CANCEL
    return RenameResult(RenameKind.COMMIT, text)


def inline_rename(
    id: str, text: str, *, start: bool, creating: bool = False
) -> RenameResult:
    """Draw the input of the rename ``id`` at the cursor, filling the row's width.

    ``start`` begins the rename of ``text`` (the first frame; the input gets the focus with its
    text selected). Enter commits the changed text, an unchanged one is a cancel (no edit, no
    undo step); Escape cancels; losing the focus commits a changed text and cancels an
    unchanged one. An empty name is an error and the old name stays. For a new row,
    use ``creating`` to accept the default name on Enter and discard the row on blur."""
    frame = imgui.get_frame_count()
    if start and id not in _edits:
        _edits[id] = _Edit(text, text, frame)
        imgui.set_keyboard_focus_here()
    edit = _edits.get(id)
    if edit is None:
        return NONE
    if frame > edit.frame + 1:
        edit.seen_active = False
        edit.resuming = True
        imgui.set_keyboard_focus_here()
    edit.frame = frame
    imgui.set_next_item_width(-1)
    flags = (
        imgui.InputTextFlags_.enter_returns_true | imgui.InputTextFlags_.auto_select_all
    )
    entered, edit.buffer = imgui.input_text(f"##rename_{id}", edit.buffer, flags)
    if imgui.is_item_active():
        edit.seen_active = True
        if edit.resuming:
            imgui.internal.get_input_text_state(imgui.get_item_id()).clear_selection()
            edit.resuming = False
    if edit.seen_active and imgui.is_key_pressed(imgui.Key.escape, False):
        cancel_rename(id)
        return CANCEL
    if entered:
        return _finish(id, edit.buffer, accept_unchanged=creating)
    if edit.seen_active and not imgui.is_item_active():
        if creating:
            cancel_rename(id)
            return CANCEL
        return _finish(id, edit.buffer)
    return NONE
