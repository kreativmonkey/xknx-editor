"""Design tokens of the "New" UI: color roles per theme, the spacing scale, the type scale and
the density presets.

Fonts: ImGui 1.92 rasterizes a font at any size on demand, so :func:`font` returns the face and
the size and the caller pushes both (:func:`push_type` does). That needs the backend flag
``renderer_has_textures``; the OpenGL3 backends of imgui-bundle 1.93 that the desktop app runs on
set it (the string is in the bundled backend; the headless tests set the flag themselves).
"""

from __future__ import annotations

from collections.abc import Generator, Mapping
from contextlib import contextmanager
from enum import Enum

from editor_gui.widgets import fonts
from editor_gui.widgets.dpi import px
from imgui_bundle import imgui


class Theme(Enum):
    DARK = "dark"
    LIGHT = "light"


_STATUS = ("success", "warning", "error", "info")

_DARK: dict[str, str] = {
    "bg.canvas": "#1E1F22",
    "bg.region.rail": "#1A1B1E",
    "bg.region.side": "#232427",
    "bg.region.editor": "#2B2D30",
    "bg.region.aux": "#232427",
    "bg.surface": "#2B2D30",
    "bg.raised": "#393B40",
    "bg.inset": "#232427",
    "bg.hover": "#FFFFFF0F",
    "bg.selected": "#253658",
    "border.subtle": "#393B40",
    "border.strong": "#4E5157",
    "border.control": "#858990",
    "text.primary": "#DFE1E5",
    "text.secondary": "#A5A8B0",
    "text.disabled": "#6F737A",
    "accent": "#3370E8",
    "accent.marker": "#93B3F3",
    "accent.hover": "#2B62D3",
    "accent.text": "#FFFFFF",
    "accent.link": "#93B3F3",
    "status.success": "#5FB865",
    "status.warning": "#E5A63B",
    "status.error": "#F86775",
    "status.info": "#6395F8",
    "status.success.text": "#79C37E",
    "status.warning.text": "#E5A73D",
    "status.error.text": "#FA96A0",
    "status.info.text": "#8FB3FA",
}

_LIGHT: dict[str, str] = {
    "bg.canvas": "#F7F8FA",
    "bg.region.rail": "#ECEEF2",
    "bg.region.side": "#F5F6F8",
    "bg.region.editor": "#FFFFFF",
    "bg.region.aux": "#F5F6F8",
    "bg.surface": "#FFFFFF",
    "bg.raised": "#FFFFFF",
    "bg.inset": "#F2F3F5",
    "bg.hover": "#0000000A",
    "bg.selected": "#DCE7FF",
    "border.subtle": "#EBECF0",
    "border.strong": "#C9CCD6",
    "border.control": "#7A7E8A",
    "text.primary": "#1E1F22",
    "text.secondary": "#64666D",
    "text.disabled": "#A8ADBD",
    "accent": "#3370E8",
    "accent.marker": "#3370E8",
    "accent.hover": "#2E5FC9",
    "accent.text": "#FFFFFF",
    "accent.link": "#2B5EC3",
    "status.success": "#1F843A",
    "status.warning": "#A76400",
    "status.error": "#D1293D",
    "status.info": "#3370E8",
    "status.success.text": "#1B7232",
    "status.warning.text": "#8E5500",
    "status.error.text": "#BC2537",
    "status.info.text": "#2B5EC3",
}


def _subtle(theme: Mapping[str, str], percent: float) -> dict[str, str]:
    """``status.*.subtle``: the status color at ``percent`` on ``bg.surface``, as opaque hex."""
    surface = _rgb(theme["bg.surface"])
    out: dict[str, str] = {}
    for kind in _STATUS:
        fg = _rgb(theme[f"status.{kind}"])
        mixed = (round(fg[i] * percent + surface[i] * (1 - percent)) for i in range(3))
        out[f"status.{kind}.subtle"] = "#" + "".join(f"{v:02X}" for v in mixed)
    return out


def _rgb(hex_color: str) -> tuple[int, int, int]:
    return int(hex_color[1:3], 16), int(hex_color[3:5], 16), int(hex_color[5:7], 16)


ROLES: Mapping[Theme, Mapping[str, str]] = {
    Theme.DARK: {**_DARK, **_subtle(_DARK, 0.15)},
    Theme.LIGHT: {**_LIGHT, **_subtle(_LIGHT, 0.10)},
}

# Data colors (DPT enums, timeline series, bus diagram): 8 steps, used in order.
CATEGORICAL: tuple[str, ...] = (
    "#3574F0",
    "#E08855",
    "#2AA79B",
    "#9A6DD7",
    "#D4A72C",
    "#D9578C",
    "#5FA463",
    "#8C8F96",
)

_theme = Theme.DARK


def set_theme(t: Theme) -> None:
    global _theme
    _theme = t


def current_theme() -> Theme:
    return _theme


