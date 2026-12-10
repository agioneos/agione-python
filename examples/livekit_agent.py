"""LiveKit Agents worker using AGI One Realtime.

    pip install "agione[livekit]"
    export AGIONE_API_KEY=sk-agione-... LIVEKIT_URL=... LIVEKIT_API_KEY=... LIVEKIT_API_SECRET=...
    python livekit_agent.py dev
"""

import os

from livekit import agents
from livekit.agents import Agent, AgentSession

from agione.livekit import realtime_model


async def entrypoint(ctx: agents.JobContext):
    await ctx.connect()
    session = AgentSession(llm=realtime_model(os.environ.get("AGIONE_MODEL", "pro"), language="zh"))
    await session.start(room=ctx.room, agent=Agent(instructions="你是一个简洁、友好的中文语音助手。"))
    await session.generate_reply(instructions="用一句话跟用户打招呼。")


if __name__ == "__main__":
    agents.cli.run_app(agents.WorkerOptions(entrypoint_fnc=entrypoint))
