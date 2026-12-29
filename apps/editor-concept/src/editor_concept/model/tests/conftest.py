"""A project with two push-button interfaces, its products read."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from editor_concept.model import Model
from editor_concept.model.tests.model_support import APP, PRODUCT, loaded
from xknxeditor.app.runtime import RuntimeHooks, build_runtime
from xknxeditor.prod import MasterData


@pytest.fixture
def model(tmp_path: Path) -> Iterator[Model]:
    runtime = build_runtime(
        tmp_path / "c.xknxcatalog", RuntimeHooks(), master=MasterData(None)
    )
    try:
        catalog = runtime.api.catalog
        catalog.import_knxprod(PRODUCT)
        product = next(p for p in catalog.get_products() if p.application_id == APP)
        app = catalog.get_application(APP)
        assert app is not None
        p = runtime.project
        p.new(tmp_path / "house.xknx", building_name="House")
        for name in ("Kitchen switch", "Bedroom switch"):
            assert p.add_device(
                product.product_ref_id, product.hardware2program_ref_id, name, app
            )
        m = Model(runtime)
        loaded(m)
        yield m
    finally:
        runtime.close()
