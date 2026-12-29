import re
from contextlib import AbstractContextManager
from typing import Never

from editor_concept.errors import ApiError
from xknxeditor.app.i18n import get_locale, in_locale


def tr(en: str, de: str) -> str:
    return de if get_locale().startswith("de") else en


# Why the project refuses a value, which it says in English only.
_REASONS = [
    (
        r"value (.+) is not an integer",
        "{} is not a whole number.",
        "{} ist keine ganze Zahl.",
    ),
    (r"value (.+) is not a number", "{} is not a number.", "{} ist keine Zahl."),
    (
        r"value .+ outside (\S+?)\.\.(\S+)",
        "Allowed values are {} to {}.",
        "Erlaubt sind Werte von {} bis {}.",
    ),
    (
        r"value (.+) is not a valid option",
        "{} is not one of the choices.",
        "{} steht nicht zur Auswahl.",
    ),
    (
        r"value (.+) does not match the required format",
        "{} does not have the required format.",
        "{} hat nicht das verlangte Format.",
    ),
    (
        r"text longer than (\d+) characters",
        "At most {} characters are allowed.",
        "Höchstens {} Zeichen sind erlaubt.",
    ),
]


def reason(text: str) -> str:
    """The reason for a refused value in the user's language, if it is a known one."""
    for pattern, en, de in _REASONS:
        if found := re.fullmatch(pattern, text, re.DOTALL):
            quotes = tr("“{}”", "„{}“")
            # A value comes as Python writes a string, a limit as it is.
            parts = (
                quotes.format(x[1:-1]) if x[0] in "'\"" else x for x in found.groups()
            )
            return tr(en, de).format(*parts)
    return text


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


def page_locale() -> AbstractContextManager[None]:
    """Use the page language for service messages, including translated refusals."""
    return in_locale(tr("en", "de"))
