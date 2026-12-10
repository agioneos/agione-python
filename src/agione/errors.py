"""Exceptions raised by the AGI One SDK."""

from __future__ import annotations

from typing import Any, Mapping, Optional


class AGIOneError(Exception):
    """Base class for every error raised by this package."""


class AuthenticationError(AGIOneError):
    """The API key is missing, wrong or revoked."""


class APIError(AGIOneError):
    """The service answered with an error.

    Attributes:
        status: HTTP status code, when the error came from an HTTP request or
            the WebSocket handshake.
        code: Error code from the service (for example ``insufficient_quota``).
        body: Parsed error body or realtime ``error`` event, when available.
    """

    def __init__(self, message: str, *, status: Optional[int] = None, code: Optional[str] = None,
                 body: Optional[Mapping[str, Any]] = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.body = dict(body) if body else None


class RealtimeError(APIError):
    """A realtime ``error`` event that ended the session setup or connection."""


class ConnectionClosed(AGIOneError):
    """The realtime connection was closed."""

    def __init__(self, message: str = "connection closed", *, code: Optional[int] = None,
                 reason: Optional[str] = None):
        super().__init__(message)
        self.code = code
        self.reason = reason
