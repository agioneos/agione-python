"""Async realtime voice client for AGI One Realtime.

The service speaks the OpenAI Realtime protocol (GA event names) over a
WebSocket. This client wraps that protocol with a small, typed API::

    import agione

    async with agione.connect(model="core", instructions="Be brief.") as rt:
        await rt.append_audio(pcm16_24k_mono)
        async for event in rt:
            if event.type == "response.output_audio.delta":
                play(event.audio)
            elif event.type == "response.done":
                break
"""

from __future__ import annotations

import asyncio
import base64
import inspect
import json
import logging
from dataclasses import dataclass, field
from typing import Any, AsyncIterator, Awaitable, Callable, Dict, Iterable, List, Mapping, Optional, Union

from ._config import (
    DEFAULT_VOICE,
    Model,
    build_session,
    check_session,
    realtime_url,
    resolve_api_key,
    resolve_model,
)
from ._version import __version__
from .errors import APIError, AuthenticationError, ConnectionClosed, RealtimeError

log = logging.getLogger("agione")

ToolHandler = Callable[..., Union[Any, Awaitable[Any]]]

#: Event types that carry audio in ``delta`` (base64 PCM16 24 kHz mono).
AUDIO_DELTA_EVENTS = frozenset({"response.output_audio.delta"})
#: Event types that carry text in ``delta``.
TEXT_DELTA_EVENTS = frozenset({"response.output_audio_transcript.delta", "response.output_text.delta"})


class RealtimeEvent(dict):
    """A server event: a plain ``dict`` with a few conveniences.

    ``event.type`` is the event type, ``event.audio`` the decoded PCM bytes of
    an audio delta (``b""`` otherwise) and ``event.text`` the text of a text
    delta, a finished transcript or a user transcription (``""`` otherwise).
    """

    @property
    def type(self) -> str:
        return str(self.get("type") or "")

    @property
    def audio(self) -> bytes:
        if self.type in AUDIO_DELTA_EVENTS and self.get("delta"):
            return base64.b64decode(self["delta"])
        return b""

    @property
    def text(self) -> str:
        if self.type in TEXT_DELTA_EVENTS:
            return str(self.get("delta") or "")
        for key in ("transcript", "text"):
            if isinstance(self.get(key), str):
                return self[key]
        return ""


@dataclass
class Tool:
    """A function the model may call, plus the Python handler that runs it.

    The handler receives the parsed arguments as keyword arguments and may be a
    plain or ``async`` function. Its return value is sent back as the tool
    output (``str`` as-is, anything else JSON-encoded)::

        weather = agione.Tool(
            name="get_weather",
            description="Current weather for a city.",
            parameters={"type": "object", "properties": {"city": {"type": "string"}},
                        "required": ["city"]},
            handler=lambda city: {"city": city, "temp_c": 21},
        )
    """

    name: str
    description: str = ""
    parameters: Dict[str, Any] = field(default_factory=lambda: {"type": "object", "properties": {}})
    handler: Optional[ToolHandler] = None

    def schema(self) -> dict:
        return {"type": "function", "name": self.name, "description": self.description,
                "parameters": self.parameters}


@dataclass
class ToolCall:
    """A function call requested by the model."""

    name: str
    call_id: str
    arguments: Dict[str, Any]
    raw_arguments: str = ""


