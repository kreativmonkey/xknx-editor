from typing import Never

from editor_concept.errors import ApiError
from xknxeditor.app.i18n import get_locale


def tr(en: str, de: str) -> str:
    return de if get_locale().startswith("de") else en


def missing() -> Never:
    raise ApiError(404, "not_found", tr("Item not found.", "Eintrag nicht gefunden."))


def busy(reason: str = "") -> Never:
    raise ApiError(423, "busy", reason or tr("Project busy.", "Projekt belegt."))


def refused(reason: str = "") -> Never:
    raise ApiError(
        422, "refused", reason or tr("No change possible.", "Keine Änderung möglich.")
    )


def stale() -> Never:
    raise ApiError(
        409,
        "stale",
        tr(
            "Review the current project before applying.",
            "Bitte den aktuellen Projektstand erneut prüfen.",
        ),
    )
