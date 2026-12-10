"""Two-turn voice conversation from WAV files (PCM16, mono, 24 kHz).

    export AGIONE_API_KEY=sk-agione-...
    python voice_conversation.py turn1.wav turn2.wav --model core

Each WAV is streamed at real-time speed, followed by silence so the service
detects the end of the turn by itself. The replies are saved as reply_N.wav and
the time from the end of speech to the first reply audio is printed.
"""

from __future__ import annotations

import argparse
import asyncio
import time

import agione
from agione import audio


async def speak(rt: agione.RealtimeConnection, pcm: bytes) -> float:
    """Stream ``pcm`` like a microphone; return the time the last chunk was sent."""
    for chunk in audio.chunks(pcm, ms=20):
        await rt.append_audio(chunk)
        await asyncio.sleep(0.02)
    return time.perf_counter()


async def keep_silent(rt: agione.RealtimeConnection, stop: asyncio.Event) -> None:
    while not stop.is_set():
        await rt.append_audio(audio.silence(20))
        await asyncio.sleep(0.02)


async def main(files: list[str], model: str, voice: str) -> None:
    async with agione.connect(model=model, voice=voice, language="zh",
                              instructions="你是一个简洁、友好的中文语音助手，每次回答一两句话。") as rt:
        for n, path in enumerate(files, 1):
            spoke_at = await speak(rt, audio.read_wav(path))
            stop = asyncio.Event()
            mic = asyncio.create_task(keep_silent(rt, stop))
            reply, first_audio, heard, text = b"", None, "", ""
            async for event in rt:
                if event.type == "conversation.item.input_audio_transcription.completed":
                    heard = event.text
                elif event.type == "response.output_audio.delta":
                    first_audio = first_audio or time.perf_counter()
                    reply += event.audio
                elif event.type == "response.output_audio_transcript.delta":
                    text += event.text
                elif event.type == "response.done":
                    break
                elif event.type == "error":
                    print("error:", event.get("error"))
            stop.set()
            await mic
            audio.write_wav(f"reply_{n}.wav", reply)
            latency = (first_audio - spoke_at) * 1000 if first_audio else float("nan")
            print(f"turn {n}: heard={heard!r} reply={text!r} first_audio_ms={latency:.0f}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+")
    ap.add_argument("--model", default="pro")
    ap.add_argument("--voice", default="mei")
    a = ap.parse_args()
    asyncio.run(main(a.files, a.model, a.voice))
