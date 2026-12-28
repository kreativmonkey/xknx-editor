"""Offline runtimes must refuse before discovery, transport, or a worker can start."""

from pathlib import Path

import pytest

from xknxeditor.app.plugins.connection.ip_server import IpServerSettings
from xknxeditor.app.runtime import RuntimeHooks, RuntimeOptions, build_runtime
from xknxeditor.prod import MasterData


async def test_offline(tmp_path: Path) -> None:
    rt = build_runtime(
        tmp_path / "catalog.xknxcatalog",
        RuntimeHooks(),
        options=RuntimeOptions(offline=True),
        master=MasterData(None),
    )
    try:
        session = rt.connection_session
        controller = session.controller
        for action in (
            controller.connect,
            controller.scan,
            session.retry,
            session.start_busmonitor,
            rt.connection.start_busmonitor,
            session.open_for_operation,
            lambda: rt.connection.find_device_ip(bytes(6)),
            lambda: rt.connection.connect_for_operation("test", lambda: None),
            lambda: controller.configure_ip_server(IpServerSettings(enabled=True)),
        ):
            with pytest.raises(ConnectionError, match="offline"):
                action()
        with pytest.raises(ConnectionError, match="offline"):
            await controller.scan_async()
        assert not controller.scanning
        assert not controller.connected
        assert not controller.ip_server_running
        assert not rt.connection.busmonitor_active
        assert session._async_thread is None
        rt.tick()
    finally:
        rt.close()
