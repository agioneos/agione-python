import logging

import pytest

pytest.importorskip("livekit.plugins.openai")

import asyncio

import agione
from agione.livekit import realtime_model


def _session_update(model):
    async def build():
        sess = model.session()
        try:
            ev = sess._create_session_update_event()
        finally:
            await sess.aclose()
        return ev if isinstance(ev, dict) else ev.model_dump(by_alias=True, exclude_unset=True, mode="json")
    return asyncio.run(build())


def test_factory_defaults(monkeypatch):
    monkeypatch.setenv("AGIONE_API_KEY", "sk-test")
    m = realtime_model("core")
    assert m.model == "agione-realtime-1-core"
    opts = m._opts
    assert opts.api_key == "sk-test"
    assert opts.voice == "mei"
    assert opts.base_url.startswith("wss://realtime.agioneos.com/v1")
    assert realtime_model().model == "agione-realtime-1-pro"
    assert realtime_model("go").model == "agione-realtime-1-go"
    assert realtime_model("fast").model == "agione-realtime-1-core"


def test_session_update_only_uses_supported_fields(caplog):
    with caplog.at_level(logging.WARNING, logger="agione"):
        m = realtime_model(api_key="k", language="zh", reasoning={"effort": "low"}, temperature=0.5)
    assert "reasoning" in caplog.text
    session = _session_update(m)["session"]
    agione._config.check_session(session)  # raises if the service would reject a field
    assert session["audio"]["output"]["voice"] == "mei"
    assert session["audio"]["input"]["turn_detection"]["type"] == "semantic_vad"
    assert session["audio"]["input"]["transcription"]["language"] == "zh"
    assert "reasoning" not in session


def test_missing_key_raises():
    with pytest.raises(agione.AuthenticationError):
        realtime_model()
