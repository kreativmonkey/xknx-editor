"""Which local product an online one is, when several share its hardware program."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from xknxeditor.app.plugins.catalog.online_catalog import OnlineCatalogItem
from xknxeditor.app.plugins.catalog.service import CatalogService
from xknxeditor.catalog import ProductSummary

_PROGRAM = "M-1_H-1_HP-0001-10-AAAA"


def _product(own: str, order: str, program: str = _PROGRAM) -> ProductSummary:
    return ProductSummary(f"M-1_H-1_P-{own}", program, own, order, None, "M-1", None)


def _find(item: str, orders: dict[str, str], *products: ProductSummary) -> str | None:
    catalog: Any = SimpleNamespace(
        get_products=lambda: list(products),
        online_order_number=lambda item_id: orders.get(item_id, ""),
    )
    found = CatalogService.local_product_of(catalog, item)
    return None if found is None else found.name


WHITE, BLACK = _product("10.20W", "10 W"), _product("10.20B", "10 B")


def test_the_catalog_item_names_the_product() -> None:
    assert _find(f"{_PROGRAM}_CI-10.20B-1", {}, WHITE, BLACK) == "10.20B"
    # A number that only starts the same is another product.
    assert _find(f"{_PROGRAM}_CI-10.20-1", {}, WHITE, BLACK) is None


@pytest.mark.parametrize("order", ["10 B", "10b"])
def test_the_order_number_tells_the_product(order: str) -> None:
    item = f"{_PROGRAM}_CI-7-1"
    assert _find(item, {item: order}, WHITE, BLACK) == "10.20B"
    # Only the other colour is local: this one is downloaded first.
    assert _find(item, {item: order}, WHITE) is None


def test_the_only_product_of_the_program_is_taken_when_nothing_tells() -> None:
    assert _find(f"{_PROGRAM}_CI-7-1", {}, WHITE) == "10.20W"
    assert _find(f"{_PROGRAM}_CI-7-1", {}, WHITE, BLACK) is None


def test_a_longer_program_id_is_another_program() -> None:
    item = f"{_PROGRAM}-O00A_CI-10.20W-1"
    assert _find(item, {}, WHITE) is None
    other = _product("10.20W", "10 W", f"{_PROGRAM}-O00A")
    assert _find(item, {}, WHITE, other) == "10.20W"


def test_the_order_number_comes_from_the_index_or_the_products_browsed(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    catalog = CatalogService(tmp_path / "c.xknxcatalog")
    client = catalog._online_client  # pyright: ignore[reportPrivateUsage]
    items = {n: OnlineCatalogItem(n, n, f"order {n}", True) for n in ("a", "b")}
    monkeypatch.setattr(client, "catalog_items", lambda _mid: [items["a"]])
    assert catalog.online_order_number("a") == ""
    catalog.online_catalog_items(1)
    assert catalog.online_order_number("a") == "order a"
    monkeypatch.setattr(client, "cached_index", lambda: {2: [items["b"]]})
    assert catalog.online_order_number("b") == "order b"


def test_the_online_item_becomes_the_local_product_it_was_imported_as() -> None:
    products = [
        ProductSummary("P1", "M-1_H-1", "Short", None, None, "M-1", None),
        ProductSummary("P2", "M-1_H-1-2", "Long", None, None, "M-1", None),
    ]
    assert _find("M-1_H-1-2_HP-9", {}, *products) == "Long"
    assert _find("M-2_H-1", {}, *products) is None


def test_known_order_skips_the_index() -> None:
    catalog: Any = SimpleNamespace(get_products=lambda: [WHITE, BLACK])
    assert CatalogService.local_product_of(catalog, _PROGRAM, "10 b") == BLACK
    assert CatalogService.local_product_of(catalog, _PROGRAM, "") is None
