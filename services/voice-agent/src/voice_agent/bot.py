"""The Pipecat pipeline: SmallWebRTC in -> VAD/STT -> Ollama (tools) -> TTS -> out."""

from __future__ import annotations

from functools import lru_cache

from loguru import logger
from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.frames.frames import LLMRunFrame
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.runner.types import RunnerArguments
from pipecat.runner.utils import create_transport
from pipecat.services.ollama.llm import OLLamaLLMService
from pipecat.services.openai.stt import OpenAISTTService
from pipecat.transports.base_transport import TransportParams
from pipecat.turns.user_start import TranscriptionUserTurnStartStrategy, VADUserTurnStartStrategy
from pipecat.turns.user_turn_strategies import UserTurnStrategies
from pipecat.workers.runner import WorkerRunner

from voice_agent.config import Settings
from voice_agent.tools import build_tools
from voice_agent.tts import SpeachesTTSService
from voice_agent.vault import Vault

SYSTEM_PROMPT = (
    "You are a thinking partner for one person, talking with them by voice. "
    "Be concise: usually one to three short sentences. Everything you say is spoken aloud, "
    "so never use markdown, bullet points, headings, code blocks, emoji or URLs; write "
    "plain sentences. Ask a short clarifying question when it helps. "
    "You can search, read and list the user's notes, and add to a notes inbox; use those "
    "tools when the user refers to their notes or asks you to save something, and do not "
    "invent note contents. After a tool call, summarise the result briefly. "
    "If a tool returns an error, say so plainly."
)

SAMPLE_RATE_IN = 16000
SAMPLE_RATE_OUT = 24000  # Kokoro's native rate; TTS requests the same rate from Speaches


@lru_cache
def get_settings() -> Settings:
    return Settings()


async def bot(runner_args: RunnerArguments) -> None:
    settings = get_settings()
    transport = await create_transport(
        runner_args,
        {"webrtc": lambda: TransportParams(audio_in_enabled=True, audio_out_enabled=True)},
    )

    stt = OpenAISTTService(
        api_key="speaches",  # Speaches ignores the key unless API_KEY is set
        base_url=settings.speaches_base_url,
        settings=OpenAISTTService.Settings(model=settings.stt_model),
    )
    llm = OLLamaLLMService(
        base_url=settings.ollama_openai_url,
        settings=OLLamaLLMService.Settings(
            model=settings.ollama_model, system_instruction=SYSTEM_PROMPT
        ),
    )
    tts = SpeachesTTSService(
        base_url=settings.speaches_base_url,
        model=settings.tts_model,
        voice=settings.tts_voice,
        sample_rate=SAMPLE_RATE_OUT,
    )

    vault = Vault(settings.vault_dir, settings.vault_write_subdir, settings.vault_read_only)
    context = LLMContext(tools=build_tools(vault))
    user_agg, assistant_agg = LLMContextAggregatorPair(
        context,
        user_params=LLMUserAggregatorParams(
            vad_analyzer=SileroVADAnalyzer(),
            # Barge-in: speech (or a transcript) while the bot talks interrupts it.
            user_turn_strategies=UserTurnStrategies(
                start=[
                    VADUserTurnStartStrategy(enable_interruptions=True),
                    TranscriptionUserTurnStartStrategy(enable_interruptions=True),
                ]
            ),
        ),
    )

    pipeline = Pipeline(
        [transport.input(), stt, user_agg, llm, tts, transport.output(), assistant_agg]
    )
    worker = PipelineWorker(
        pipeline,
        params=PipelineParams(
            audio_in_sample_rate=SAMPLE_RATE_IN, audio_out_sample_rate=SAMPLE_RATE_OUT
        ),
    )

    @transport.event_handler("on_client_connected")
    async def on_connected(_transport: object, _client: object) -> None:
        logger.info("Client connected")
        context.add_message({"role": "user", "content": "Say a one-sentence hello."})
        await worker.queue_frames([LLMRunFrame()])

    @transport.event_handler("on_client_disconnected")
    async def on_disconnected(_transport: object, _client: object) -> None:
        logger.info("Client disconnected")
        await worker.cancel()

    await WorkerRunner(handle_sigint=runner_args.handle_sigint).run(worker)
