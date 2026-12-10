import pytest

import agione
from agione._config import resolve_api_key, websocket_base_url


def test_model_presets_and_aliases():
    assert agione.resolve_model(None) == "agione-realtime-1-pro"
    assert agione.resolve_model("pro") == "agione-realtime-1-pro"
    assert agione.resolve_model(" Core ") == "agione-realtime-1-core"
    assert agione.resolve_model("GO") == "agione-realtime-1-go"
    assert agione.resolve_model(agione.Model.PRO) == "agione-realtime-1-pro"
    assert agione.resolve_model(agione.Model.CORE) == "agione-realtime-1-core"
    assert agione.resolve_model(agione.Model.GO) == "agione-realtime-1-go"
    for full in ("agione-realtime-1-pro", "agione-realtime-1-core", "agione-realtime-1-go"):
        assert agione.resolve_model(full) == full
    # earlier names keep working
    assert agione.resolve_model("standard") == "agione-realtime-1-pro"
    assert agione.resolve_model("FAST") == "agione-realtime-1-core"
    assert agione.resolve_model("lite") == "agione-realtime-1-go"
    assert agione.resolve_model(agione.Model.STANDARD) == "agione-realtime-1-pro"
    assert agione.resolve_model(agione.Model.FAST) == "agione-realtime-1-core"
    assert agione.resolve_model("agione-realtime-1") == "agione-realtime-1-pro"
    assert agione.resolve_model("agione-realtime-1-fast") == "agione-realtime-1-core"
    assert agione.resolve_model("agione-realtime-1-lite") == "agione-realtime-1-go"
    assert agione.resolve_model("agione-realtime-2-preview") == "agione-realtime-2-preview"


def test_urls(monkeypatch):
    assert agione.realtime_url("go") == "wss://realtime.agioneos.com/v1/realtime?model=agione-realtime-1-go"
    assert websocket_base_url("http://localhost:8000/v1/") == "ws://localhost:8000/v1"
    monkeypatch.setenv("AGIONE_BASE_URL", "https://staging.example.com/v1")
    assert agione.realtime_url() == "wss://staging.example.com/v1/realtime?model=agione-realtime-1-pro"


def test_api_key_from_env_and_missing(monkeypatch):
    with pytest.raises(agione.AuthenticationError):
        resolve_api_key()
    monkeypatch.setenv("AGIONE_API_KEY", "  test-key  ")
    assert resolve_api_key() == "test-key"
    assert resolve_api_key("explicit") == "explicit"


def test_build_session_defaults_to_mei_and_only_given_fields():
    s = agione.build_session()
    assert s == {"type": "realtime", "audio": {"output": {"voice": "mei"}}}
    s = agione.build_session(voice=None)
    assert s == {"type": "realtime"}


def test_build_session_full():
    tool = agione.Tool(name="t", description="d", handler=lambda: 1)
    s = agione.build_session(model="core", instructions="hi", language="zh", tools=[tool, {"type": "function", "name": "u"}],
                             turn_detection=None, speed=1.1, output_modalities=["text"],
                             extra={"audio": {"input": {"noise_reduction": None}}, "agione": {"barge": "instant"}})
    assert s["model"] == "agione-realtime-1-core"
    assert s["audio"]["input"] == {"transcription": {"language": "zh"}, "turn_detection": None, "noise_reduction": None}
    assert s["audio"]["output"] == {"voice": "mei", "speed": 1.1}
    assert [t["name"] for t in s["tools"]] == ["t", "u"]
    assert "handler" not in s["tools"][0]
    assert s["agione"] == {"barge": "instant"}


def test_rejected_fields_are_caught_locally():
    with pytest.raises(ValueError, match="reasoning"):
        agione.build_session(extra={"reasoning": {"effort": "low"}})
    with pytest.raises(ValueError, match="temperature"):
        agione.build_session(extra={"temperature": 0.7})


def test_bad_tool_type():
    with pytest.raises(TypeError):
        agione.build_session(tools=[object()])
