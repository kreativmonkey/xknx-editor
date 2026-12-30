"""Shell palettes layered over the editor's spacing and font settings."""

from editor_gui.theme import (
    DARK_THEME,
    LIGHT_THEME,
    _disabled_button,  # pyright: ignore[reportPrivateUsage]
    system_theme,
    theme_menu_groups,
)
from editor_gui.widgets.choice import set_choice_colors
from editor_gui.widgets.dpi import px
from editor_gui.widgets.hint_colors import set_hint_colors
from imgui_bundle import hello_imgui, imgui

from editor_shell.strings import S
from editor_shell.widgets import tokens
from xknxeditor.app.settings import load_settings

THEMES = {"xknx_light": tokens.Theme.LIGHT, "xknx_dark": tokens.Theme.DARK}


def xknx_choices() -> list[tuple[str, str]]:
    return [
        ("xknx_light", S.THEME_XKNX_LIGHT),
        ("xknx_dark", S.THEME_XKNX_DARK),
    ]


def choices() -> list[tuple[str, str]]:
    return [
        *xknx_choices(),
        *(
            (theme.name, label)
            for group in theme_menu_groups()
            for label, theme in group
        ),
    ]


def configure(params: hello_imgui.RunnerParams) -> str:
    window = params.imgui_window_params
    window.remember_theme = False
    name = load_settings("app").get("shell_theme")
    legacy = {theme.name: theme for group in theme_menu_groups() for _, theme in group}
    if isinstance(name, str) and name in legacy:
        window.tweaked_theme.theme = legacy[name]
        return name
    if not isinstance(name, str) or name not in THEMES:
        name = "xknx_light" if system_theme() == LIGHT_THEME else "xknx_dark"
    window.tweaked_theme.theme = base_theme(name)
    return name


def base_theme(name: str) -> hello_imgui.ImGuiTheme_:
    return LIGHT_THEME if THEMES[name] == tokens.Theme.LIGHT else DARK_THEME


def _c(role: str, alpha: float = 1.0) -> tuple[str, float]:
    return (role, alpha)


