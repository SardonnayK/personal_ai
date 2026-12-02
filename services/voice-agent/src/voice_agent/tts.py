"""Streaming TTS against Speaches' OpenAI-compatible ``/v1/audio/speech`` (raw PCM).

Pipecat's ``OpenAITTSService`` rejects non-OpenAI voice names, so Kokoro voices such as
``af_heart`` need this small service instead.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator

import httpx
from loguru import logger
from pipecat.frames.frames import ErrorFrame, Frame, TTSAudioRawFrame
from pipecat.services.settings import TTSSettings
from pipecat.services.tts_service import TTSService
from pipecat.utils.types import assert_given

SAMPLE_WIDTH = 2  # pcm = signed 16-bit little-endian, mono


class SpeachesTTSService(TTSService):
    Settings = TTSSettings
    _settings: TTSSettings

    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        voice: str,
        sample_rate: int | None = None,
        client: httpx.AsyncClient | None = None,
        **kwargs: object,
    ) -> None:
        super().__init__(
            sample_rate=sample_rate,
            push_start_frame=True,
            push_stop_frames=True,
            settings=TTSSettings(model=model, voice=voice, language=None),
            **kwargs,
        )
        self._url = base_url.rstrip("/") + "/audio/speech"
        self._client = client or httpx.AsyncClient(timeout=httpx.Timeout(60.0, connect=5.0))

    def can_generate_metrics(self) -> bool:
        return True

    async def cleanup(self) -> None:
        await super().cleanup()
        await self._client.aclose()

    async def run_tts(self, text: str, context_id: str) -> AsyncGenerator[Frame | None, None]:
        body = {
            "model": assert_given(self._settings.model),
            "voice": assert_given(self._settings.voice),
            "input": text,
            "response_format": "pcm",
            # Ask Speaches for the pipeline's rate so no resampling mismatch is possible.
            "sample_rate": self.sample_rate,
        }
        try:
            async with self._client.stream("POST", self._url, json=body) as resp:
                if resp.status_code != 200:
                    detail = (await resp.aread()).decode(errors="replace")[:300]
                    logger.error(f"{self} Speaches TTS HTTP {resp.status_code}: {detail}")
                    yield ErrorFrame(error=f"TTS request failed ({resp.status_code}): {detail}")
                    return
                await self.start_tts_usage_metrics(text)
                pending = b""
                async for chunk in resp.aiter_bytes(self.chunk_size):
                    # Chunk boundaries can split a 16-bit sample; only emit whole samples.
                    pending += chunk
                    usable = len(pending) - (len(pending) % SAMPLE_WIDTH)
                    if usable:
                        await self.stop_ttfb_metrics()
                        yield TTSAudioRawFrame(
                            pending[:usable], self.sample_rate, 1, context_id=context_id
                        )
                        pending = pending[usable:]
        except httpx.HTTPError as exc:
            yield ErrorFrame(error=f"TTS request error: {exc!r}")
