import pytest
from imgui_bundle import hello_imgui, imgui

from editor_shell import theme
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
