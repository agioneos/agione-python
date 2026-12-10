"""Offline tests: construction of the Pipecat service, no network."""

import asyncio

import pytest

pytest.importorskip("pipecat.services.openai.realtime")

from pipecat.services.openai.realtime.llm import OpenAIRealtimeLLMService  # noqa: E402

import agione  # noqa: E402
from agione.pipecat import AGIOneRealtimeLLMService  # noqa: E402

URL = "wss://realtime.agioneos.com/v1/realtime"


def test_is_openai_realtime_service():
    assert issubclass(AGIOneRealtimeLLMService, OpenAIRealtimeLLMService)


def test_defaults():
    s = AGIOneRealtimeLLMService(api_key="test")
    assert s.base_url == f"{URL}?model=agione-realtime-1-pro"
    assert s.api_key == "test"
    assert s._settings.session_properties.audio.output.voice == "mei"


@pytest.mark.parametrize("model, expected", [
    ("pro", "agione-realtime-1-pro"),
    ("Core", "agione-realtime-1-core"),
    ("go", "agione-realtime-1-go"),
    (agione.Model.GO, "agione-realtime-1-go"),
    ("agione-realtime-1-core", "agione-realtime-1-core"),
    # earlier names keep working
    ("fast", "agione-realtime-1-core"),
    ("Standard", "agione-realtime-1-pro"),
    (agione.Model.FAST, "agione-realtime-1-core"),
    ("agione-realtime-1-fast", "agione-realtime-1-core"),
    ("agione-realtime-1-lite", "agione-realtime-1-go"),
])
def test_model_presets(model, expected):
    assert AGIOneRealtimeLLMService(api_key="t", model=model).base_url.endswith(f"?model={expected}")


def test_model_from_settings_and_default():
    s = AGIOneRealtimeLLMService(api_key="t", settings=AGIOneRealtimeLLMService.Settings(model="go"))
    assert s.base_url.endswith("?model=agione-realtime-1-go")
    s = AGIOneRealtimeLLMService(api_key="t", settings=AGIOneRealtimeLLMService.Settings(system_instruction="x"))
    assert s.base_url.endswith("?model=agione-realtime-1-pro")


def test_voice_from_settings_is_kept():
    from pipecat.services.openai.realtime import events
    props = events.SessionProperties(audio=events.AudioConfiguration(output=events.AudioOutput(voice="jing")))
    s = AGIOneRealtimeLLMService(api_key="t", settings=AGIOneRealtimeLLMService.Settings(session_properties=props))
    assert s._settings.session_properties.audio.output.voice == "jing"


def test_key_from_env_and_missing(monkeypatch):
    with pytest.raises(agione.AuthenticationError, match="AGIONE_API_KEY"):
        AGIOneRealtimeLLMService()
    monkeypatch.setenv("AGIONE_API_KEY", "from-env")
    assert AGIOneRealtimeLLMService().api_key == "from-env"


@pytest.mark.parametrize("base", ["https://example.test/v1", "wss://example.test/v1/realtime"])
def test_custom_base_url(base):
    s = AGIOneRealtimeLLMService(api_key="t", base_url=base)
    assert s.base_url.startswith("wss://example.test/v1/realtime?model=")


def test_auth_header_uses_bearer():
    s = AGIOneRealtimeLLMService(api_key="test")
    assert asyncio.run(s._auth_headers()) == {"Authorization": "Bearer test"}
