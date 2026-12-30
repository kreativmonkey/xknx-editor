from pathlib import Path

from editor_gui.classic import KnxGuiApp

from editor_shell.app import ShellApp
from editor_shell.tests.demo import app as app


def test_device_title_follows_the_configured_order(app: ShellApp) -> None:
    device = app.project_service.devices[0]
    app.project_service.set_device_text(
        device.node_id, name="Switch actuator", description="Ground floor lighting"
    )
    ref = str(device.node_id)
    title = app.selection_title("device", ref)
    assert title is not None
    assert "Ground floor lighting" in title
    assert title.index("Ground floor lighting") < title.index("Switch actuator")

    preference = app._settings_pages()[0].settings  # pyright: ignore[reportPrivateUsage]
    order = next(
        setting for setting in preference if setting.key == "device_label_order"
    )
    order.set("name_first")
    title = app.selection_title("device", ref)
    assert title is not None
    assert title.index("Switch actuator") < title.index("Ground floor lighting")


def test_classic_defaults_to_name_first(app: ShellApp, tmp_path: Path) -> None:
    classic = KnxGuiApp(tmp_path / "catalog.xknxcatalog")
    try:
        preference = classic._settings_pages()[0].settings  # pyright: ignore[reportPrivateUsage]
        order = next(
            setting for setting in preference if setting.key == "device_label_order"
        )
        assert order.get() == "name_first"
    finally:
        classic.shutdown()


def test_labels_use_the_catalog_product_and_omit_empty_or_duplicate_text() -> None:
    from editor_gui.widgets.device_rows import device_label_parts

    assert device_label_parts(
        "1.1.1", "Switch", "Hall \n lights", "Switch actuator"
    ).title == ("1.1.1  Hall lights  ·  Switch actuator")
    assert (
        device_label_parts("1.1.1", "Switch", "", "Switch actuator").title
        == "1.1.1  Switch"
    )
    for first in (True, False):
        assert (
            device_label_parts(
                "", "Switch", "Switch", "Switch", description_first=first
            ).title
            == "Switch"
        )
