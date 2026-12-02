# ADR-004: Cap aiortc DTLS at 1.2

- **Status:** Accepted
- **Date:** 2026-12-02 (recorded in the v1 design; the date of the fix itself is not in the sources)
- **Source:** v1 design ADR-004; `services/voice-agent/README.md` (regression note); `services/voice-agent/src/voice_agent/dtls.py`

## Context

`cryptography` 51 bundles OpenSSL 4.1, which offers DTLS 1.3 with a post-quantum key share. The ClientHello is about 1650 bytes. aiortc 1.17 reads its DTLS output with `bio_read(1500)` and splits the datagram, so the handshake hangs: ICE completes, DTLS stays in `connecting`, and the peer connection times out. Upstream issue: aiortc#1525. A fix is proposed in aiortc#1524.

## Decision

`voice_agent.dtls` caps aiortc's DTLS contexts at 1.2 at startup (largest flight about 780 bytes). `tests/test_dtls.py` runs a real handshake and fails if the cap stops working or any flight exceeds 1500 bytes.

## Consequences

- Browsers all speak DTLS 1.2. Media is still DTLS-SRTP.
- Remove the cap once aiortc ships #1524 and `pyproject.toml` requires that release.

## Alternatives considered

- Pin an older `cryptography` (security debt).
- Patch aiortc.