def connect(
    *,
    api_key: Optional[str] = None,
    model: "str | Model | None" = None,
    instructions: Optional[str] = None,
    voice: Optional[str] = DEFAULT_VOICE,
    language: Optional[str] = None,
    tools: Optional[Iterable[Union[Tool, Mapping[str, Any]]]] = None,
    tool_handlers: Optional[Mapping[str, ToolHandler]] = None,
    on_tool_call: Optional[Callable[[ToolCall], Union[Any, Awaitable[Any]]]] = None,
    turn_detection: Any = ...,
    output_modalities: Optional[List[str]] = None,
    session: Optional[Mapping[str, Any]] = None,
    safety_identifier: Optional[str] = None,
    base_url: Optional[str] = None,
    open_timeout: float = 15.0,
) -> "RealtimeConnection":
    """Open a realtime session and apply the session settings.

    Can be awaited or used as ``async with``. Waits for ``session.created``,
    sends ``session.update`` with the given settings and waits for
    ``session.updated``, so the returned connection is ready for audio.

    Args:
        api_key: API key (``sk-agione-...``) or a client secret (``ek_...``).
            Defaults to ``AGIONE_API_KEY``.
        model: ``"pro"`` (default), ``"core"``, ``"go"``, a :class:`Model` or a model name.
        instructions: System instructions for the assistant.
        voice: Voice name. Defaults to ``"mei"``; pass ``None`` for the server default.
        language: ISO-639-1 code (``"zh"``, ``"en"``...) to lock speech recognition.
        tools: :class:`Tool` objects or raw function-tool dicts.
        tool_handlers: ``{name: handler}`` for raw tool dicts.
        on_tool_call: Fallback called with a :class:`ToolCall` for tools without
            a handler. If no handler matches, the call is left to you (listen
            for ``response.done`` and call :meth:`RealtimeConnection.send_tool_output`).
        turn_detection: ``None`` to turn server turn detection off; a dict to
            configure it; omitted keeps the server default.
        output_modalities: ``["audio"]`` (default) or ``["text"]``.
        session: A raw ``session`` dict merged over the settings above.
        safety_identifier: Stable anonymous id of your end user.
        base_url: Override the API base URL.
        open_timeout: Seconds to wait for the connection and session setup.
    """
    return RealtimeConnection(
        api_key=api_key, model=model, instructions=instructions, voice=voice, language=language,
        tools=tools, tool_handlers=tool_handlers, on_tool_call=on_tool_call, turn_detection=turn_detection,
        output_modalities=output_modalities, session=session, safety_identifier=safety_identifier,
        base_url=base_url, open_timeout=open_timeout,
    )


