"""AGI One Python SDK.

One package for every way of connecting to AGI One Realtime:

* :func:`agione.connect` - async realtime voice client (core, no extras).
* :func:`agione.create_client_secret` - mint short-lived keys for browsers and apps.
* :mod:`agione.livekit` - LiveKit Agents model factory (``pip install "agione[livekit]"``).
* :mod:`agione.pipecat` - Pipecat speech-to-speech service (``pip install "agione[pipecat]"``).
"""

from ._config import (
    API_KEY_ENV,
    BASE_URL_ENV,
    DEFAULT_BASE_URL,
    DEFAULT_VOICE,
    SAMPLE_RATE,
    SESSION_FIELDS,
    Model,
    build_session,
    realtime_url,
    resolve_model,
)
from ._version import __version__
from .errors import AGIOneError, APIError, AuthenticationError, ConnectionClosed, RealtimeError
from .realtime import RealtimeConnection, RealtimeEvent, Tool, ToolCall, connect
from .rest import (
    ClientSecret,
    acreate_client_secret,
    aget_usage,
    alist_voices,
    create_client_secret,
    get_usage,
    list_voices,
)

__all__ = [
    "API_KEY_ENV",
    "BASE_URL_ENV",
    "DEFAULT_BASE_URL",
    "DEFAULT_VOICE",
    "SAMPLE_RATE",
    "SESSION_FIELDS",
    "AGIOneError",
    "APIError",
    "AuthenticationError",
    "ClientSecret",
    "ConnectionClosed",
    "Model",
    "RealtimeConnection",
    "RealtimeError",
    "RealtimeEvent",
    "Tool",
    "ToolCall",
    "__version__",
    "acreate_client_secret",
    "aget_usage",
    "alist_voices",
    "build_session",
    "connect",
    "create_client_secret",
    "get_usage",
    "list_voices",
    "realtime_url",
    "resolve_model",
]
