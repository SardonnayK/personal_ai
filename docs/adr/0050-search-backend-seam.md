# ADR-050: Search backend seam; keyword now, embeddings later

- **Status:** Accepted
- **Date:** 2026-12-02
- **Source:** owner decision D4; `docs/contracts/agent-v1.md` section 5; `docs/contracts/vault-svc.openapi.yaml`

## Context

No embedding model is wanted now. Switching to meaning-based search later must be easy. v3 removed `nomic-embed-text` because, with one resident model, loading it would evict the chat model ([ADR-042](0042-gpu-one-resident-local-model.md)).

## Decision

- vault-svc search sits behind a backend interface selected by `SEARCH_BACKEND`, set to `keyword` now.
- An `embed` backend using `nomic-embed-text` is a documented, stubbed seam, not implemented.
- The `search_notes` request and response shapes never change between backends. The OpenAPI `SearchResult.backend` field reports which one answered.
- If `embed` is configured but unavailable, the service answers with `keyword` and reports it in `backend`.

## Consequences

- Turning on `embed` later needs a second model on an 8 GB GPU, so [ADR-042](0042-gpu-one-resident-local-model.md) (one resident model) must be revisited then.
- Nothing downstream (tools, prompts, workflows) changes when the backend does.

## Alternatives considered

- Build the embed backend now (not wanted for the prototype).
- Hard-code keyword search (makes the later switch costly).
