"""Small Pipecat frame processors used by the voice pipeline."""

from __future__ import annotations

from collections.abc import Callable

from loguru import logger
from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    Frame,
    InterruptionFrame,
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    LLMTextFrame,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

from voice_agent.jobs import LullMonitor
from voice_agent.textclean import JOB_ID_RE, StreamCleaner


class TextCleaner(FrameProcessor):
    """Between the LLM and TTS: drop <think> blocks and [delivered:<id>] markers."""

    def __init__(
        self,
        on_delivered: Callable[[str], None],
        is_shown: Callable[[str], bool] | None = None,
        **kwargs: object,
    ) -> None:
        super().__init__(**kwargs)
        self._cleaner = StreamCleaner()
        self._on_delivered = on_delivered
        self._is_shown = is_shown or (lambda _job_id: True)

    def _report(self) -> None:
        ids, self._cleaner.delivered = self._cleaner.delivered, []
        for job_id in ids:
            # The marker is model output: only ids this session was shown count.
            if JOB_ID_RE.fullmatch(job_id) and self._is_shown(job_id):
                self._on_delivered(job_id)
            else:
                logger.warning(f"ignoring delivered marker for unknown id {job_id[:64]!r}")

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if isinstance(frame, LLMTextFrame) and direction == FrameDirection.DOWNSTREAM:
            frame.text = self._cleaner.feed(frame.text)
            self._report()
            if frame.text:
                await self.push_frame(frame, direction)
            return
        if isinstance(frame, LLMFullResponseEndFrame):
            tail = self._cleaner.flush()
            if tail:
                await self.push_frame(LLMTextFrame(tail), direction)
        elif isinstance(frame, LLMFullResponseStartFrame | InterruptionFrame):
            self._cleaner.reset()
        await self.push_frame(frame, direction)


class SpeechWatcher(FrameProcessor):
    """After the transport output: tells the lull monitor when the bot starts and stops."""

    def __init__(self, monitor: LullMonitor, **kwargs: object) -> None:
        super().__init__(**kwargs)
        self._monitor = monitor

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if direction == FrameDirection.DOWNSTREAM:
            if isinstance(frame, BotStartedSpeakingFrame):
                self._monitor.bot_started()
            elif isinstance(frame, BotStoppedSpeakingFrame):
                self._monitor.bot_stopped()
        await self.push_frame(frame, direction)
