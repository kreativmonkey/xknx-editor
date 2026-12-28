"""Fuzzy matching of group addresses, names and data point types."""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from unicodedata import combining, normalize

_SEPARATORS = "_- ./:"
_ADDRESS_SEPARATOR = re.compile(r"[./:_-]")
_ADDRESS = re.compile(r"\d+\.\*|\d+(?:[./:_-]\d+)*")
_ADDRESS_QUERY = re.compile(r"\d+(?:[./:_-]\d+)*[./:_-]?")
_LATER_STARTS = 8


@lru_cache(maxsize=8192)
def fold(text: str) -> str:
    """Case and accent folding, retaining separators for word and address boundaries."""
    word = text.casefold()
    if word.isascii():
        return word
    return "".join(char for char in normalize("NFKD", word) if not combining(char))


def _separator(char: str) -> bool:
    return char in _SEPARATORS or char.isspace()


@dataclass(frozen=True, slots=True)
class SearchText:
    """An indexed field for callers that keep rows between searches."""

    source: str
    folded: str
    compact: str
    starts: frozenset[int]


@lru_cache(maxsize=8192)
def prepare(text: str) -> SearchText:
    """Prepare a field once when a caller already indexes the data it displays."""
    chars: list[str] = []
    starts: set[int] = set()
    previous = ""
    folded = fold(text)
    for char in folded:
        if not _separator(char):
            if not previous.isalnum():
                starts.add(len(chars))
            chars.append(char)
        previous = char
    return SearchText(text, folded, "".join(chars), frozenset(starts))


class Query:
    """One user query, compiled once and matched against any number of rows or fields."""

    def __init__(self, text: str) -> None:
        self._pattern = prepare(text).compact
        raw = "".join(fold(text).split()) if self._pattern else ""
        address: list[str] = (
            _ADDRESS_SEPARATOR.split(raw) if _ADDRESS_QUERY.fullmatch(raw) else []
        )
        self._components: tuple[str, ...] = tuple(address) if len(address) > 1 else ()
        self._number = address[0] if len(address) == 1 else ""
        self._matches: dict[str, bool] = {}
        self._spans: dict[str, tuple[tuple[int, int], ...]] = {}

    def __bool__(self) -> bool:
        return bool(self._pattern)

    def match(self, text: str) -> bool:
        """Whether the text matches."""
        if text not in self._matches:
            self._matches[text] = self.score(text) is not None
        return self._matches[text]

    def score(self, text: str | SearchText) -> float | None:
        """Match quality, with higher scores first and None for a miss."""
        return self._fuzzy_score(text)

    def spans(self, text: str) -> list[tuple[int, int]]:
        """Matched character ranges in the source text, for fuzzy highlighting."""
        if not self._pattern:
            return []
        if text not in self._spans:
            self._spans[text] = tuple(self._find_spans(text))
        return list(self._spans[text])

    def _find_spans(self, text: str) -> list[tuple[int, int]]:
        indices: list[int] = []
        if self._fuzzy_score(text, indices) is None:
            return []
        offsets: list[tuple[int, int]] = []
        for index, char in enumerate(text):
            end = index + 1
            while end < len(text) and combining(text[end]):
                end += 1
            offsets.extend(
                (index, end) for folded in fold(char) if not _separator(folded)
            )
        spans: list[tuple[int, int]] = []
        for index in indices:
            start, end = offsets[index]
            if spans and start <= spans[-1][1]:
                spans[-1] = (spans[-1][0], end)
            else:
                spans.append((start, end))
        return spans

    def _fuzzy_score(
        self, text: str | SearchText, indices: list[int] | None = None
    ) -> int | None:
        pattern = self._pattern
        field = prepare(text) if isinstance(text, str) else text
        haystack, starts = field.compact, field.starts
        length = len(pattern)
        if not length or length > len(haystack):
            return None
        if self._components:
            return self._address_score(field.folded, indices)

        exact = haystack.find(pattern)
        if exact >= 0:
            if indices is not None:
                indices.extend(range(exact, exact + length))
            score = max(0, 8 + length + 8 * (length - 1) - exact)
            if exact in starts:
                score += 6
        else:
            first = haystack.find(pattern[0])
            if first < 0:
                return None
            hit = self._subsequence_score(field, first)
            if hit is None:
                return (
                    None  # a later start cannot find characters missing after this one
                )
            best = first
            start = first
            remaining = _LATER_STARTS
            while remaining and (start := haystack.find(pattern[0], start + 1)) >= 0:
                if start not in starts:
                    continue
                remaining -= 1
                later = self._subsequence_score(field, start)
                if later is None:
                    break
                if later > hit:
                    hit, best = later, start
            if hit < 0:
                return None
            score = hit
            if indices is not None:
                self._subsequence_score(field, best, indices)

        if self._number:
            raw = field.folded
            end = len(self._number)
            if raw.startswith(self._number) and (
                len(raw) == end or _separator(raw[end])
            ):
                score += 40
        return score

    def _subsequence_score(
        self, field: SearchText, start: int, indices: list[int] | None = None
    ) -> int | None:
        score = len(self._pattern) + (6 if start in field.starts else 0)
        previous = start
        if indices is not None:
            indices.append(start)
        for char in self._pattern[1:]:
            index = field.compact.find(char, previous + 1)
            if index < 0:
                return None
            if indices is not None:
                indices.append(index)
            if index == previous + 1:
                score += 8
            if index in field.starts:
                score += 6
            previous = index
        gaps = previous - start + 1 - len(self._pattern)
        return score - gaps - min(start, 8)

    def _address_score(self, text: str, indices: list[int] | None) -> int | None:
        """Completed components match exactly, and the last can be a prefix."""
        complete, tail = self._components[:-1], self._components[-1]
        best: tuple[int, int] | None = None
        for match in _ADDRESS.finditer(text):
            parts = _ADDRESS_SEPARATOR.split(match[0])
            if len(parts) <= len(complete) or tuple(parts[: len(complete)]) != complete:
                continue
            last = parts[len(complete)]
            if not last.startswith(tail):
                continue
            score = 40 + 8 * len(self._pattern) + (6 if last == tail else 0)
            score -= min(match.start(), 8)
            if best is None or score > best[0]:
                best = (score, match.start())
        if best is None:
            return None
        if indices is not None:
            offset = len(prepare(text[: best[1]]).compact)
            indices.extend(range(offset, offset + len(self._pattern)))
        return best[0]
