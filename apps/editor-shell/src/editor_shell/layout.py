"""The shell's layout by the width it has: ``wide`` (from 1000 px: two rails and their side
columns frame the editor), ``medium`` (600 to 999 px: the sidebar as icons, the list as
a drawer) and ``narrow`` (below 600 px: the navigation as a drawer, the list and the editor one
after the other with a back button)."""

from __future__ import annotations

from typing import Literal

Form = Literal["wide", "medium", "narrow"]


def form(width: float) -> Form:
    """The layout for a shell ``width`` logical pixels wide."""
    if width >= 1000:
        return "wide"
    return "medium" if width >= 600 else "narrow"
