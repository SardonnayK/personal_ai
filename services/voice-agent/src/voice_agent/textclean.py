"""Streaming filter for LLM text on its way to TTS.

Removes ``<think>...</think>`` blocks (qwen3) and ``[delivered:<job_id>]`` markers, even when
they arrive split across chunks, and reports the marker ids.
"""

from __future__ import annotations

import re

_OPENERS = ("<think>", "[delivered:")
_OPEN = re.compile(r"<think>|\[delivered:")
_MARKER = re.compile(r"\[delivered:\s*([^\]\s]{1,64})\s*\]")
# Voice jobs are j-<8 hex>; n8n-started ones are j-<execution id>.
JOB_ID_RE = re.compile(r"j-(?:[0-9a-f]{8}|[0-9]{1,12})")
_CLOSE = "</think>"
_MAX_MARKER = 90


def strip_think(text: str) -> str:
    """Whole-string helper: drop think blocks (including an unterminated trailing one)."""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)
    return re.sub(r"<think>.*\Z", "", text, flags=re.DOTALL)


class StreamCleaner:
    def __init__(self) -> None:
        self._buf = ""
        self._in_think = False
        self.delivered: list[str] = []

    def reset(self) -> None:
        self._buf = ""
        self._in_think = False

    def feed(self, chunk: str) -> str:
        self._buf += chunk
        out: list[str] = []
        while True:
            if self._in_think:
                i = self._buf.find(_CLOSE)
                if i < 0:
                    self._buf = self._buf[-(len(_CLOSE) - 1) :]
                    break
                self._buf = self._buf[i + len(_CLOSE) :]
                self._in_think = False
                continue
            m = _OPEN.search(self._buf)
            if m is None:
                keep = self._partial_opener_len()
                cut = len(self._buf) - keep
                out.append(self._buf[:cut])
                self._buf = self._buf[cut:]
                break
            out.append(self._buf[: m.start()])
            self._buf = self._buf[m.start() :]
            if self._buf.startswith("<think>"):
                self._in_think = True
                self._buf = self._buf[len("<think>") :]
                continue
            marker = _MARKER.match(self._buf)
            if marker:
                self.delivered.append(marker.group(1))
                self._buf = self._buf[marker.end() :]
                continue
            if len(self._buf) > _MAX_MARKER:  # not a marker after all: emit the bracket
                out.append(self._buf[0])
                self._buf = self._buf[1:]
                continue
            break  # possibly an unfinished marker: wait for more text
        return "".join(out)

    def flush(self) -> str:
        """End of one LLM response: release held text (unless inside a think block)."""
        held = self._in_think or self._buf.startswith("[delivered:")  # half a marker: never spoken
        rest = "" if held else self._buf
        self.reset()
        return rest

    def _partial_opener_len(self) -> int:
        for k in range(min(len(self._buf), max(map(len, _OPENERS)) - 1), 0, -1):
            tail = self._buf[-k:]
            if any(o.startswith(tail) for o in _OPENERS):
                return k
        return 0
