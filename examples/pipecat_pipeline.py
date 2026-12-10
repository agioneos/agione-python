"""Pipecat pipeline with AGI One Realtime (local microphone and speakers).

    pip install "agione[pipecat]" "pipecat-ai[local]"
    AGIONE_API_KEY=sk-agione-... python pipecat_pipeline.py

No kickoff LLMRunFrame is needed: the service answers the first spoken
sentence exactly once.
"""

import asyncio

from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.runner import PipelineRunner
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import LLMContextAggregatorPair
from pipecat.transports.local.audio import LocalAudioTransport, LocalAudioTransportParams

from agione.pipecat import AGIOneRealtimeLLMService


async def main():
    transport = LocalAudioTransport(LocalAudioTransportParams(
        audio_in_enabled=True, audio_out_enabled=True, audio_in_sample_rate=24000, audio_out_sample_rate=24000))
    speech = AGIOneRealtimeLLMService(
        model="pro",
        settings=AGIOneRealtimeLLMService.Settings(system_instruction="你是一个简洁、友好的中文语音助手。"),
    )
    context = LLMContext()
    aggregators = LLMContextAggregatorPair(context)
    pipeline = Pipeline([transport.input(), aggregators.user(), speech, transport.output(), aggregators.assistant()])
    worker = PipelineWorker(pipeline, params=PipelineParams(audio_in_sample_rate=24000, audio_out_sample_rate=24000))
    await PipelineRunner().run(worker)


if __name__ == "__main__":
    asyncio.run(main())
