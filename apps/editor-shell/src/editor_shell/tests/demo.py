from collections.abc import Iterator
from pathlib import Path

import pytest
from editor_gui.scripts.generate_catalog import generate_catalog
from editor_gui.scripts.generate_demo import generate_demo
from editor_gui.widgets import icons

from editor_shell.app import ShellApp
from editor_shell.tests.support import context as context
from editor_shell.tests.support import data_dir as data_dir
from xknxeditor.app import cache, master_data, settings
from xknxeditor.app.plugins.catalog.service import CatalogService


@pytest.fixture
def app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[ShellApp]:
    monkeypatch.setattr(settings, "config_dir", lambda: tmp_path)
    monkeypatch.setattr(cache, "cache_dir", lambda: tmp_path / "cache")

    def offline() -> tuple[bytes, str]:
        raise OSError("No master data in the test catalog")

    monkeypatch.setattr(master_data, "_load_bytes", offline)
    # Keep product rendering active, but skip the GPU upload in headless ImGui.
    monkeypatch.setattr(icons, "_texture", lambda *_args: None)
    monkeypatch.setattr(icons, "_cache", {})
    monkeypatch.setattr(icons, "_pictures", {})
    fixture = (
        Path(__file__).resolve().parents[5]
        / "packages/prod/tests/fixtures/gira_2gang_button_interface.knxprod"
    )
    catalog = tmp_path / "catalog.xknxcatalog"
    demo = tmp_path / "demo.xknx"
    generate_catalog(catalog, [fixture])
    generate_demo(demo, catalog)
    app = ShellApp(catalog)
    app.project_service.open(demo)
    assert app.project_service.devices
    app.project_service.selected_device = app.project_service.devices[0]
    try:
        yield app
    finally:
        app.shutdown()


@pytest.fixture
def linked_demo(app: ShellApp, tmp_path: Path) -> tuple[list[int], int]:
    """Equip two demo devices with persisted group objects and a common address."""
    project = app.project_service
    source = project.devices[0]
    catalog = CatalogService(tmp_path / "catalog.xknxcatalog")
    product = catalog.get_products()[0]
    ga = project.create_group_address("1/0/1", "Demo switch")
    assert ga is not None
    nodes: list[int] = []
    for name in ("Kitchen switch", "Hall switch"):
        node = project.add_device(
            product.product_ref_id, product.hardware2program_ref_id, name, source.app
        )
        assert node is not None
        device = project.find_device_by_node_id(node)
        assert device is not None
        co = next(co for co in device.get_visible_com_objects() if co.db_id is not None)
        assert co.db_id is not None
        assert project.link_com_object_to_ga(co.db_id, ga) is not None
        nodes.append(node)
    return nodes, ga
