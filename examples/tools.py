"""Function calling: the SDK runs the handler and asks for the follow-up answer.

    python tools.py
"""

import asyncio

import agione


async def get_weather(city: str) -> dict:
    return {"city": city, "condition": "sunny", "temp_c": 21}


weather = agione.Tool(
    name="get_weather",
    description="Current weather for a city.",
    parameters={"type": "object", "properties": {"city": {"type": "string"}}, "required": ["city"]},
    handler=get_weather,
)


async def main() -> None:
    async with agione.connect(tools=[weather], output_modalities=["text"]) as rt:
        await rt.send_text("What's the weather in Paris?")
        answers = 0
        async for event in rt:
            if event.type == "response.output_text.delta":
                print(event.text, end="", flush=True)
            elif event.type == "response.done":
                answers += 1
                # first response = the tool call, second = the spoken/text answer
                if not any(i.get("type") == "function_call" for i in event["response"].get("output") or []):
                    break
        print()


asyncio.run(main())
