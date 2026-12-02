import json

import httpx
import pytest
from pipecat.frames.frames import ErrorFrame, TTSAudioRawFrame

from voice_agent.tts import SpeachesTTSService


def make_tts(handler, sample_rate: int = 24000) -> SpeachesTTSService:
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    tts = SpeachesTTSService(
        base_url="http://speaches:8000/v1/",
        model="speaches-ai/Kokoro-82M-v1.0-ONNX",
        voice="af_heart",
        sample_rate=sample_rate,
        client=client,
    )
    tts._sample_rate = sample_rate  # normally set from the StartFrame
    return tts


async def collect(tts: SpeachesTTSService, text: str = "hello"):
    return [f async for f in tts.run_tts(text, "ctx-1") if f is not None]


async def test_request_body_and_pcm_frames() -> None:
    seen: dict = {}
    pcm = bytes(range(256)) * 8  # 2048 bytes

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, content=pcm, headers={"content-type": "audio/pcm"})

    frames = await collect(make_tts(handler))

    assert seen["url"] == "http://speaches:8000/v1/audio/speech"
    assert seen["body"] == {
        "model": "speaches-ai/Kokoro-82M-v1.0-ONNX",
        "voice": "af_heart",
        "input": "hello",
        "response_format": "pcm",
        "sample_rate": 24000,
    }
    assert all(isinstance(f, TTSAudioRawFrame) for f in frames)
    assert b"".join(f.audio for f in frames) == pcm
    assert {(f.sample_rate, f.num_channels, f.context_id) for f in frames} == {(24000, 1, "ctx-1")}


async def test_odd_chunk_boundaries_never_split_a_sample() -> None:
    pcm = bytes(range(200))

    class OddChunks(httpx.AsyncByteStream):
        async def __aiter__(self):
            for i in range(0, len(pcm), 7):  # odd-sized chunks
                yield pcm[i : i + 7]

    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, stream=OddChunks())

    tts = make_tts(handler)
    frames = await collect(tts)
    assert all(len(f.audio) % 2 == 0 for f in frames)
    assert b"".join(f.audio for f in frames) == pcm


async def test_http_error_yields_error_frame_and_no_audio() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"detail": "Model 'x' not found"})

    frames = await collect(make_tts(handler))
    assert len(frames) == 1 and isinstance(frames[0], ErrorFrame)
    assert "404" in frames[0].error and "not found" in frames[0].error


async def test_connection_error_yields_error_frame() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    frames = await collect(make_tts(handler))
    assert len(frames) == 1 and isinstance(frames[0], ErrorFrame)


@pytest.mark.parametrize("rate", [16000, 24000])
async def test_sample_rate_follows_pipeline(rate: int) -> None:
    bodies: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        return httpx.Response(200, content=b"\x00\x01" * 10)

    frames = await collect(make_tts(handler, sample_rate=rate))
    assert bodies[0]["sample_rate"] == rate and frames[0].sample_rate == rate
