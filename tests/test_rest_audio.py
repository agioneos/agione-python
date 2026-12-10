import asyncio
import io
import json
import urllib.error

import pytest

import agione
from agione import audio


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


@pytest.fixture
def http(monkeypatch):
    calls = []
    state = {"reply": {"value": "ek_abc", "expires_at": 123, "session": {"model": "agione-realtime-1-pro"}},
             "error": None}

    def urlopen(req, timeout=None):
        calls.append(req)
        if state["error"]:
            code, body = state["error"]
            raise urllib.error.HTTPError(req.full_url, code, "err", {}, io.BytesIO(json.dumps(body).encode()))
        return _Resp(json.dumps(state["reply"]).encode())

    monkeypatch.setattr("urllib.request.urlopen", urlopen)
    return calls, state


def test_create_client_secret(http):
    calls, _ = http
    secret = agione.create_client_secret(api_key="sk-test", model="go", instructions="hi", expires_in=60,
                                         safety_identifier="u-1")
    req = calls[0]
    assert req.full_url == "https://realtime.agioneos.com/v1/realtime/client_secrets"
    assert req.get_method() == "POST"
    assert req.headers["Authorization"] == "Bearer sk-test"
    body = json.loads(req.data)
    assert body["session"]["model"] == "agione-realtime-1-go"
    assert body["session"]["instructions"] == "hi"
    assert body["session"]["audio"]["output"]["voice"] == "mei"
    assert body["expires_after"]["seconds"] == 60
    assert body["safety_identifier"] == "u-1"
    assert secret.value == "ek_abc" and secret.expires_at == 123
    assert "ek_abc" not in repr(secret)


def test_client_secret_with_raw_session_and_env_key(http, monkeypatch):
    calls, _ = http
    monkeypatch.setenv("AGIONE_API_KEY", "sk-env")
    agione.create_client_secret(session={"type": "realtime", "instructions": "x"}, model="standard")
    assert calls[0].headers["Authorization"] == "Bearer sk-env"
    assert json.loads(calls[0].data)["session"] == {"type": "realtime", "instructions": "x",
                                                    "model": "agione-realtime-1-pro"}
    with pytest.raises(TypeError):
        agione.create_client_secret(session={}, voice="mei")
    with pytest.raises(ValueError):
        agione.create_client_secret(session={"reasoning": {}})


def test_http_errors(http):
    _, state = http
    state["error"] = (401, {"detail": "invalid_api_key"})
    with pytest.raises(agione.AuthenticationError):
        agione.create_client_secret(api_key="bad")
    state["error"] = (402, {"detail": "insufficient_quota"})
    with pytest.raises(agione.APIError) as info:
        agione.create_client_secret(api_key="k")
    assert info.value.status == 402 and info.value.code == "insufficient_quota"
    state["error"] = (400, {"error": {"code": "invalid_value", "message": "bad voice"}})
    with pytest.raises(agione.APIError, match="bad voice"):
        agione.create_client_secret(api_key="k")


def test_voices_usage_and_async(http):
    calls, state = http
    state["reply"] = {"voices": []}
    assert agione.list_voices(api_key="k", language="zh") == {"voices": []}
    assert calls[-1].full_url == "https://realtime.agioneos.com/v1/voices?language=zh"
    agione.get_usage(api_key="k")
    assert calls[-1].full_url.endswith("/v1/usage")
    state["reply"] = {"value": "ek_z", "expires_at": 1}
    secret = asyncio.run(agione.acreate_client_secret(api_key="k"))
    assert secret.value == "ek_z"


def test_audio_helpers(tmp_path):
    pcm = b"\x10\x00" * 1000
    path = tmp_path / "a.wav"
    audio.write_wav(path, pcm)
    assert audio.read_wav(path) == pcm
    parts = list(audio.chunks(pcm, ms=20))
    assert all(len(p) == 960 for p in parts) and len(parts) == 3
    assert audio.duration_ms(audio.silence(100)) == 100
    assert audio.peak(b"\x00\x80\x01\x00") == 32768


def test_read_wav_rejects_other_formats(tmp_path):
    import wave
    path = tmp_path / "b.wav"
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\x00\x00" * 10)
    with pytest.raises(ValueError, match="24000"):
        audio.read_wav(path)