def hex_to_vec4(hex_color: str) -> imgui.ImVec4:
    """``#RRGGBB`` or ``#RRGGBBAA`` as an ImVec4."""
    r, g, b = _rgb(hex_color)
    alpha = int(hex_color[7:9], 16) if len(hex_color) == 9 else 255
    return imgui.ImVec4(r / 255, g / 255, b / 255, alpha / 255)


def color(role: str) -> imgui.ImVec4:
    """The color of ``role`` in the active theme (KeyError for an unknown role)."""
    return hex_to_vec4(ROLES[_theme][role])


def color_u32(role: str) -> int:
    """:func:`color` packed for the draw list (needs an active imgui context)."""
    return imgui.get_color_u32(color(role))


_SPACE = {0.5: 2.0, 1: 4.0, 2: 8.0, 3: 12.0, 4: 16.0, 6: 24.0, 8: 32.0}


def space(step: float) -> float:
    """A step of the 4 px grid (0.5, 1, 2, 3, 4, 6, 8) in pixels at the current scaling."""
    return px(_SPACE[step])


def touch_height(base: float) -> float:
    """A control height of ``base`` px at 100 %, but at least 44 px while a finger is used."""
    from editor_gui import web

    return px(max(base, 44.0)) if web.touch_used() else px(base)


@contextmanager
def touch_frame_padding(minimum: float = 0.0) -> Generator[None]:
    """Give frame-based controls the touch minimum and at least ``minimum`` logical pixels."""
    padding = imgui.get_style().frame_padding
    height = max(imgui.get_frame_height(), touch_height(minimum))
    imgui.push_style_var(
        imgui.StyleVar_.frame_padding,
        imgui.ImVec2(padding.x, (height - imgui.get_font_size()) / 2),
    )
    try:
        yield
    finally:
        imgui.pop_style_var()


class TypeStyle(Enum):
    caption = "caption"
    body = "body"
    body_strong = "body_strong"
    label = "label"
    title = "title"
    heading = "heading"
    display = "display"
    mono = "mono"


BODY_SIZE = 16.0

# Style -> (size at 100 %, face).
_TYPE: dict[TypeStyle, tuple[float, str]] = {
    TypeStyle.caption: (14.0, "regular"),
    TypeStyle.body: (BODY_SIZE, "regular"),
    TypeStyle.body_strong: (BODY_SIZE, "bold"),
    TypeStyle.label: (14.0, "bold"),
    TypeStyle.title: (18.0, "bold"),
    TypeStyle.heading: (23.0, "semilight"),
    TypeStyle.display: (32.0, "semilight"),
    TypeStyle.mono: (BODY_SIZE, "mono"),
}


def font(style: TypeStyle) -> tuple[imgui.ImFont, float]:
    """The face and unscaled base size passed to ImGui. A face that is not loaded (before
    ``load_fonts``, or a variant that failed) falls back to the current font."""
    size, face = _TYPE[style]
    loaded = {
        "regular": lambda: None,
        "semilight": lambda: None,
        "bold": fonts.bold_font,
        "mono": fonts.monospace_font,
    }[face]()
    # PushFont applies both FontScaleDpi and FontScaleMain. px() here would scale twice.
    return (loaded if loaded is not None else imgui.get_font()), size


@contextmanager
def push_type(style: TypeStyle) -> Generator[None]:
    """Draw in a type style."""
    face, size = font(style)
    imgui.push_font(face, size)
    try:
        yield
    finally:
        imgui.pop_font()


class Density(Enum):
    COMPACT = "compact"
    COMFORTABLE = "comfortable"


# Style var -> (compact, comfortable) at 100 % scaling; the "Density presets" table.
_VEC2_VARS = (
    (imgui.StyleVar_.frame_padding, (6, 3), (10, 6)),
    (imgui.StyleVar_.item_spacing, (8, 4), (8, 8)),
    (imgui.StyleVar_.item_inner_spacing, (4, 4), (6, 6)),
    (imgui.StyleVar_.cell_padding, (6, 2), (8, 6)),
    (imgui.StyleVar_.window_padding, (8, 8), (24, 24)),
)
_SCROLLBAR = (10.0, 14.0)


@contextmanager
def use_density(d: Density) -> Generator[None]:
    """Push the style vars of a density preset. Under touch the comfortable preset is used
    whatever ``d`` is."""
    from editor_gui import web

    comfortable = d is Density.COMFORTABLE or web.touch_used()
    index = 1 if comfortable else 0
    for var, compact, roomy in _VEC2_VARS:
        x, y = (compact, roomy)[index]
        imgui.push_style_var(var, imgui.ImVec2(px(x), px(y)))
    imgui.push_style_var(imgui.StyleVar_.scrollbar_size, px(_SCROLLBAR[index]))
    try:
        yield
    finally:
        imgui.pop_style_var(len(_VEC2_VARS) + 1)
