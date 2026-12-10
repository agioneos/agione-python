# AGI One Python SDK

The official Python SDK for **AGI One Realtime**, a low-latency speech-to-speech
voice API. One package covers every way of connecting:

| You want to…                                   | Use                                   | Install                       |
|------------------------------------------------|---------------------------------------|-------------------------------|
| Talk to the API directly from Python (asyncio) | `agione.connect()`                    | `pip install agione`          |
| Let a browser or mobile app connect safely     | `agione.create_client_secret()`       | `pip install agione`          |
| Build a LiveKit Agents voice agent             | `agione.livekit.realtime_model()`     | `pip install "agione[livekit]"` |
| Build a Pipecat pipeline                       | `agione.pipecat.AGIOneRealtimeLLMService` | `pip install "agione[pipecat]"` |

AGI One Realtime speaks the OpenAI Realtime protocol, so everything you know
about that protocol (event names, session fields, tools) applies.

Requires Python 3.10+ (the Pipecat extra needs 3.11+).

## Get an API key

Create a key in the console at <https://realtime.agioneos.com/console> and
export it:

```bash
export AGIONE_API_KEY="sk-agione-..."
```

Every function also accepts `api_key=...`.

## Models

| Preset            | Model name               | Choose it for                                  |
|-------------------|--------------------------|------------------------------------------------|
| `"pro"` (default) | `agione-realtime-1-pro`  | The most lifelike voice                        |
| `"core"`          | `agione-realtime-1-core` | Balanced; each reply is two or three sentences |
| `"go"`            | `agione-realtime-1-go`   | The lowest cost                                |

