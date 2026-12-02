# ADR-042: GPU: one resident local model

- **Status:** Amended by [ADR-052](0052-prototype-scope-deferrals.md)
- **Date:** 2026-12-02
- **Source:** v3 design ADR-042 (Proposed; model choice by WP0); owner decision D9
- **Amends:** [ADR-001](0001-ollama-tuning.md)

## Context

The 8 GB GPU holds Speaches (about 1.4 GB) plus one LLM. Two models would need 9 to 10 GB, and a cold load takes 3 to 10 seconds, which is fatal for voice. Ollama reloads a model when `num_ctx` or `keep_alive` differ between clients, and n8n's Ollama node may send 2048 by default.

## Decision

- One local tag, `LOCAL_MODEL`, serves every local role. `OLLAMA_MAX_LOADED_MODELS=1`. No embedding model.
- Parity: every client uses `num_ctx` 8192 and keep-alive 30m. Every n8n Ollama node sets both explicitly. `doctor.sh` checks that `ollama ps` shows one model at context 8192.
- `OLLAMA_NUM_PARALLEL=1` by default. WP0b-target decides whether 2 fits (likely only with a 4B model).
- A `model_hint: auto` subagent goes to the cloud while voice is live, so voice is unaffected. A `local` subagent queues voice requests FIFO behind at most one in-flight generation (about 2 to 8 seconds worst case, an estimate).
- `LOCAL_MODEL` is `hermes3:8b`, `qwen3:8b` or `qwen3:4b`, chosen by the WP0 measurements.

## Consequences

- Amended by D9 ([ADR-052](0052-prototype-scope-deferrals.md)): WP0b-target, the voice latency test, is run by the owner on the target machine tomorrow. It gates only the final `.env` values.
- VRAM fit is an estimate until measured (RAID R7, R37, U13).

## Alternatives considered

- A small voice model plus an 8B model for n8n (VRAM, cold loads).
- `NUM_PARALLEL=2` with an 8B model (does not fit reliably).
