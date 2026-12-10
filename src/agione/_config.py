"""Public constants, model presets and small helpers shared by every integration."""

from __future__ import annotations

import os
from enum import Enum
from typing import Any, Mapping, Optional

#: HTTPS base URL of the public AGI One API.
DEFAULT_BASE_URL = "https://realtime.agioneos.com/v1"

#: Environment variable holding the API key (``sk-agione-...``) or a client secret (``ek_...``).
API_KEY_ENV = "AGIONE_API_KEY"

#: Environment variable that overrides :data:`DEFAULT_BASE_URL` (for example a staging endpoint).
BASE_URL_ENV = "AGIONE_BASE_URL"

#: Default voice used by this SDK. ``mei`` is a Mandarin female voice; any voice
#: listed by :func:`agione.list_voices` (or an OpenAI voice name) is accepted.
DEFAULT_VOICE = "mei"

#: Audio format accepted and produced by the service: 16-bit PCM, mono, 24 kHz.
SAMPLE_RATE = 24000
CHANNELS = 1
SAMPLE_WIDTH = 2


class Model(str, Enum):
    """Models.

    ``PRO`` (the default) has the most lifelike voice. ``CORE`` is balanced and
    keeps each reply to two or three sentences. ``GO`` costs the least.
    ``STANDARD`` and ``FAST`` are kept as aliases of ``PRO`` and ``CORE`` for
    code written against earlier versions.
    """

    PRO = "agione-realtime-1-pro"
    CORE = "agione-realtime-1-core"
    GO = "agione-realtime-1-go"
    STANDARD = "agione-realtime-1-pro"  # alias of PRO
    FAST = "agione-realtime-1-core"  # alias of CORE


_ALIASES = {
    "pro": Model.PRO.value,
    "core": Model.CORE.value,
    "go": Model.GO.value,
    "default": Model.PRO.value,
    # Earlier names, still accepted and billed as the new model.
    "standard": Model.PRO.value,
    "normal": Model.PRO.value,
    "fast": Model.CORE.value,
    "lite": Model.GO.value,
    "agione-realtime-1": Model.PRO.value,
    "agione-realtime-1-fast": Model.CORE.value,
    "agione-realtime-1-lite": Model.GO.value,
}

#: Top-level ``session`` fields the service accepts in ``session.update``.
#: Anything else (for example ``reasoning`` or ``temperature``) is rejected by
#: the server with ``unknown_parameter``.
SESSION_FIELDS = frozenset({
    "type", "model", "output_modalities", "instructions", "tools", "tool_choice",
    "max_output_tokens", "tracing", "truncation", "prompt", "include", "audio", "agione",
})

#: Fields the server echoes back and ignores when sent.
_READ_ONLY_FIELDS = frozenset({"id", "object", "expires_at"})


def resolve_model(model: "str | Model | None") -> str:
    """Turn ``"pro"``, ``"core"``, ``"go"``, a :class:`Model` or a full model name into a model name.

    The earlier names ``"standard"``, ``"fast"``, ``agione-realtime-1``,
    ``agione-realtime-1-fast`` and ``agione-realtime-1-lite`` map to the new ones.
    """
    if model is None:
        return Model.PRO.value
    if isinstance(model, Model):
        return model.value
    text = str(model).strip()
    return _ALIASES.get(text.lower(), text)


def resolve_api_key(api_key: Optional[str] = None) -> str:
    """Return ``api_key`` or the ``AGIONE_API_KEY`` environment variable.

    Raises:
        agione.AuthenticationError: If neither is set.
    """
    from .errors import AuthenticationError

    key = (api_key or os.environ.get(API_KEY_ENV) or "").strip()
    if not key:
        raise AuthenticationError(
            f"AGI One API key missing: pass api_key= or set {API_KEY_ENV}. "
            "Create a key at https://realtime.agioneos.com/console"
        )
    return key


def resolve_base_url(base_url: Optional[str] = None) -> str:
    """HTTPS base URL: the argument, ``AGIONE_BASE_URL`` or the public endpoint."""
    url = (base_url or os.environ.get(BASE_URL_ENV) or DEFAULT_BASE_URL).strip()
    return url.rstrip("/")


def websocket_base_url(base_url: Optional[str] = None) -> str:
    """WebSocket form of the base URL (``https`` -> ``wss``, ``http`` -> ``ws``)."""
    url = resolve_base_url(base_url)
    if url.startswith("https://"):
        return "wss://" + url[len("https://"):]
    if url.startswith("http://"):
        return "ws://" + url[len("http://"):]
    return url


def realtime_url(model: "str | Model | None" = None, base_url: Optional[str] = None) -> str:
    """Full WebSocket URL of the realtime endpoint for ``model``."""
    return f"{websocket_base_url(base_url)}/realtime?model={resolve_model(model)}"


def check_session(session: Mapping[str, Any]) -> None:
    """Raise :class:`ValueError` for top-level fields the service would reject."""
    unknown = sorted(set(session) - SESSION_FIELDS - _READ_ONLY_FIELDS)
    if unknown:
        raise ValueError(
            f"session field(s) not supported by AGI One Realtime: {', '.join(unknown)}. "
            f"Supported: {', '.join(sorted(SESSION_FIELDS))}."
        )


def build_session(
    *,
    model: "str | Model | None" = None,
    instructions: Optional[str] = None,
    voice: Optional[str] = DEFAULT_VOICE,
    language: Optional[str] = None,
    tools: Optional[list] = None,
    tool_choice: Optional[str] = None,
    output_modalities: Optional[list] = None,
    turn_detection: Any = ...,
    speed: Optional[float] = None,
    extra: Optional[Mapping[str, Any]] = None,
) -> dict:
    """Build a ``session`` object for ``session.update``.

    Only fields that are given are included, so the server keeps its defaults
    for the rest. ``turn_detection=None`` turns server-side turn detection off
    (you then call ``commit_audio()`` and ``create_response()`` yourself);
    leaving it out keeps the server default (semantic turn detection).

    ``extra`` is merged last (nested ``audio`` dicts are merged, not replaced).
    """
    session: dict = {"type": "realtime"}
    if model is not None:
        session["model"] = resolve_model(model)
    if instructions is not None:
        session["instructions"] = instructions
    if tools is not None:
        session["tools"] = [_tool_schema(t) for t in tools]
    if tool_choice is not None:
        session["tool_choice"] = tool_choice
    if output_modalities is not None:
        session["output_modalities"] = list(output_modalities)
    audio_in: dict = {}
    audio_out: dict = {}
    if language is not None:
        audio_in["transcription"] = {"language": language}
    if turn_detection is not ...:
        audio_in["turn_detection"] = turn_detection
    if voice is not None:
        audio_out["voice"] = voice
    if speed is not None:
        audio_out["speed"] = speed
    if audio_in or audio_out:
        session["audio"] = {}
        if audio_in:
            session["audio"]["input"] = audio_in
        if audio_out:
            session["audio"]["output"] = audio_out
    if extra:
        _deep_merge(session, dict(extra))
    check_session(session)
    return session


def _tool_schema(tool: Any) -> dict:
    schema = getattr(tool, "schema", None)
    if callable(schema):
        return schema()
    if isinstance(tool, Mapping):
        return dict(tool)
    raise TypeError(f"tools must be dicts or agione.Tool objects, got {type(tool).__name__}")


def _deep_merge(target: dict, patch: Mapping[str, Any]) -> None:
    for key, value in patch.items():
        if isinstance(value, Mapping) and isinstance(target.get(key), dict):
            _deep_merge(target[key], value)
        else:
            target[key] = value
