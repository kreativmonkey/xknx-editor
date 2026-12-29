"""Only product metadata is needed to decorate a building tree."""

from dataclasses import replace

import pytest

from editor_concept.model import Model
from editor_concept.model.views import Views
from xknxeditor.catalog.core.products import ProductSummary


@pytest.mark.parametrize("rail", [True, False, None])
def test_tree_mounting(
    model: Model, monkeypatch: pytest.MonkeyPatch, rail: bool | None
) -> None:
    catalog = model.p.catalog
    product = catalog.get_products()[0]
    calls: list[str] = []

    def lookup(ref: str) -> ProductSummary | None:
        calls.append(ref)
        return replace(product, is_rail_mounted=rail) if rail is not None else None

    monkeypatch.setattr(catalog, "find_product", lookup)
    monkeypatch.setattr(catalog, "get_application", lambda *_: pytest.fail("loaded"))
    tree = Views(model.p, model.revision).building.tree
    assert [n["is_rail_mounted"] for n in tree["unplaced"]] == [rail, rail]
    assert len(calls) == 1