# Every imgui color slot: (role, alpha factor). The slots imgui draws as overlays or leaves
# transparent by default get alpha factors; none keeps a stock value.
COL_ROLES: dict[imgui.Col_, tuple[str, float]] = {
    imgui.Col_.text: _c("text.primary"),
    # Hosted labels, table metadata and input hints use TextDisabled.
    # Disabled controls still use DisabledAlpha or the disabled button style.
    imgui.Col_.text_disabled: _c("text.secondary"),
    imgui.Col_.window_bg: _c("bg.surface"),
    imgui.Col_.child_bg: _c("bg.surface"),
    imgui.Col_.popup_bg: _c("bg.raised"),
    imgui.Col_.border: _c("border.control"),
    imgui.Col_.border_shadow: _c("border.subtle", 0.0),
    imgui.Col_.frame_bg: _c("bg.inset"),
    imgui.Col_.frame_bg_hovered: _c("bg.raised"),
    imgui.Col_.frame_bg_active: _c("bg.raised"),
    imgui.Col_.title_bg: _c("bg.canvas"),
    imgui.Col_.title_bg_active: _c("bg.canvas"),
    imgui.Col_.title_bg_collapsed: _c("bg.canvas"),
    imgui.Col_.menu_bar_bg: _c("bg.canvas"),
    imgui.Col_.scrollbar_bg: _c("bg.surface", 0.0),
    imgui.Col_.scrollbar_grab: _c("border.strong"),
    imgui.Col_.scrollbar_grab_hovered: _c("border.control"),
    imgui.Col_.scrollbar_grab_active: _c("text.secondary"),
    imgui.Col_.check_mark: _c("accent.link"),
    imgui.Col_.slider_grab: _c("accent"),
    imgui.Col_.slider_grab_active: _c("accent.hover"),
    imgui.Col_.button: _c("bg.raised"),
    imgui.Col_.button_hovered: _c("border.strong"),
    imgui.Col_.button_active: _c("bg.selected"),
    imgui.Col_.header: _c("bg.selected"),
    imgui.Col_.header_hovered: _c("bg.hover"),
    imgui.Col_.header_active: _c("bg.selected"),
    imgui.Col_.separator: _c("border.subtle"),
    imgui.Col_.separator_hovered: _c("accent.marker"),
    imgui.Col_.separator_active: _c("accent.marker"),
    imgui.Col_.resize_grip: _c("border.subtle", 0.0),
    imgui.Col_.resize_grip_hovered: _c("accent.marker", 0.6),
    imgui.Col_.resize_grip_active: _c("accent.marker"),
    imgui.Col_.input_text_cursor: _c("text.primary"),
    imgui.Col_.tab_hovered: _c("bg.hover"),
    imgui.Col_.tab: _c("bg.surface"),
    imgui.Col_.tab_selected: _c("bg.surface"),
    imgui.Col_.tab_selected_overline: _c("accent"),
    imgui.Col_.tab_dimmed: _c("bg.surface"),
    imgui.Col_.tab_dimmed_selected: _c("bg.surface"),
    imgui.Col_.tab_dimmed_selected_overline: _c("accent"),
    imgui.Col_.docking_preview: _c("accent.marker", 0.4),
    imgui.Col_.docking_empty_bg: _c("bg.canvas"),
    imgui.Col_.plot_lines: _c("accent.marker"),
    imgui.Col_.plot_lines_hovered: _c("status.warning"),
    imgui.Col_.plot_histogram: _c("accent"),
    imgui.Col_.plot_histogram_hovered: _c("accent.hover"),
    imgui.Col_.table_header_bg: _c("bg.inset"),
    imgui.Col_.table_border_strong: _c("border.strong"),
    imgui.Col_.table_border_light: _c("border.subtle"),
    imgui.Col_.table_row_bg: _c("bg.surface", 0.0),
    imgui.Col_.table_row_bg_alt: _c("bg.hover"),
    imgui.Col_.text_link: _c("accent.link"),
    imgui.Col_.text_selected_bg: _c("accent.marker", 0.35),
    imgui.Col_.tree_lines: _c("border.strong"),
    imgui.Col_.drag_drop_target: _c("accent.marker"),
    imgui.Col_.drag_drop_target_bg: _c("bg.selected"),
    imgui.Col_.unsaved_marker: _c("status.warning"),
    imgui.Col_.nav_cursor: _c("accent.marker"),
    imgui.Col_.nav_windowing_highlight: _c("accent.marker", 0.7),
    imgui.Col_.nav_windowing_dim_bg: _c("bg.canvas", 0.4),
    imgui.Col_.modal_window_dim_bg: _c("bg.canvas", 0.4),
    imgui.Col_.checkbox_selected_bg: _c("bg.inset"),
}


def _role_color(role: str, alpha: float = 1.0) -> imgui.ImVec4:
    c = tokens.color(role)
    return imgui.ImVec4(c.x, c.y, c.z, c.w * alpha)


def apply_xknx(t: tokens.Theme) -> None:
    """Build the whole imgui style from the tokens of ``t``: every color slot (:data:`COL_ROLES`),
    the radii (0 for panels, 4 for controls, 6 for popups and dialogs).
    Token lookups follow the theme from here on."""
    set_choice_colors(None)
    set_hint_colors(None)
    tokens.set_theme(t)
    style = imgui.get_style()
    for col, (role, alpha) in COL_ROLES.items():
        style.set_color_(col, _role_color(role, alpha))
    style.child_rounding = 0.0
    style.frame_rounding = 4.0
    style.grab_rounding = 4.0
    style.tab_rounding = 4.0
    style.tab_bar_overline_size = px(2)
    style.scrollbar_rounding = 4.0
    style.window_rounding = 6.0
    style.popup_rounding = 6.0
    _disabled_button.update(
        {
            imgui.Col_.button: tokens.color("bg.inset"),
            imgui.Col_.border: tokens.color("border.subtle"),
            imgui.Col_.text: tokens.color("text.disabled"),
        }
    )
