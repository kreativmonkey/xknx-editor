import pytest
from editor_gui import theme as classic
from editor_gui.widgets.choice import choice_colors
from editor_gui.widgets.hint_colors import hint_colors
from imgui_bundle import hello_imgui, imgui

from editor_shell import theme
from editor_shell.app import ShellApp
from editor_shell.tests.demo import app as app
from editor_shell.tests.support import context as context
from editor_shell.tests.support import data_dir as data_dir
from editor_shell.widgets import tokens
from editor_shell.widgets.search_highlight import spans
from xknxeditor.app.settings import save_settings
from xknxeditor.app.word_search import search_words


def test_palette_spans_follow_casefolded_words() -> None:
    assert spans("Straße · Straße", search_words("STRASSE")) == [(0, 6), (9, 15)]
    assert spans("Küche", search_words("kuche")) == []


@pytest.mark.usefixtures("context")
@pytest.mark.parametrize("name", ["xknx_light", "xknx_dark"])
def test_shell_theme_covers_every_color_and_restores_the_choice(
    name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    save_settings("app", {"shell_theme": name})
    monkeypatch.setattr(theme, "system_theme", lambda: theme.LIGHT_THEME)
    params = hello_imgui.RunnerParams()
    assert theme.configure(params) == name
    assert not params.imgui_window_params.remember_theme
    assert len(theme.COL_ROLES) == int(imgui.Col_.count)
    theme.apply_xknx(theme.THEMES[name])
    assert tokens.current_theme() == theme.THEMES[name]
    bg = imgui.get_style().color_(imgui.Col_.window_bg)
    assert bg.x == tokens.color("bg.surface").x
    assert (bg.x > 0.5) == (name == "xknx_light")
    assert imgui.get_style().frame_rounding == 4


@pytest.fixture
def runner(
    context: imgui.IO, monkeypatch: pytest.MonkeyPatch
) -> hello_imgui.RunnerParams:
    params = hello_imgui.RunnerParams()
    monkeypatch.setattr(hello_imgui, "get_runner_params", lambda: params)
    params.imgui_window_params.tweaked_theme.theme = classic.LIGHT_THEME
    return params


def test_dark_replaces_light_widget_colors(runner: hello_imgui.RunnerParams) -> None:
    classic.apply_style()
    assert choice_colors() and hint_colors()
    theme.apply_xknx(tokens.Theme.DARK)
    assert choice_colors() is None and hint_colors() is None


def test_matching_base_on_start_and_live_switch(
    app: ShellApp, runner: hello_imgui.RunnerParams, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(theme, "system_theme", lambda: classic.LIGHT_THEME)
    save_settings("app", {"shell_theme": "xknx_dark"})
    theme.configure(runner)
    base = runner.imgui_window_params.tweaked_theme
    assert base.theme == classic.DARK_THEME
    for name in ("xknx_light", "xknx_dark"):
        app._set_theme(classic.LIGHT_THEME.name)
        assert choice_colors() and hint_colors()
        app._set_theme(name)
        assert base.theme == (
            classic.LIGHT_THEME if name == "xknx_light" else classic.DARK_THEME
        )
        assert choice_colors() is None and hint_colors() is None


@pytest.mark.parametrize("palette", [True, False])
def test_quick_theme_can_switch_to_base(
    app: ShellApp,
    runner: hello_imgui.RunnerParams,
    monkeypatch: pytest.MonkeyPatch,
    palette: bool,
) -> None:
    app._set_theme("xknx_light")
    names = dict(theme.choices())
    light = names[classic.LIGHT_THEME.name]
    if palette:
        actions = {item.label: item.action for item in app._palette_commands()}
        assert names["xknx_light"] not in actions
        assert names["xknx_dark"] in actions
        actions[light]()
    else:
        checked: dict[str, bool] = {}

        def menu(
            label: str, shortcut: str, selected: bool, *args: object
        ) -> tuple[bool, bool]:
            checked[label] = selected
            return label == light, selected

        monkeypatch.setattr(imgui, "menu_item", menu)
        monkeypatch.setattr(imgui, "separator", lambda: None)
        monkeypatch.setattr(imgui, "begin_menu", lambda *_: False)
        app._render_view_menu()
        assert checked[names["xknx_light"]] and not checked[light]
    assert theme.configure(runner) == classic.LIGHT_THEME.name


def test_customize_theme_survives_restart(
    app: ShellApp, runner: hello_imgui.RunnerParams, monkeypatch: pytest.MonkeyPatch
) -> None:
    app._set_theme(classic.LIGHT_THEME.name)
    monkeypatch.setattr(classic, "begin_combo", lambda *_: True)
    monkeypatch.setattr(classic, "end_combo", lambda: None)
    monkeypatch.setattr(
        imgui,
        "selectable",
        lambda label, *_: (label == classic.theme_name(classic.DARK_THEME), False),
    )
    imgui.new_frame()
    imgui.begin("Customize")
    app._theme_window._render_theme(runner.imgui_window_params.tweaked_theme)
    imgui.end()
    imgui.render()
    assert theme.configure(hello_imgui.RunnerParams()) == classic.DARK_THEME.name


def test_body_and_captions_follow_the_saved_scale(
    app: ShellApp, runner: hello_imgui.RunnerParams
) -> None:
    classic.set_font_scale(1.25)
    app._start_style()
    imgui.new_frame()
    try:
        assert imgui.get_font_size() == 20
        for style in (tokens.TypeStyle.body, tokens.TypeStyle.body_strong):
            with tokens.push_type(style):
                assert imgui.get_font_size() == 20
        for style in (tokens.TypeStyle.caption, tokens.TypeStyle.label):
            with tokens.push_type(style):
                assert imgui.get_font_size() == 18
    finally:
        imgui.end_frame()


def test_view_and_settings_share_the_persisted_font_scale(
    app: ShellApp, runner: hello_imgui.RunnerParams, monkeypatch: pytest.MonkeyPatch
) -> None:
    setting = next(s for s in app._general_settings() if s.key == "font_scale")
    monkeypatch.setattr(
        imgui, "begin_menu", lambda label, *_: label.startswith(setting.label())
    )
    monkeypatch.setattr(imgui, "end_menu", lambda: None)
    monkeypatch.setattr(imgui, "separator", lambda: None)
    monkeypatch.setattr(imgui, "menu_item", lambda label, *_: (label == "125 %", False))
    app._render_view_menu()
    assert setting.get is not None
    assert setting.get() == 125
    assert classic.saved_font_scale() == 1.25
    actions = {item.label: item.action for item in app._palette_commands()}
    actions[f"{setting.label()} 100 %"]()
    assert setting.get() == 100
    assert classic.saved_font_scale() == 1.0


@pytest.mark.parametrize("palette", list(tokens.Theme))
def test_hosted_tabs_mark_the_active_one(
    app: ShellApp,
    runner: hello_imgui.RunnerParams,
    monkeypatch: pytest.MonkeyPatch,
    palette: tokens.Theme,
) -> None:
    from editor_gui.widgets.tabs import begin_tab_bar

    def panel() -> None:
        assert begin_tab_bar("##fixture")
        for label in ("Parameters", "Group Objects"):
            if imgui.begin_tab_item(label)[0]:
                imgui.end_tab_item()
        imgui.end_tab_bar()

    theme.apply_xknx(palette)
    monkeypatch.setattr(app.shell, "render", panel)
    monkeypatch.setattr(app, "poll_frame", lambda: None)
    for _ in range(2):
        imgui.new_frame()
        imgui.set_next_window_size(imgui.ImVec2(480, 200))
        imgui.begin("Hosted")
        app.draw_workspace()
        colors = [v.col for v in imgui.get_window_draw_list().vtx_buffer]
        imgui.end()
        imgui.render()
    assert tokens.color_u32("accent") in colors
