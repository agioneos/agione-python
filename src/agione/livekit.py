"""LiveKit Agents integration (``pip install "agione[livekit]"``).

AGI One Realtime speaks the OpenAI Realtime protocol, so LiveKit's own OpenAI
realtime client works with it. :func:`realtime_model` returns that client
pre-configured for AGI One: endpoint, model name, API key, an AGI One voice,
and none of the options the service rejects::

    from livekit.agents import Agent, AgentSession
    from agione.livekit import realtime_model

    session = AgentSession(llm=realtime_model("core"))
"""

from __future__ import annotations

import logging
from typing import Any, Optional

from ._config import DEFAULT_VOICE, Model, resolve_api_key, resolve_model, websocket_base_url

try:
    from livekit.plugins import openai as _lk_openai
except ImportError as err:  # pragma: no cover - exercised only without the extra
    raise ImportError(
        'agione.livekit needs LiveKit Agents: pip install "agione[livekit]"'
    ) from err

__all__ = ["UNSUPPORTED_OPTIONS", "realtime_model"]

log = logging.getLogger("agione")

#: LiveKit options AGI One Realtime does not accept. ``reasoning`` is rejected
#: by the service (``unknown_parameter``); ``temperature`` is unused by LiveKit.
UNSUPPORTED_OPTIONS = frozenset({"reasoning", "temperature"})

_DEFAULT = object()


def realtime_model(
    model: "str | Model | None" = None,
    *,
    api_key: Optional[str] = None,
    voice: str = DEFAULT_VOICE,
    language: Optional[str] = None,
    base_url: Optional[str] = None,
    turn_detection: Any = _DEFAULT,
    **kwargs: Any,
) -> "_lk_openai.realtime.RealtimeModel":
    """Create a LiveKit ``RealtimeModel`` connected to AGI One Realtime.

    Args:
        model: ``"pro"`` (default), ``"core"``, ``"go"``, a :class:`agione.Model` or a model name.
        api_key: AGI One API key. Defaults to ``AGIONE_API_KEY``.
        voice: Voice name (default ``"mei"``). LiveKit's own default, ``marin``,
            is an OpenAI voice name and would only be mapped to a similar voice.
        language: ISO-639-1 code (``"zh"``, ``"en"``...) to lock speech
            recognition; omitted means automatic.
        base_url: Override the API base URL (``https://...``; converted to ``wss://``).
        turn_detection: LiveKit/OpenAI turn detection object, ``None`` to turn
            it off, or omitted for semantic turn detection (the service default).
        **kwargs: Any other ``RealtimeModel`` option (``http_session``,
            ``modalities``, ``speed``, ``tool_choice``...). Options the service
            rejects (``reasoning``, ``temperature``) are dropped with a warning.
    """
    from openai.types.realtime import AudioTranscription
    from openai.types.realtime.realtime_audio_input_turn_detection import SemanticVad

    for name in UNSUPPORTED_OPTIONS & set(kwargs):
        kwargs.pop(name)
        log.warning("agione.livekit: option %r is not supported by AGI One Realtime and was dropped", name)

    if turn_detection is _DEFAULT:
        turn_detection = SemanticVad(type="semantic_vad", eagerness="auto",
                                     create_response=True, interrupt_response=True)
    if language is not None and "input_audio_transcription" not in kwargs:
        kwargs["input_audio_transcription"] = AudioTranscription(language=language)

    return _lk_openai.realtime.RealtimeModel(
        model=resolve_model(model),
        base_url=websocket_base_url(base_url),
        api_key=resolve_api_key(api_key),
        voice=voice,
        turn_detection=turn_detection,
        **kwargs,
    )