class RealtimeConnection:
    """An open realtime session. Create it with :func:`agione.connect`."""

    def __init__(self, *, api_key, model, instructions, voice, language, tools, tool_handlers, on_tool_call,
                 turn_detection, output_modalities, session, safety_identifier, base_url, open_timeout):
        self.model = resolve_model(model)
        self._api_key = resolve_api_key(api_key)
        self._url = realtime_url(self.model, base_url)
        self._safety_identifier = safety_identifier
        self._open_timeout = open_timeout

        tools = list(tools or [])
        self._handlers: Dict[str, ToolHandler] = dict(tool_handlers or {})
        for t in tools:
            if isinstance(t, Tool) and t.handler is not None:
                self._handlers.setdefault(t.name, t.handler)
        self._on_tool_call = on_tool_call
        self._session_patch = build_session(
            instructions=instructions, voice=voice, language=language, tools=tools or None,
            turn_detection=turn_detection, output_modalities=output_modalities, extra=session,
        )

        self._ws: Any = None
        self._opened = False
        self.session: dict = {}
        self._pending: List[RealtimeEvent] = []
        self._tool_tasks: set = set()
        self.response_id: Optional[str] = None
        self._audio_item_id: Optional[str] = None
        self._closed = False

    # ── lifecycle ──────────────────────────────────────────────────────────
    def __await__(self):
        return self._open().__await__()

    async def __aenter__(self) -> "RealtimeConnection":
        return await self._open()

    async def __aexit__(self, *exc) -> None:
        await self.close()

    async def _open(self) -> "RealtimeConnection":
        if self._opened:
            return self
        self._opened = True
        try:
            await asyncio.wait_for(self._handshake(), self._open_timeout)
        except BaseException:
            await self.close()
            raise
        return self

    async def _handshake(self) -> None:
        self._ws = await _open_websocket(self._url, self._headers())
        created = await self._recv_raw()
        if created.type == "error":
            raise _error_from_event(created)
        if created.type != "session.created":
            raise RealtimeError(f"expected session.created, got {created.type!r}")
        self.session = dict(created.get("session") or {})
        if len(self._session_patch) > 1:  # more than {"type": "realtime"}
            await self.update_session(self._session_patch, wait=True)

    def _headers(self) -> Dict[str, str]:
        headers = {"Authorization": f"Bearer {self._api_key}", "User-Agent": f"agione-python/{__version__}"}
        if self._safety_identifier:
            headers["OpenAI-Safety-Identifier"] = self._safety_identifier
        return headers

    async def close(self) -> None:
        """Close the connection and cancel running tool handlers."""
        self._closed = True
        for task in list(self._tool_tasks):
            task.cancel()
        if self._ws is not None:
            try:
                await self._ws.close()
            except Exception:  # noqa: BLE001
                pass

    @property
    def closed(self) -> bool:
        return self._closed

    # ── sending ────────────────────────────────────────────────────────────
    async def send(self, event: Mapping[str, Any]) -> None:
        """Send a raw client event (any OpenAI Realtime client event)."""
        if self._ws is None or self._closed:
            raise ConnectionClosed("connection is not open")
        await self._ws.send(json.dumps(event, ensure_ascii=False))

    async def update_session(self, session: Optional[Mapping[str, Any]] = None, *, wait: bool = False,
                             **fields: Any) -> None:
        """Send ``session.update``. Pass a raw ``session`` dict or :func:`build_session` keywords.

        With ``wait=True`` it returns after ``session.updated`` (other events
        arriving meanwhile are kept for :meth:`recv`) and raises
        :class:`RealtimeError` if the server rejects the update.
        """
        if session is None:
            session = build_session(**fields)
        else:
            session = dict(session)
            check_session(session)
        await self.send({"type": "session.update", "session": session})
        if not wait:
            return
        while True:
            event = await self._recv_raw()
            if event.type == "session.updated":
                self.session = dict(event.get("session") or {})
                return
            if event.type == "error":
                raise _error_from_event(event)
            self._pending.append(event)

    async def append_audio(self, pcm: bytes) -> None:
        """Send microphone audio: raw PCM16, mono, 24 kHz. Any chunk size; 20-100 ms is typical."""
        if pcm:
            await self.send({"type": "input_audio_buffer.append", "audio": base64.b64encode(pcm).decode("ascii")})

    async def commit_audio(self) -> None:
        """Mark the end of the user's turn (only needed when turn detection is off)."""
        await self.send({"type": "input_audio_buffer.commit"})

    async def clear_audio(self) -> None:
        """Drop audio sent since the last commit."""
        await self.send({"type": "input_audio_buffer.clear"})

    async def send_text(self, text: str, *, respond: bool = True, role: str = "user") -> None:
        """Add a text message to the conversation and (by default) ask for a reply."""
        part = "input_text" if role in ("user", "system") else "output_text"
        await self.send({"type": "conversation.item.create",
                         "item": {"type": "message", "role": role, "content": [{"type": part, "text": text}]}})
        if respond:
            await self.create_response()

    async def create_response(self, **response: Any) -> None:
        """Ask the model to respond now (``response.create``). Keyword arguments go into ``response``."""
        event: dict = {"type": "response.create"}
        if response:
            event["response"] = response
        await self.send(event)

    async def cancel_response(self) -> None:
        """Cancel the response in progress (``response.cancel``). Safe to call when none is running."""
        if self.response_id is not None:
            await self.send({"type": "response.cancel", "response_id": self.response_id})

    async def interrupt(self, played_ms: Optional[int] = None) -> None:
        """Stop the assistant: cancel the response and, if you know how much
        audio the listener actually heard, truncate the reply to that point so
        the model's memory matches what was played.

        You rarely need this: with server turn detection the service already
        stops talking when the user starts speaking.
        """
        item_id = self._audio_item_id
        await self.cancel_response()
        if played_ms is not None and item_id:
            await self.send({"type": "conversation.item.truncate", "item_id": item_id,
                             "content_index": 0, "audio_end_ms": max(0, int(played_ms))})

    async def send_tool_output(self, call_id: str, output: Any, *, respond: bool = True) -> None:
        """Send a tool result back (``function_call_output``) and by default ask for the follow-up answer."""
        text = output if isinstance(output, str) else json.dumps(output, ensure_ascii=False, default=str)
        await self.send({"type": "conversation.item.create",
                         "item": {"type": "function_call_output", "call_id": call_id, "output": text}})
        if respond:
            await self.create_response()

    # ── receiving ──────────────────────────────────────────────────────────
    async def recv(self) -> RealtimeEvent:
        """Return the next server event. Raises :class:`ConnectionClosed` at the end."""
        event = self._pending.pop(0) if self._pending else await self._recv_raw()
        self._track(event)
        return event

    def __aiter__(self) -> AsyncIterator[RealtimeEvent]:
        return self._iterate()

    async def _iterate(self) -> AsyncIterator[RealtimeEvent]:
        while True:
            try:
                event = await self.recv()
            except ConnectionClosed:
                return
            yield event

    async def _recv_raw(self) -> RealtimeEvent:
        if self._ws is None:
            raise ConnectionClosed("connection is not open")
        try:
            message = await self._ws.recv()
        except Exception as err:  # websockets.ConnectionClosed and friends
            self._closed = True
            code = getattr(getattr(err, "rcvd", None), "code", None)
            reason = getattr(getattr(err, "rcvd", None), "reason", None)
            raise ConnectionClosed(f"connection closed ({reason or code or type(err).__name__})",
                                   code=code, reason=reason) from None
        if isinstance(message, bytes):
            message = message.decode("utf-8")
        return RealtimeEvent(json.loads(message))

    def _track(self, event: RealtimeEvent) -> None:
        kind = event.type
        if kind == "response.created":
            self.response_id = (event.get("response") or {}).get("id")
        elif kind == "response.output_item.added":
            item = event.get("item") or {}
            if item.get("type") == "message":
                self._audio_item_id = item.get("id")
        elif kind == "response.done":
            response = event.get("response") or {}
            if response.get("id") in (None, self.response_id):
                self.response_id = None
            calls = [i for i in response.get("output") or [] if i.get("type") == "function_call"]
            if calls and response.get("status") == "completed":
                self._dispatch_tools(calls)
        elif kind == "session.updated":
            self.session = dict(event.get("session") or {})

    # ── tools ──────────────────────────────────────────────────────────────
    def _dispatch_tools(self, items: List[Mapping[str, Any]]) -> None:
        calls = [_parse_call(item) for item in items]
        runnable = [c for c in calls if c.name in self._handlers or self._on_tool_call is not None]
        if not runnable or len(runnable) != len(calls):
            return  # left to the caller: at least one call has no handler
        task = asyncio.ensure_future(self._run_tools(runnable))
        self._tool_tasks.add(task)
        task.add_done_callback(self._tool_tasks.discard)

    async def _run_tools(self, calls: List[ToolCall]) -> None:
        results = await asyncio.gather(*(self._run_tool(c) for c in calls))
        try:
            for call, output in zip(calls, results):
                await self.send_tool_output(call.call_id, output, respond=False)
            await self.create_response()
        except ConnectionClosed:
            pass

    async def _run_tool(self, call: ToolCall) -> Any:
        handler = self._handlers.get(call.name)
        try:
            if handler is not None:
                result = handler(**call.arguments)
            else:
                result = self._on_tool_call(call)  # type: ignore[misc]
            if inspect.isawaitable(result):
                result = await result
            return "" if result is None else result
        except asyncio.CancelledError:
            raise
        except Exception as err:  # noqa: BLE001 - report the failure to the model instead of crashing
            log.warning("tool %s failed: %s", call.name, err)
            return {"error": f"{type(err).__name__}: {err}"}


