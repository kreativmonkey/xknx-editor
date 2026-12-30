"""Accent- and typo-tolerant matching for word searches that rank exact hits first."""

from __future__ import annotations

import re
from functools import lru_cache
from unicodedata import combining, normalize

from xknxeditor.app.word_search import Words, search_words

_UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue"})
_TOKENS = re.compile(r"[^\W\d_]+", re.UNICODE)


def _forms(text: str) -> tuple[str, ...]:
    text = normalize("NFC", text.casefold())
    transliterated = text.translate(_UMLAUTS)
    folded = "".join(char for char in normalize("NFKD", text) if not combining(char))
    if transliterated == text:
        return (folded,)
    alternate = "".join(
        char for char in normalize("NFKD", transliterated) if not combining(char)
    )
    return (folded, alternate)


@lru_cache(maxsize=8192)
def _prepare(text: str) -> tuple[tuple[str, ...], Words]:
    forms = _forms(text)
    tokens = tuple(
        dict.fromkeys(token for form in forms for token in _TOKENS.findall(form))
    )
    return forms, tokens


def _close(word: str, token: str) -> bool:
    """One substitution or adjacent swap, or omitted letters as in the concept search."""
    if len(word) == len(token):
        differences = [i for i, char in enumerate(word) if char != token[i]]
        if len(differences) <= 1:
            return True
        if len(differences) != 2:
            return False
        first, second = differences
        return (
            second == first + 1
            and word[first] == token[second]
            and word[second] == token[first]
        )
    if abs(len(word) - len(token)) > (2 if len(word) >= 7 else 1):
        return False
    shorter, longer = (word, token) if len(word) < len(token) else (token, word)
    letters = iter(longer)
    return all(char in letters for char in shorter)


class TolerantWords:
    """One compiled query. Use after the ordinary word match to preserve exact ranking."""

    def __init__(self, query: str) -> None:
        self._words = tuple(_forms(word) for word in search_words(query))
        self._close = lru_cache(maxsize=8192)(_close)

    def matches(self, text: str) -> bool:
        """Whether every query word is present or has a close token in the row."""
        forms, tokens = _prepare(text)
        for word in self._words:
            if any(part in form for part in word for form in forms):
                continue
            if not any(
                self._close(part, token)
                for part in word
                if len(part) >= 4 and part.isalpha()
                for token in tokens
            ):
                return False
        return True
