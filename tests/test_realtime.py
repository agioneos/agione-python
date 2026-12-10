import asyncio
import base64
import json

import pytest

import agione
from agione.realtime import RealtimeEvent


async def _open_and(fake_server_factory, script, **kwargs):
    """Start a fake server running ``script``, connect, return (server, connection)."""
    server = await fake_server_factory(script)
    conn = await agione.connect(api_key="test-key", base_url=server.url, **kwargs)
    return server, conn


def test_connect_sends_auth_model_and_session(run, fake_server_factory):
    async def script(s):
        await s.standard_open()

    async def main():
        server, conn = await _open_and(fake_server_factory, script, model="core", instructions="Be brief.",
                                       language="zh", safety_identifier="user-1")
        s = server.sessions[0]
        assert s.headers["Authorization"] == "Bearer test-key"
        assert s.headers["OpenAI-Safety-Identifier"] == "user-1"
        assert s.headers["User-Agent"].startswith("agione-python/")
        assert s.path == "/v1/realtime?model=agione-realtime-1-core"
        update = s.received[-1]["session"]
        assert update["instructions"] == "Be brief."
        assert update["audio"]["output"]["voice"] == "mei"
        assert update["audio"]["input"]["transcription"] == {"language": "zh"}
        assert "model" not in update  # the model comes from the URL
        assert conn.session["instructions"] == "Be brief."
        await conn.close()
        await server.stop()

    run(main())


def test_async_with_and_events_kept_during_setup(run, fake_server_factory):
    async def script(s):
        await s.send("session.created", session={})
        await s.expect("session.update")
        await s.send("input_audio_buffer.speech_started", audio_start_ms=0)
        await s.send("session.updated", session={})
        await s.send("response.output_audio.delta", delta=base64.b64encode(b"\x01\x02").decode())
        await s.send("response.output_audio_transcript.delta", delta="你好")
        await s.ws.close()

    async def main():
        server = await fake_server_factory(script)
        types, audio, text = [], b"", ""
        async with agione.connect(api_key="k", base_url=server.url) as rt:
            async for event in rt:
                types.append(event.type)
                audio += event.audio
                text += event.text if event.type.endswith(".delta") else ""
        assert types == ["input_audio_buffer.speech_started", "response.output_audio.delta",
                         "response.output_audio_transcript.delta"]
        assert audio == b"\x01\x02" and text == "你好"
        assert rt.closed
        await server.stop()

    run(main())


def test_send_helpers(run, fake_server_factory):
    got = []

    async def script(s):
        await s.standard_open()
        for _ in range(6):
            got.append(await s.expect(await_type.pop(0)))

    await_type = ["input_audio_buffer.append", "input_audio_buffer.commit", "input_audio_buffer.clear",
                  "conversation.item.create", "response.create", "response.create"]

    async def main():
        server, conn = await _open_and(fake_server_factory, script)
        await conn.append_audio(b"\x00\x01" * 10)
        await conn.append_audio(b"")  # ignored
        await conn.commit_audio()
        await conn.clear_audio()
        await conn.send_text("hello")
        await conn.create_response(instructions="say hi")
        await asyncio.sleep(0.2)
        assert base64.b64decode(got[0]["audio"]) == b"\x00\x01" * 10
        assert got[3]["item"]["content"] == [{"type": "input_text", "text": "hello"}]
        assert "response" not in got[4]
        assert got[5]["response"] == {"instructions": "say hi"}
        await conn.close()
        await server.stop()

    run(main())


def test_interrupt_cancels_and_truncates(run, fake_server_factory):
    sent = []

    async def script(s):
        await s.standard_open()
        await s.send("response.created", response={"id": "resp_1", "status": "in_progress"})
        await s.send("response.output_item.added", item={"id": "item_9", "type": "message"})
        sent.append(await s.expect("response.cancel"))
        sent.append(await s.expect("conversation.item.truncate"))

    async def main():
        server, conn = await _open_and(fake_server_factory, script)
        assert (await conn.recv()).type == "response.created"
        assert (await conn.recv()).type == "response.output_item.added"
        assert conn.response_id == "resp_1"
        await conn.interrupt(played_ms=1234)
        await asyncio.sleep(0.2)
        assert sent[0]["response_id"] == "resp_1"
        assert sent[1] == {"type": "conversation.item.truncate", "item_id": "item_9", "content_index": 0,
                           "audio_end_ms": 1234}
        await conn.close()
        await server.stop()

    run(main())


def test_cancel_without_response_sends_nothing(run, fake_server_factory):
    async def script(s):
        await s.standard_open()
        await s.expect("input_audio_buffer.commit")

    async def main():
        server, conn = await _open_and(fake_server_factory, script)
        await conn.cancel_response()
        await conn.commit_audio()
        await asyncio.sleep(0.1)
        assert [e["type"] for e in server.sessions[0].received] == ["session.update", "input_audio_buffer.commit"]
        await conn.close()
        await server.stop()

    run(main())


def _tool_round(calls):
    return {"id": "resp_t", "status": "completed",
            "output": [{"type": "function_call", "name": n, "call_id": c, "arguments": a} for n, c, a in calls]}


