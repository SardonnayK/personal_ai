# syntax=docker/dockerfile:1

# ---- builder: resolves deps from the lockfile into a self-contained venv ------------
FROM python:3.12-slim-bookworm AS builder
COPY --from=ghcr.io/astral-sh/uv:0.13.12 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv
WORKDIR /app
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable
# Load the VAD / turn-detection ONNX models once at build time so the runtime image
# needs no internet (Pipecat 1.17.0 ships both inside its wheel; this proves they load).
RUN /opt/venv/bin/python -c "\
from pipecat.audio.vad.silero import SileroVADAnalyzer; \
from pipecat.audio.turn.smart_turn.local_smart_turn_v3 import LocalSmartTurnAnalyzerV3; \
SileroVADAnalyzer(); LocalSmartTurnAnalyzerV3()"

# ---- runtime: no compilers, no uv, non-root -------------------------------------------
FROM python:3.12-slim-bookworm
RUN useradd --system --uid 10001 --create-home --shell /usr/sbin/nologin app
COPY --from=builder /opt/venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    VOICE_PORT=7860
USER app
WORKDIR /home/app
EXPOSE 7860
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD ["python", "-c", "import os,urllib.request as u; u.urlopen(f'http://127.0.0.1:{os.environ[\"VOICE_PORT\"]}/health', timeout=4)"]
CMD ["python", "-m", "voice_agent"]
