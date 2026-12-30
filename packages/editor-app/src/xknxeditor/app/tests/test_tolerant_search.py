import pytest

from xknxeditor.app.tolerant_search import TolerantWords


@pytest.mark.parametrize(
    ("query", "text", "matches"),
    [
        ("tastr e05 tur", "Taster E05 Tür", True),
        ("e05 tuer taster", "Taster E05 Tür", True),
        ("Tür", "Tuer", True),
        ("tuer", "Tu\u0308r", True),
        ("tasetr", "Taster", True),
        ("schaltatr", "Schaltaktor", True),
        ("tastr e05 tur", "Taster E06 Tür", False),
        ("tor", "Tür", False),
        ("tastr", "Tas\nter", False),
        ("tabl", "table", True),
        ("tastet", "Taster", True),
        ("basher", "Taster", False),
    ],
)
def test_tolerant_word_match(query: str, text: str, matches: bool) -> None:
    assert TolerantWords(query).matches(text) is matches
