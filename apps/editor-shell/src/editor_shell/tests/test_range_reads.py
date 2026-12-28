from concurrent.futures import Future
from unittest.mock import Mock

import pytest

from editor_shell.app import ShellApp
from editor_shell.tests.demo import app as app
from editor_shell.tests.support import data_dir as data_dir
from editor_shell.views_ga.group_value import GroupValueReads


@pytest.mark.parametrize("temporary", [True, False])
def test_disconnect_stops_only_deliberately_closed_reads(
    app: ShellApp, monkeypatch: pytest.MonkeyPatch, temporary: bool
) -> None:
    service = app.connection_service
    send = Mock(return_value=None)
    monkeypatch.setattr(service, "send_group_value", send)
    assert service.can_reach_bus()
    app.group_reads.schedule(["1/1/1"])
    session = app._connection_session
    monkeypatch.setattr(session, "_operation_open", temporary)
    service.dispatch_disconnected()
    monkeypatch.setattr(session, "_operation_open", False)
    app.group_reads.pump()
    assert send.call_count == int(temporary)


@pytest.mark.parametrize("cancelled", [True, False])
def test_read_gap_starts_after_completion(cancelled: bool) -> None:
    now = 0.0
    future: Future[None] = Future()
    send = Mock(return_value=future)
    reads = GroupValueReads(lambda: True, send, clock=lambda: now)
    reads.schedule(["1/1/1", "1/1/2"])
    reads.pump()
    now = 5.0
    reads.pump()
    assert send.call_count == 1
    if cancelled:
        future.cancel()
    else:
        future.set_result(None)
    reads.pump()
    now += 0.09
    reads.pump()
    assert send.call_count == 1
    now += 0.02
    reads.pump()
    assert send.call_count == (1 if cancelled else 2)


@pytest.mark.parametrize("switch", [True, False])
def test_clear_cancels_even_the_last_read(
    app: ShellApp, monkeypatch: pytest.MonkeyPatch, switch: bool
) -> None:
    service = app.connection_service
    future: Future[None] = Future()
    monkeypatch.setattr(service, "send_group_value", Mock(return_value=future))
    cancel = Mock(wraps=service.cancel_operation)
    monkeypatch.setattr(service, "cancel_operation", cancel)
    app.group_reads.schedule(["1/1/1"])
    app.group_reads.pump()
    if switch:
        app.project_service.close()
        app.group_reads.pump()
    else:
        app.group_reads.clear()
    cancel.assert_called_once_with(future)
