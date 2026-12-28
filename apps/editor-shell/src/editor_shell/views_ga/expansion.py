"""Expansion controls and the initial preference of the New Group Addresses tree."""

from typing import Literal

from editor_shell.views_ga.strings import S

from xknxeditor.app.settings import load_settings, save_settings
from xknxeditor.app.settings_model import Setting

Expansion = Literal["collapsed", "main", "all"]
TreeLocation = Literal["sidebar", "tab"]
ExpansionAction = Literal["expand", "collapse", "expand_all", "collapse_all"]
_KEY = "ga_tree_expand"


def saved_expansion() -> Expansion:
    value = str(load_settings("app").get(_KEY))
    return value if value in ("collapsed", "main", "all") else "main"


def expansion_setting() -> Setting:
    def save(value: object) -> None:
        data = load_settings("app")
        data[_KEY] = str(value)
        save_settings("app", data)

    return Setting(
        _KEY,
        lambda: S.GA_TREE_EXPANSION,
        "choice",
        get=saved_expansion,
        set=save,
        choices=lambda: [
            ("collapsed", S.GA_TREE_EXPANSION_COLLAPSED),
            ("main", S.GA_TREE_EXPANSION_MAIN),
            ("all", S.GA_TREE_EXPANSION_ALL),
        ],
    )