Pass the preset, an `agione.Model` or the full model name anywhere a `model` is
accepted. Earlier names still work and are billed as the new model: `"standard"`
and `agione-realtime-1` map to Pro, `"fast"` and `agione-realtime-1-fast` to
Core, `agione-realtime-1-lite` to Go. Prices are on the
[pricing page](https://realtime.agioneos.com/pricing).

The SDK uses the `mei` voice (Mandarin, female) by default. List all voices
with `agione.list_voices()` and pick one with `voice="..."`.

## Quick start: realtime voice client

Audio in and out is raw **PCM16, mono, 24 kHz**.

```python
import asyncio
import agione
from agione import audio

async def main():
    async with agione.connect(model="core", instructions="You are a friendly assistant.") as rt:
        # Stream microphone audio (here: a WAV file) in 20 ms chunks.
        for chunk in audio.chunks(audio.read_wav("question.wav")):
            await rt.append_audio(chunk)
        await rt.append_audio(audio.silence(800))  # let turn detection notice the pause

        reply = b""
        async for event in rt:
            if event.type == "response.output_audio.delta":
                reply += event.audio                 # play it, or collect it
            elif event.type == "response.output_audio_transcript.delta":
                print(event.text, end="", flush=True)
            elif event.type == "response.done":
                break
        audio.write_wav("answer.wav", reply)

asyncio.run(main())
```

The service detects the end of each user turn by itself (semantic turn
detection) and stops talking when the user interrupts.

### Useful calls

| Call | What it does |
|------|--------------|
| `await rt.append_audio(pcm)` | Send microphone audio |
| `await rt.send_text("Hi", respond=True)` | Add a text message and ask for a reply |
| `await rt.create_response()` | Ask for a reply now |
| `await rt.interrupt(played_ms=None)` | Cancel the current reply; with `played_ms`, also trim it to what the user actually heard |
| `await rt.commit_audio()` | End the user turn manually (when `turn_detection=None`) |
| `await rt.update_session(instructions="...")` | Change settings mid-session |
| `await rt.send(event_dict)` | Send any raw protocol event |
| `event = await rt.recv()` / `async for event in rt` | Read server events |

`connect()` options: `model`, `instructions`, `voice`, `language` (lock
recognition, e.g. `"zh"` or `"en"`), `tools`, `tool_handlers`,
`on_tool_call`, `turn_detection` (`None` to turn it off), `output_modalities`
(`["audio"]` or `["text"]`), `session` (raw session fields), and
`safety_identifier` (a stable anonymous id for your end user).

### Tools (function calling)

Give a handler and the SDK runs it, sends the result back and asks for the
follow-up answer automatically:

```python
async def get_weather(city: str):
    return {"city": city, "condition": "sunny", "temp_c": 21}

weather = agione.Tool(
    name="get_weather",
    description="Current weather for a city.",
    parameters={"type": "object", "properties": {"city": {"type": "string"}}, "required": ["city"]},
    handler=get_weather,
)

async with agione.connect(tools=[weather]) as rt:
    ...
```

Handlers may be sync or async. Exceptions are reported to the model as an
error result instead of crashing your session. Tools without a handler are
left to you: watch `response.done` and call `rt.send_tool_output(call_id, output)`.

### Errors

| Exception | When |
|-----------|------|
| `agione.AuthenticationError` | Key missing, wrong or revoked |
| `agione.RealtimeError` | The server rejected the session or a request (`.code`, e.g. `invalid_value`, `insufficient_quota`) |
| `agione.APIError` | Other HTTP / service errors (`.status`, `.code`) |
| `agione.ConnectionClosed` | The connection ended |

Fields the service does not accept (for example `reasoning` or
`temperature`) are rejected locally with a clear `ValueError`.

## Browsers and mobile apps: client secrets

Never ship your API key in a client. Mint a short-lived secret on your server
and hand it to the client, which connects with it exactly like with a key:

```python
# your backend (e.g. a FastAPI route)
secret = agione.create_client_secret(
    model="core",
    instructions="You are a helpful assistant.",
    expires_in=600,                    # seconds
    safety_identifier="user-7f3a",     # your anonymous end-user id
)
return {"client_secret": secret.value, "expires_at": secret.expires_at}
```

The session settings are baked into the secret. Async code can use
`await agione.acreate_client_secret(...)`.

## LiveKit Agents

```bash
pip install "agione[livekit]"
```

```python
from livekit import agents
from livekit.agents import Agent, AgentSession
from agione.livekit import realtime_model

async def entrypoint(ctx: agents.JobContext):
    await ctx.connect()
    session = AgentSession(llm=realtime_model("core", language="zh"))
    await session.start(room=ctx.room, agent=Agent(instructions="You are a friendly assistant."))
    await session.generate_reply(instructions="Greet the user in one sentence.")

agents.cli.run_app(agents.WorkerOptions(entrypoint_fnc=entrypoint))
```

`realtime_model()` returns LiveKit's own `openai.realtime.RealtimeModel`, set
up with the AGI One endpoint, model, key and voice. Options the service
rejects (`reasoning`, `temperature`) are dropped with a warning; every other
`RealtimeModel` option passes through.

## Pipecat

```bash
pip install "agione[pipecat]"
```

```python
from agione.pipecat import AGIOneRealtimeLLMService

speech = AGIOneRealtimeLLMService(model="pro")    # reads AGIONE_API_KEY
# use it like OpenAIRealtimeLLMService in your pipeline
```

It behaves like Pipecat's `OpenAIRealtimeLLMService`, with AGI One defaults,
plus a fix for a common pitfall: when a pipeline starts without a kickoff
`LLMRunFrame`, Pipecat would send the user's first spoken sentence again and
the assistant would answer it twice. This service answers it once.

## Other helpers

```python
agione.list_voices(language="zh")   # {"data": [{"id": "mei", ...}, ...]}
agione.get_usage()                  # balance and recent usage (long-lived key only)
```

`agione.audio` has small helpers for the 24 kHz PCM16 format: `read_wav`,
`write_wav`, `chunks`, `silence`, `duration_ms`, `peak`.

## Configuration

| Environment variable | Meaning |
|----------------------|---------|
| `AGIONE_API_KEY`     | API key (or client secret) used when `api_key` is not passed |
| `AGIONE_BASE_URL`    | Override the API base URL (default `https://realtime.agioneos.com/v1`) |

## Examples

See [`examples/`](examples): a two-turn voice conversation from WAV files,
tool calling, a client-secret endpoint, a LiveKit worker and a Pipecat
pipeline.

## Development

```bash
pip install -e ".[test,livekit,pipecat]"
pytest
```

Tests run offline (a fake server on 127.0.0.1); the LiveKit and Pipecat tests
are skipped when those extras are not installed.

## License

MIT
