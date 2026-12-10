"""Small REST helpers: client secrets, voices and usage.

These use only the standard library, so they work in any server framework.
Every function has an ``async`` twin prefixed with ``a``.
"""

from __future__ import annotations

import asyncio
import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Mapping, Optional

from ._version import __version__
from ._config import Model, build_session, check_session, resolve_api_key, resolve_base_url, resolve_model
from .errors import APIError, AuthenticationError

_USER_AGENT = f"agione-python/{__version__}"


@dataclass(frozen=True)
class ClientSecret:
    """A short-lived key (``ek_...``) for browsers and mobile apps.

    Attributes:
        value: The secret. Hand it to the client; it connects with it exactly
            like with an API key, and the session settings baked into it apply.
        expires_at: Unix time after which new connections with it are refused.
        session: The effective session settings the server will apply.
    """

    value: str
    expires_at: int
    session: dict = field(default_factory=dict)

    def __repr__(self) -> str:  # never print the secret itself
        return f"ClientSecret(value='ek_…', expires_at={self.expires_at})"


def _request(method: str, path: str, *, api_key: Optional[str], base_url: Optional[str],
             body: Optional[Mapping[str, Any]] = None, query: Optional[Mapping[str, str]] = None,
             headers: Optional[Mapping[str, str]] = None, timeout: float = 20.0) -> Any:
    key = resolve_api_key(api_key)
    url = resolve_base_url(base_url) + path
    if query:
        clean = {k: v for k, v in query.items() if v}
        if clean:
            url += "?" + urllib.parse.urlencode(clean)
    data = None
    all_headers = {"Authorization": f"Bearer {key}", "User-Agent": _USER_AGENT, "Accept": "application/json"}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        all_headers["Content-Type"] = "application/json"
    all_headers.update(headers or {})
    req = urllib.request.Request(url, data=data, method=method, headers=all_headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - fixed https endpoint
            raw = resp.read()
    except urllib.error.HTTPError as err:
        raise _http_error(err) from None
    except urllib.error.URLError as err:
        raise APIError(f"could not reach AGI One: {err.reason}") from None
    return json.loads(raw.decode("utf-8")) if raw else None


def _http_error(err: urllib.error.HTTPError) -> APIError:
    try:
        payload = json.loads(err.read().decode("utf-8") or "null")
    except Exception:  # noqa: BLE001
        payload = None
    code = None
    message = f"HTTP {err.code}"
    if isinstance(payload, dict):
        detail = payload.get("error") or payload.get("detail")
        if isinstance(detail, dict):
            code = detail.get("code")
            message = detail.get("message") or code or message
        elif isinstance(detail, str):
            code = detail
            message = detail
    cls = AuthenticationError if err.code == 401 else APIError
    if cls is AuthenticationError:
        return AuthenticationError(f"{message} (check your AGI One API key)")
    return APIError(message, status=err.code, code=code, body=payload if isinstance(payload, dict) else None)


def create_client_secret(
    *,
    api_key: Optional[str] = None,
    model: "str | Model | None" = None,
    session: Optional[Mapping[str, Any]] = None,
    expires_in: int = 600,
    safety_identifier: Optional[str] = None,
    base_url: Optional[str] = None,
    **session_fields: Any,
) -> ClientSecret:
    """Mint a short-lived client secret on your server (``POST /v1/realtime/client_secrets``).

    Call this from your backend with your long-lived API key, then give
    ``secret.value`` to the browser or app. The key never leaves your server.

    Args:
        api_key: Your long-lived API key. Defaults to ``AGIONE_API_KEY``.
        model: ``"pro"``, ``"core"``, ``"go"`` or a model name baked into the secret.
        session: A full ``session`` object to bake in. Mutually exclusive with
            ``session_fields``.
        expires_in: Lifetime in seconds (the service clamps it to 10..7200).
        safety_identifier: A stable, anonymous id for your end user. Needed
            when your account requires per-user ids; it lets abuse be blocked
            per user instead of per account.
        base_url: Override the API base URL.
        **session_fields: Shortcut for :func:`agione.build_session` keyword
            arguments (``instructions``, ``voice``, ``language``, ``tools`` ...).

    Returns:
        A :class:`ClientSecret`.
    """
    if session is not None and session_fields:
        raise TypeError("pass either session= or session keyword fields, not both")
    if session is None:
        session = build_session(model=model, **session_fields)
    else:
        session = dict(session)
        check_session(session)
        if model is not None:
            session["model"] = resolve_model(model)
    body: dict = {"session": session, "expires_after": {"anchor": "created_at", "seconds": int(expires_in)}}
    if safety_identifier:
        body["safety_identifier"] = safety_identifier
    data = _request("POST", "/realtime/client_secrets", api_key=api_key, base_url=base_url, body=body)
    if not isinstance(data, dict) or not data.get("value"):
        raise APIError("unexpected response from client_secrets", body=data if isinstance(data, dict) else None)
    return ClientSecret(value=data["value"], expires_at=int(data.get("expires_at") or 0),
                        session=dict(data.get("session") or {}))


def list_voices(*, api_key: Optional[str] = None, language: Optional[str] = None, gender: Optional[str] = None,
                search: Optional[str] = None, base_url: Optional[str] = None) -> Any:
    """List the voices you can use (``GET /v1/voices``).

    Returns ``{"object": "list", "data": [{"id": "mei", "language": ..., "gender": ...}, ...]}``.
    Use a voice's ``id`` as ``voice=``.
    """
    return _request("GET", "/voices", api_key=api_key, base_url=base_url,
                    query={"language": language or "", "gender": gender or "", "search": search or ""})


def get_usage(*, api_key: Optional[str] = None, base_url: Optional[str] = None) -> Any:
    """Balance, price and recent usage of your account (``GET /v1/usage``). Needs a long-lived key."""
    return _request("GET", "/usage", api_key=api_key, base_url=base_url)


async def acreate_client_secret(**kwargs: Any) -> ClientSecret:
    """Async version of :func:`create_client_secret`."""
    return await asyncio.to_thread(create_client_secret, **kwargs)


async def alist_voices(**kwargs: Any) -> Any:
    """Async version of :func:`list_voices`."""
    return await asyncio.to_thread(list_voices, **kwargs)


async def aget_usage(**kwargs: Any) -> Any:
    """Async version of :func:`get_usage`."""
    return await asyncio.to_thread(get_usage, **kwargs)
