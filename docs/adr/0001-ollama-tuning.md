# ADR-001: Ollama tuning for an 8 GB GPU

- **Status:** Amended by [ADR-042](0042-gpu-one-resident-local-model.md)
- **Date:** 2026-12-02
- **Source:** v1 design ADR-001; v2 and v3 ADR deltas

## Context

The target GPU has 8 GB of VRAM, shared with speech-to-text and text-to-speech. Ollama defaults to a 4k context, and the OpenAI-compatible endpoint cannot set the context length per request.

## Decision

- Image `ollama/ollama:0.40.19`, model `hermes3:8b` at Q4_0.
- `OLLAMA_CONTEXT_LENGTH=8192`, `OLLAMA_FLASH_ATTENTION=1`, `OLLAMA_KV_CACHE_TYPE=q8_0`, `OLLAMA_NUM_PARALLEL=1`, `OLLAMA_KEEP_ALIVE=30m`, `OLLAMA_NO_CLOUD=1`.
- The vault mount is removed from the Ollama container. Ollama never reads notes.

Later changes:
- v2: `OLLAMA_MAX_LOADED_MODELS` goes from 2 to 1, because the embedding model is unused.
- v3: no embed model, `num_ctx` and `keep_alive` parity across clients, and the model tag becomes `LOCAL_MODEL` (see ADR-042).

## Consequences

- About 5.2 to 5.5 GiB for Ollama.
- Requests are serialised through one slot.
- The Hermes agent could not use this model (it needs at least 64k context). Hermes is now dropped ([ADR-046](0046-hermes-and-dsh-dropped-n8n-chat-page-is-web-head.md)).

## Alternatives considered

- fp16 KV cache (+0.5 GiB).
- 16k context (too much VRAM).
- Parallel slots (doubles the KV cache).
