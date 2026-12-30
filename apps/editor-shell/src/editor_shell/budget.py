"""Space for the wide frame, in logical pixels."""

from dataclasses import dataclass
from math import floor
from typing import Literal

Side = Literal["left", "right"]

LEFT_RAIL = 52.0
LEFT_RAIL_LABELS = 184.0
RIGHT_RAIL = 56.0
LEFT_MIN = 180.0
LEFT_MAX = 520.0
RIGHT_MIN = 240.0
RIGHT_MAX = 560.0


@dataclass(frozen=True)
class Columns:
    left: float
    right: float
    editor: float


def columns(
    viewport: float,
    left: float,
    right: float,
    priority: Side,
    *,
    splitter: float = 44.0,
    left_rail: float = LEFT_RAIL,
) -> Columns:
    """Fit requested columns (zero means collapsed) beside the two rails.

    Below 1400 px the most recently expanded side wins. At larger widths the other side
    keeps at least its minimum. Splitters and edge strips share their gutters. The editor
    has half of the viewport when the rails and minimum column widths fit beside it.
    """
    if viewport < 1400 and left and right:
        left, right = (left, 0.0) if priority == "left" else (0.0, right)
    rail_width = left_rail + RIGHT_RAIL
    handles = 2 * splitter
    room = max(
        floor(viewport / 2 - rail_width - handles),
        (LEFT_MIN if left else 0) + (RIGHT_MIN if right else 0),
    )
    if left:
        left = min(max(LEFT_MIN, left), LEFT_MAX, room - (RIGHT_MIN if right else 0))
    if right:
        right = min(max(RIGHT_MIN, right), RIGHT_MAX, room - left)
    return Columns(left, right, viewport - rail_width - handles - left - right)
