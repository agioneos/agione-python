"""Shared test helpers. Nothing here touches the internet: the fake server runs on 127.0.0.1."""

from __future__ import annotations

import asyncio
import json
from typing import Any, Awaitable, Callable, Dict, List, Optional

import pytest

Script = Callable[["FakeSession"], Awaitable[None]]


class FakeSession:
    """One accepted connection on the fake realtime server."""

    def __init__(self, ws):
        self.ws = ws
        self.received: List[Dict[str, Any]] = []
        self.headers = ws.request.headers
        self.path = ws.request.path

    async def send(self, type_: str, **fields: Any) -> None:
        await self.ws.send(json.dumps({"event_id": f"event_{len(self.received)}", "type": type_, **fields}))

    async def expect(self, type_: str, timeout: float = 3.0) -> Dict[str, Any]:
        while True:
            raw = await asyncio.wait_for(self.ws.recv(), timeout)
            event = json.loads(raw)
            self.received.append(event)
            if event["type"] == type_:
                return event

    async def standard_open(self, *, reject_update: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        await self.send("session.created", session={"id": "sess_1", "model": "agione-realtime-1-pro"})
        update = await self.expect("session.update")
        if reject_update:
            await self.send("error", error=reject_update)
        else:
            await self.send("session.updated", session={"id": "sess_1", **update["session"]})
        return update


class FakeServer:
    def __init__(self):
        self.sessions: List[FakeSession] = []
        self.script: Optional[Script] = None
        self.reject_status: Optional[int] = None
        self.url = ""
        self._server = None

    async def start(self) -> None:
        from websockets.asyncio.server import serve
        from websockets.http11 import Response
        from websockets.datastructures import Headers

        def process_request(connection, request):
            if self.reject_status:
                return Response(self.reject_status, "Forbidden", Headers(), b"")
            return None

        async def handler(ws):
            session = FakeSession(ws)
            self.sessions.append(session)
            if self.script is not None:
                try:
                    await self.script(session)
                except Exception:  # noqa: BLE001 - client may close first
                    pass
            await ws.wait_closed()

        self._server = await serve(handler, "127.0.0.1", 0, process_request=process_request)
        port = self._server.sockets[0].getsockname()[1]
        self.url = f"http://127.0.0.1:{port}/v1"

    async def stop(self) -> None:
        self._server.close()
        await self._server.wait_closed()


@pytest.fixture
def run():
    """Run a coroutine to completion (keeps tests free of async plugins)."""
    def _run(coro):
        return asyncio.run(asyncio.wait_for(coro, 10))
    return _run


@pytest.fixture
def fake_server_factory():
    async def make(script: Optional[Script] = None, reject_status: Optional[int] = None) -> FakeServer:
        server = FakeServer()
        server.script = script
        server.reject_status = reject_status
        await server.start()
        return server
    return make


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv("AGIONE_API_KEY", raising=False)
    monkeypatch.delenv("AGIONE_BASE_URL", raising=False)