def _parse_call(item: Mapping[str, Any]) -> ToolCall:
    raw = item.get("arguments") or ""
    try:
        args = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        args = {}
    if not isinstance(args, dict):
        args = {"value": args}
    return ToolCall(name=str(item.get("name") or ""), call_id=str(item.get("call_id") or ""),
                    arguments=args, raw_arguments=raw)


def _error_from_event(event: Mapping[str, Any]) -> APIError:
    err = event.get("error") or {}
    code = err.get("code") or err.get("type")
    message = err.get("message") or code or "realtime error"
    if code in ("invalid_api_key", "authentication_error"):
        return AuthenticationError(message)
    return RealtimeError(message, code=code, body=dict(event))


async def _open_websocket(url: str, headers: Mapping[str, str]):
    """Open the WebSocket (separate function so tests can replace it)."""
    from websockets.asyncio.client import connect as ws_connect
    from websockets.exceptions import InvalidStatus

    try:
        return await ws_connect(url, additional_headers=dict(headers), max_size=None,
                                ping_interval=20, ping_timeout=20)
    except InvalidStatus as err:
        status = getattr(err.response, "status_code", None)
        if status in (401, 403):
            raise AuthenticationError(f"handshake refused with HTTP {status}: check your API key") from None
        raise APIError(f"handshake refused with HTTP {status}", status=status) from None
