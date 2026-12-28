"""Keep the outgoing view mounted until ImGui has delivered its edit on blur."""

from __future__ import annotations

from dataclasses import dataclass

from imgui_bundle import imgui


def edit_being_stored() -> bool:
    data = imgui.get_current_context().deactivated_item_data
    return (
        data.id_ != 0
        and data.has_been_edited_before
        and data.elapse_frame >= imgui.get_frame_count()
    )


def edit_blocks_transition() -> bool:
    return bool(imgui.get_current_context()) and (
        bool(imgui.internal.get_active_id()) or edit_being_stored()
    )


@dataclass
class EditBarrier:
    """Keep the outgoing view mounted through at most two explicit blur cycles."""

    _cycles: int = 0
    _resume_frame: int | None = None

    def ready(self) -> bool:
        context = imgui.get_current_context()
        if not context:
            return True
        frame = imgui.get_frame_count()
        if self._resume_frame is not None and frame < self._resume_frame:
            return False
        if self._cycles == 2:
            return True
        # Let an existing blur commit once before clearing a different active item.
        if self._resume_frame is None and edit_being_stored():
            self._resume_frame = min(
                frame + 2, context.deactivated_item_data.elapse_frame + 1
            )
            return False
        if not imgui.internal.get_active_id():
            return True
        imgui.internal.clear_active_id()
        self._cycles += 1
        self._resume_frame = frame + 2
        return False
