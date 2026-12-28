"""Publish revisions observed on the services thread, including edits made via MCP."""

import asyncio
from collections.abc import Callable
from contextlib import suppress

from starlette.websockets import WebSocket, WebSocketDisconnect

from editor_concept.contract import Event


async def serve(socket: WebSocket, current: Callable[[], Event]) -> None:
    last = current()
    await socket.accept()
    # Receive too, so a quiet project never leaves a disconnected browser behind.
    incoming = asyncio.create_task(socket.receive())
    try:
        if last["kind"] == "busy":
            await socket.send_json(last)
        while True:
            done, _ = await asyncio.wait([incoming], timeout=0.1)
            if done:
                if incoming.result()["type"] == "websocket.disconnect":
                    return
                incoming = asyncio.create_task(socket.receive())
            event = current()
            if event is not last:
                await socket.send_json(event)
                last = event
    except WebSocketDisconnect:
        pass
    finally:
        incoming.cancel()
        with suppress(asyncio.CancelledError):
            await incoming
