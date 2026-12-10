"""Pipecat integration (``pip install "agione[pipecat]"``).

:class:`AGIOneRealtimeLLMService` is Pipecat's OpenAI Realtime service with
AGI One defaults (endpoint, model presets, API key from ``AGIONE_API_KEY``,
the ``mei`` voice) and one behavioral fix: it never answers the user's first
spoken sentence twice::

    from agione.pipecat import AGIOneRealtimeLLMService

    speech = AGIOneRealtimeLLMService(model="core")

Why the fix is needed: with server-side turn detection the service answers
the user's first turn on its own. When a pipeline starts without a kickoff
``LLMRunFrame``, Pipecat delivers its first context only after that turn and
treats it as "set up the conversation", re-sending the transcript and asking
for another response. Here that first context is adopted without re-sending
what the server already has and without a second ``response.create``.
"""

from __future__ import annotations

import re
from typing import Any, Optional

from ._config import DEFAULT_VOICE, Model, resolve_api_key, resolve_model, websocket_base_url

try:
    from pipecat.processors.aggregators.llm_context import LLMContext, standard_message_text
    from pipecat.processors.frame_processor import FrameDirection
    from pipecat.services.openai.realtime import events
    from pipecat.services.openai.realtime.llm import OpenAIRealtimeLLMService
    from pipecat.services.settings import is_given
except ImportError as err:  # pragma: no cover - exercised only without the extra
    raise ImportError('agione.pipecat needs Pipecat: pip install "agione[pipecat]"') from err

__all__ = ["AGIOneRealtimeLLMService"]


class AGIOneRealtimeLLMService(OpenAIRealtimeLLMService):
    """Speech-to-speech Pipecat service backed by AGI One Realtime.

    Everything else (``settings``, tools, interruptions, metrics) behaves as in
    :class:`OpenAIRealtimeLLMService`.
    """

    Settings = OpenAIRealtimeLLMService.Settings

    def __init__(
        self,
        *,
        api_key: Optional[str] = None,
        model: "str | Model | None" = None,
        voice: Optional[str] = DEFAULT_VOICE,
        base_url: Optional[str] = None,
        settings: Optional[OpenAIRealtimeLLMService.Settings] = None,
        **kwargs: Any,
    ):
        """Create the service.

        Args:
            api_key: AGI One API key. Defaults to ``AGIONE_API_KEY``.
            model: ``"pro"`` (default), ``"core"``, ``"go"``, a :class:`agione.Model`
                or a model name. A model set in ``settings`` wins when this is omitted.
            voice: Voice used unless ``settings`` already sets one. ``None``
                keeps the server default.
            base_url: Override the API base URL (``https://...``).
            settings: Pipecat runtime settings, as for ``OpenAIRealtimeLLMService``.
            **kwargs: Passed through to ``OpenAIRealtimeLLMService``.
        """
        api_key = resolve_api_key(api_key)
        if settings is None:
            settings = self.Settings(model=resolve_model(model))
        elif model is not None or not is_given(settings.model) or settings.model is None:
            settings.model = resolve_model(model)
        else:
            settings.model = resolve_model(settings.model)

        url = websocket_base_url(base_url)
        if not url.endswith("/realtime"):
            url += "/realtime"
        super().__init__(api_key=api_key, base_url=url, settings=settings, **kwargs)
        if voice:
            self._apply_default_voice(voice)
        self._reset_live_turn_tracking()

    def _apply_default_voice(self, voice: str) -> None:
        props = self._settings.session_properties
        if not is_given(props) or props is None:
            return
        audio = props.audio or events.AudioConfiguration()
        output = audio.output or events.AudioOutput()
        if output.voice:
            return
        output.voice = voice
        audio.output = output
        props.audio = audio

    # ── first context after the server already answered ────────────────────
    def _reset_live_turn_tracking(self) -> None:
        # Whether the server put items in the conversation this service did not send.
        self._agione_server_started_conversation = False
        self._agione_server_user_text: list[str] = []
        self._agione_server_assistant_text: list[str] = []
        self._agione_server_call_ids: set[str] = set()

    async def _connect(self):
        self._reset_live_turn_tracking()  # a new connection is a new conversation
        await super()._connect()

    async def _handle_evt_conversation_item_added(self, evt):
        item = evt.item
        if not self._messages_added_manually.get(item.id):
            self._agione_server_started_conversation = True
            if item.type == "function_call" and item.call_id:
                self._agione_server_call_ids.add(item.call_id)
        await super()._handle_evt_conversation_item_added(evt)

    async def handle_evt_input_audio_transcription_completed(self, evt):
        """Remember what the server heard, then continue as the base service does."""
        if evt.transcript:
            self._agione_server_user_text.append(evt.transcript)
        await super().handle_evt_input_audio_transcription_completed(evt)

    async def _handle_evt_response_done(self, evt):
        for item in evt.response.output or []:
            for part in item.content or []:
                text = part.transcript or part.text
                if text:
                    self._agione_server_assistant_text.append(text)
        await super()._handle_evt_response_done(evt)

    async def _handle_context(self, context: LLMContext, direction: FrameDirection):
        if (
            self._context
            or not self._llm_needs_conversation_setup
            or not self._agione_server_started_conversation
        ):
            await super()._handle_context(context, direction)
            return

        # First context, and the server is already talking with the user.
        self._context = context
        await self._process_completed_function_calls(send_new_results=False)

        # Send only what the server does not have yet (e.g. seeded history).
        # Instructions and tools go out with the session update below.
        pending = self._messages_not_on_server(context)
        if pending:
            adapter = self.get_llm_adapter()
            params = await adapter.get_llm_invocation_params(LLMContext(messages=pending))
            for item in params["messages"]:
                self._messages_added_manually[item.id] = True
                await self.send_client_event(events.ConversationItemCreateEvent(item=item))
        await self._send_session_update()
        self._llm_needs_conversation_setup = False

        # No response.create for the turn itself: the server answered it. A
        # context coming upstream still asks for a response to tool results.
        if direction == FrameDirection.UPSTREAM and self._results_awaiting_response:
            await self._create_response()

    def _messages_not_on_server(self, context: LLMContext) -> list[Any]:
        user_heard = _squash(" ".join(self._agione_server_user_text))
        assistant_said = _squash(" ".join(self._agione_server_assistant_text))
        pending = []
        for message in context.get_messages():
            if not isinstance(message, dict):
                continue
            role = message.get("role")
            if role == "system":
                continue
            if role == "tool" and message.get("tool_call_id") in self._agione_server_call_ids:
                continue
            calls = message.get("tool_calls") or []
            if role == "assistant" and calls and all(c.get("id") in self._agione_server_call_ids for c in calls):
                continue
            if role in ("user", "assistant") and not calls:
                text = _squash(standard_message_text(message))
                heard = user_heard if role == "user" else assistant_said
                if not text or text in heard:
                    continue
            pending.append(message)
        return pending


def _squash(text: str) -> str:
    return re.sub(r"\s+", "", text or "")
