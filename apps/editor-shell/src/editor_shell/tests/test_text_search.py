from __future__ import annotations

import pytest

from editor_shell.text_search import Query


@pytest.mark.parametrize("text", ["kitchen-light", "kitchenlight", "ktchn lght"])
def test_new_search_matches_separator_and_omitted_character_variants(text: str) -> None:
    query = Query(text)
    assert query.match("Kitchen_Light")
    assert not query.match("Kitchen Fan")
    assert query.spans("Kitchen_Light")


def test_fuzzy_score_prefers_a_word_start_consecutive_hits_and_address_prefix() -> None:
    query = Query("kuc")
    at_word = query.score("Licht Küche")
    at_start = query.score("Küche")
    in_word = query.score("Akuchen")
    scattered = query.score("Klu c")
    prefix = Query("1/2").score("1/2/3")
    elsewhere = Query("1/2").score("11/3/2")
    assert at_word is not None and at_start is not None
    assert in_word is not None and scattered is not None
    assert at_word > scattered
    assert at_start > in_word
    assert prefix is not None and elsewhere is None
    assert Query("strasse").spans("Straße") == [(0, 6)]
    assert not Query("  ").match("Küche")


def test_spans_preserve_decomposed_accents_and_skip_separators() -> None:
    assert Query("kuc-he").spans("Ku\N{COMBINING DIAERESIS}c/he") == [
        (0, 4),
        (5, 7),
    ]


def test_fuzzy_rejects_distant_subsequences() -> None:
    assert not Query("abc").match("a" + "x" * 50 + "b" + "y" * 50 + "c")


@pytest.mark.parametrize("query", ["1/2", "1.2", "1-2"])
def test_numeric_queries_match_addresses_by_component(query: str) -> None:
    search = Query(query)
    assert search.score("1/2/3") == search.score("1.2.3") == search.score("1-2-3")
    assert search.match("1/25/3")
    assert search.spans("1.2.3") == [(0, 1), (2, 3)]
    assert not search.match("12 HVAC")
    assert not search.match("12/7/254")
    assert not search.match("11/2/3")
    assert Query("12").match("1/2/3")
    assert Query("1/2/3").score("1.2.3") == Query("1.2.3").score("1.2.3")


def test_later_word_starts_can_win_and_supply_the_highlight() -> None:
    query = Query("ktchn lght")
    lead = "Kitchen scene override with status feedback for automated shutters and occupancy \N{EN DASH} "
    name = "Kitchen_Light"
    assert query.match(lead + name)
    assert query.spans(lead + name) == [
        (start + len(lead), stop + len(lead)) for start, stop in query.spans(name)
    ]
