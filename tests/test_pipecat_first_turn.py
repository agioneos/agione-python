"""Offline tests (adapted from the pipecat-agione plugin): the first spoken turn is answered once without a kickoff LLMRunFrame.

The server events are replayed through the service's own receive loop, shaped
like the ones AGI One Realtime sends; nothing touches the network.
"""

import asyncio
import json

import pytest

pytest.importorskip("pipecat.services.openai.realtime")

from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.frame_processor import FrameDirection

from agione.pipecat import AGIOneRealtimeLLMService

DOWN = FrameDirection.DOWNSTREAM
UP = FrameDirection.UPSTREAM


class FakeSocket:
    def __init__(self, messages):
        self._messages = [json.dumps(m) for m in messages]

    def __aiter__(self):
        return self._gen()

    async def _gen(self):
        for m in self._messages:
            yield m


def _evt(n, type_, **body):
    return {"event_id": f"event_{n}", "type": type_, **body}


def _user_audio_turn(item_id, transcript):
    item = {
        "id": item_id,
        "object": "realtime.item",
        "type": "message",
        "status": "completed",
        "role": "user",
        "content": [{"type": "input_audio", "transcript": None}],
    }
    return [
        _evt(1, "input_audio_buffer.committed", previous_item_id=None, item_id=item_id),
        _evt(2, "conversation.item.added", previous_item_id=None, item=item),
        _evt(
            3,
            "conversation.item.input_audio_transcription.completed",
            item_id=item_id,
            content_index=0,
            transcript=transcript,
        ),
    ]


def _server_answer(resp_id, item_id, transcript):
    item = {
        "id": item_id,
        "object": "realtime.item",
        "type": "message",
        "status": "completed",
        "role": "assistant",
        "content": [{"type": "output_audio", "transcript": transcript}],
    }
    response = {
        "object": "realtime.response",
        "id": resp_id,
        "status": "completed",
        "output": [item],
    }
    return [
        _evt(4, "response.created", response={**response, "status": "in_progress", "output": []}),
        _evt(5, "conversation.item.added", previous_item_id=None, item={**item, "content": []}),
        _evt(6, "response.done", response=response),
    ]


@pytest.fixture
def svc(monkeypatch):
    s = AGIOneRealtimeLLMService(api_key="test")
    s.sent = []
    s.pushed = []

    async def ws_send(message):
        s.sent.append(message)

    async def push_frame(frame, direction=DOWN):
        s.pushed.append(frame)

    async def noop(*args, **kwargs):
        return None

    monkeypatch.setattr(s, "_ws_send", ws_send)
    monkeypatch.setattr(s, "push_frame", push_frame)
    for name in ("start_processing_metrics", "start_ttfb_metrics", "stop_processing_metrics",
                 "stop_ttfb_metrics", "start_llm_usage_metrics", "_call_event_handler"):
        monkeypatch.setattr(s, name, noop)
    s._api_session_ready = True
    return s


def replay(s, messages):
    s._websocket = FakeSocket(messages)
    asyncio.run(s._receive_task_handler())


def sent_types(s):
    return [m["type"] for m in s.sent]


def sent_texts(s):
    return [
        c.get("text")
        for m in s.sent
        if m["type"] == "conversation.item.create"
        for c in m["item"].get("content", [])
    ]


def test_first_spoken_turn_is_not_answered_twice(svc):
    replay(svc, _user_audio_turn("item_u1", "记住，我的名字叫小明。")
           + _server_answer("resp_1", "item_a1", "好的，小明。"))

    # What the user aggregator pushes after the turn: the transcript, plus the
    # server's answer the assistant aggregator already recorded.
    ctx = LLMContext()
    ctx.add_message({"role": "assistant", "content": "好的，小明。"})
    ctx.add_message({"role": "user", "content": "记住， 我的名字叫小明。"})
    asyncio.run(svc._handle_context(ctx, DOWN))

    assert "response.create" not in sent_types(svc)
    assert "conversation.item.create" not in sent_types(svc)
    assert sent_types(svc) == ["session.update"]
    assert svc._context is ctx
    assert svc._llm_needs_conversation_setup is False


def test_later_turns_still_do_not_create_responses(svc):
    replay(svc, _user_audio_turn("item_u1", "你好") + _server_answer("resp_1", "item_a1", "你好！"))
    ctx = LLMContext([{"role": "user", "content": "你好"}])
    asyncio.run(svc._handle_context(ctx, DOWN))
    svc.sent.clear()

    ctx.add_message({"role": "assistant", "content": "你好！"})
    ctx.add_message({"role": "user", "content": "今天天气怎么样"})
    asyncio.run(svc._handle_context(ctx, DOWN))
    assert svc.sent == []


def test_seeded_history_is_sent_but_spoken_turn_is_not(svc):
    replay(svc, _user_audio_turn("item_u1", "我叫什么？"))
    ctx = LLMContext([
        {"role": "system", "content": "Be brief."},
        {"role": "user", "content": "My name is Ada."},
        {"role": "assistant", "content": "Nice to meet you, Ada."},
        {"role": "user", "content": "我叫什么？"},
    ])
    asyncio.run(svc._handle_context(ctx, DOWN))

    assert "response.create" not in sent_types(svc)
    texts = " ".join(t or "" for t in sent_texts(svc))
    assert "My name is Ada." in texts
    assert "我叫什么" not in texts


def test_kickoff_before_anyone_speaks_still_answers(svc):
    # The documented LLMRunFrame kickoff: nothing on the server yet, so the
    # first context sets up the conversation and asks for a response.
    ctx = LLMContext([{"role": "user", "content": "Say hello."}])
    asyncio.run(svc._handle_context(ctx, DOWN))
    assert sent_types(svc) == ["conversation.item.create", "session.update", "response.create"]
    assert sent_texts(svc) == ["Say hello."]


def test_kickoff_items_do_not_count_as_server_turns(svc):
    ctx = LLMContext([{"role": "user", "content": "Say hello."}])
    asyncio.run(svc._handle_context(ctx, DOWN))
    item_id = svc.sent[0]["item"]["id"]
    replay(svc, [_evt(1, "conversation.item.added", previous_item_id=None, item={
        "id": item_id, "type": "message", "role": "user",
        "content": [{"type": "input_text", "text": "Say hello."}],
    })])
    assert svc._agione_server_started_conversation is False


def test_tool_result_on_first_context_upstream_gets_a_response(svc):
    replay(svc, _user_audio_turn("item_u1", "几点了"))
    svc._results_awaiting_response = True
    ctx = LLMContext([{"role": "user", "content": "几点了"}])
    asyncio.run(svc._handle_context(ctx, UP))
    assert sent_types(svc)[-1] == "response.create"


def test_reconnect_forgets_previous_conversation(svc, monkeypatch):
    replay(svc, _user_audio_turn("item_u1", "你好"))
    assert svc._agione_server_started_conversation is True

    async def fake_parent_connect(self):
        return None

    monkeypatch.setattr(
        AGIOneRealtimeLLMService.__mro__[1], "_connect", fake_parent_connect
    )
    asyncio.run(svc._connect())
    assert svc._agione_server_started_conversation is False
    assert svc._agione_server_user_text == []