def test_tool_calls_run_and_reply(run, fake_server_factory):
    out = []

    async def script(s):
        await s.standard_open()
        await s.send("response.created", response={"id": "resp_t"})
        await s.send("response.done", response=_tool_round([
            ("get_weather", "call_1", json.dumps({"city": "北京"})),
            ("add", "call_2", json.dumps({"a": 1, "b": 2})),
        ]))
        out.append(await s.expect("conversation.item.create"))
        out.append(await s.expect("conversation.item.create"))
        out.append(await s.expect("response.create"))

    async def weather(city):
        return {"city": city, "temp_c": 21}

    async def main():
        tools = [agione.Tool(name="get_weather", parameters={"type": "object"}, handler=weather),
                 {"type": "function", "name": "add"}]
        server, conn = await _open_and(fake_server_factory, script, tools=tools,
                                       tool_handlers={"add": lambda a, b: a + b})
        sess_tools = server.sessions[0].received[0]["session"]["tools"]
        assert [t["name"] for t in sess_tools] == ["get_weather", "add"]
        assert (await conn.recv()).type == "response.created"
        assert (await conn.recv()).type == "response.done"
        for _ in range(30):
            if len(out) == 3:
                break
            await asyncio.sleep(0.05)
        items = {o["item"]["call_id"]: o["item"]["output"] for o in out[:2]}
        assert json.loads(items["call_1"]) == {"city": "北京", "temp_c": 21}
        assert items["call_2"] == "3"
        assert out[2]["type"] == "response.create"
        await conn.close()
        await server.stop()

    run(main())


def test_tool_errors_are_reported_to_the_model(run, fake_server_factory):
    out = []

    async def script(s):
        await s.standard_open()
        await s.send("response.done", response=_tool_round([("boom", "call_x", "{}")]))
        out.append(await s.expect("conversation.item.create"))

    def boom():
        raise RuntimeError("nope")

    async def main():
        server, conn = await _open_and(fake_server_factory, script, tool_handlers={"boom": boom})
        await conn.recv()
        for _ in range(30):
            if out:
                break
            await asyncio.sleep(0.05)
        assert "RuntimeError: nope" in out[0]["item"]["output"]
        await conn.close()
        await server.stop()

    run(main())


def test_on_tool_call_fallback_and_unhandled_calls(run, fake_server_factory):
    out = []

    async def script(s):
        await s.standard_open()
        await s.send("response.done", response=_tool_round([("anything", "call_a", '{"x": 1}')]))
        out.append(await s.expect("conversation.item.create"))

    async def main():
        seen = []
        server, conn = await _open_and(fake_server_factory, script,
                                       on_tool_call=lambda call: seen.append(call) or "ok")
        await conn.recv()
        for _ in range(30):
            if out:
                break
            await asyncio.sleep(0.05)
        assert seen[0].name == "anything" and seen[0].arguments == {"x": 1}
        assert out[0]["item"]["output"] == "ok"
        await conn.close()
        await server.stop()

    run(main())


def test_no_handler_leaves_call_to_caller(run, fake_server_factory):
    async def script(s):
        await s.standard_open()
        await s.send("response.done", response=_tool_round([("mine", "call_m", "{}")]))
        await asyncio.sleep(0.3)

    async def main():
        server, conn = await _open_and(fake_server_factory, script)
        event = await conn.recv()
        assert event.type == "response.done"
        await asyncio.sleep(0.2)
        assert [e["type"] for e in server.sessions[0].received] == ["session.update"]
        await conn.close()
        await server.stop()

    run(main())


def test_rejected_session_update_raises(run, fake_server_factory):
    async def script(s):
        await s.standard_open(reject_update={"type": "invalid_request_error", "code": "invalid_value",
                                             "message": "Only audio/pcm at 24000 Hz is supported for now."})

    async def main():
        server = await fake_server_factory(script)
        with pytest.raises(agione.RealtimeError) as info:
            await agione.connect(api_key="k", base_url=server.url)
        assert info.value.code == "invalid_value"
        await server.stop()

    run(main())


def test_quota_error_before_session(run, fake_server_factory):
    async def script(s):
        await s.send("error", error={"type": "insufficient_quota", "code": "insufficient_quota",
                                     "message": "Your balance is used up."})
        await s.ws.close(1008, "insufficient_quota")

    async def main():
        server = await fake_server_factory(script)
        with pytest.raises(agione.APIError) as info:
            await agione.connect(api_key="k", base_url=server.url)
        assert info.value.code == "insufficient_quota"
        await server.stop()

    run(main())


def test_handshake_403_is_authentication_error(run, fake_server_factory):
    async def main():
        server = await fake_server_factory(reject_status=403)
        with pytest.raises(agione.AuthenticationError):
            await agione.connect(api_key="wrong", base_url=server.url)
        await server.stop()

    run(main())


def test_send_after_close_raises(run, fake_server_factory):
    async def script(s):
        await s.standard_open()

    async def main():
        server, conn = await _open_and(fake_server_factory, script)
        await conn.close()
        with pytest.raises(agione.ConnectionClosed):
            await conn.commit_audio()
        await server.stop()

    run(main())


def test_unknown_session_field_rejected_before_sending(run, fake_server_factory):
    async def script(s):
        await s.standard_open()

    async def main():
        server, conn = await _open_and(fake_server_factory, script)
        with pytest.raises(ValueError):
            await conn.update_session({"reasoning": {"effort": "low"}})
        await conn.close()
        await server.stop()

    run(main())


def test_event_helpers():
    e = RealtimeEvent({"type": "conversation.item.input_audio_transcription.completed", "transcript": "几点了"})
    assert e.text == "几点了" and e.audio == b""
    assert RealtimeEvent({"type": "response.output_text.delta", "delta": "a"}).text == "a"
    assert RealtimeEvent({}).type == ""
