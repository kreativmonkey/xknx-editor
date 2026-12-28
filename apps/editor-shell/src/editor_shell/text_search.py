"""Text matching and ranking shared by the editor's search fields."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import Literal
from unicodedata import combining, normalize

type SearchMode = Literal["fuzzy", "substring"]
type LegacyMatch = Callable[[str, Sequence[str]], bool]

_SEPARATORS = "_- ./:"
_ADDRESS_SEPARATOR = re.compile(r"[./:_-]")
_ADDRESS = re.compile(r"\d+\.\*|\d+(?:[./:_-]\d+)*")
_ADDRESS_QUERY = re.compile(r"\d+(?:[./:_-]\d+)*[./:_-]?")
_LATER_STARTS = 8


def search_mode() -> SearchMode:
    """The default search mode for the running interface."""
    return "fuzzy"


def lower_substring(query: str, texts: Sequence[str]) -> bool:
    """Classic filter: the entire query is a lowercase substring of one field."""
    needle = query.lower()
    return any(needle in text.lower() for text in texts)


def word_substrings(query: str, texts: Sequence[str]) -> bool:
    """Classic palette and Settings search: each casefolded word can hit any field."""
    words = query.casefold().split()
    fields = [" ".join(text.casefold().split()) for text in texts]
    return all(any(word in field for field in fields) for word in words)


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

    def __init__(
        self,
        text: str,
        *,
        legacy: LegacyMatch = lower_substring,
        mode: SearchMode | None = None,
    ) -> None:
        self.mode: SearchMode = search_mode() if mode is None else mode
        self.text = text
        self._legacy = legacy
        self._pattern = prepare(text).compact if self.mode == "fuzzy" else ""
        raw = "".join(fold(text).split()) if self._pattern else ""
        address: list[str] = (
            _ADDRESS_SEPARATOR.split(raw) if _ADDRESS_QUERY.fullmatch(raw) else []
        )
        self._components: tuple[str, ...] = tuple(address) if len(address) > 1 else ()
        self._number = address[0] if len(address) == 1 else ""
        self._matches: dict[str, bool] = {}
        self._spans: dict[str, tuple[tuple[int, int], ...]] = {}
        words = text.split()
        self._words = (
            tuple(
                Query(word, mode=self.mode) for word in words if prepare(word).compact
            )
            if self.mode == "fuzzy" and legacy is word_substrings and len(words) > 1
            else ()
        )

    def __bool__(self) -> bool:
        if self.mode == "fuzzy":
            return bool(self._pattern)
        return bool(self.text.split() if self._legacy is word_substrings else self.text)

    def match(self, text: str) -> bool:
        """Whether the text matches."""
        if text not in self._matches:
            self._matches[text] = self.score(text) is not None
        return self._matches[text]

    def score(self, text: str | SearchText) -> float | None:
        """Match quality, with higher scores first and None for a miss."""
        if self.mode == "fuzzy" and not self._words:
            return self._fuzzy_score(text)
        return self.score_fields(text.source if isinstance(text, SearchText) else text)

    def score_fields(self, *texts: str) -> float | None:
        """Best matching field, with a word-by-word fallback for word-based searches."""
        if self.mode == "substring":
            return 0.0 if self._legacy(self.text, texts) else None
        score = max(
            (score for text in texts if (score := self._fuzzy_score(text)) is not None),
            default=None,
        )
        if score is not None or not self._words or self._components:
            return score
        scores = [word.score_fields(*texts) for word in self._words]
        if any(score is None for score in scores):
            return None
        # A continuous match wins over words in separate fields.
        return -1.0 / (1.0 + sum(score for score in scores if score is not None))

    def ranked[T](
        self, items: Iterable[T], fields: Callable[[T], tuple[str, ...]]
    ) -> list[T]:
        """Filter a list, preserving its original order for equal scores or no query."""
        if not self:
            return list(items)
        hits = [
            (score, item)
            for item in items
            if (score := self.score_fields(*fields(item))) is not None
        ]
        if self.mode == "fuzzy":
            hits.sort(key=lambda hit: hit[0], reverse=True)
        return [item for _, item in hits]

    def spans(self, text: str) -> list[tuple[int, int]]:
        """Matched character ranges in the source text, for fuzzy highlighting."""
        if self.mode != "fuzzy" or not self._pattern:
            return []
        if text not in self._spans:
            self._spans[text] = tuple(self._find_spans(text))
        return list(self._spans[text])

    def _find_spans(self, text: str) -> list[tuple[int, int]]:
        indices: list[int] = []
        if self._fuzzy_score(text, indices) is None:
            if self._components:
                return []
            return sorted({span for word in self._words for span in word.spans(text)})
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


class SearchCache[T]:
    """Keep the latest result for one field and its source snapshot."""

    def __init__(self) -> None:
        self._entry: tuple[tuple[SearchMode, str, object], T] | None = None

    def get(self, query: Query, source: object, build: Callable[[], T]) -> T:
        key: tuple[SearchMode, str, object] = (query.mode, query.text, source)
        if self._entry is not None and self._entry[0] == key:
            return self._entry[1]
        result = build()
        self._entry = (key, result)
        return result
