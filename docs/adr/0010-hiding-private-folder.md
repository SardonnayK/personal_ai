# ADR-010: Hiding the Private folder

- **Status:** Superseded by [ADR-027](0027-one-knowledge-base-for-all-heads.md)
- **Date:** 2026-12-02
- **Source:** v1 design ADR-010; v2 ADR delta

## Context

An earlier owner decision (v1 decision 9) was that `Personal/Private` stays hidden from agents. With bind mounts on a Windows share, an empty read-only overmount may be bypassed through case variants (`Personal/private`) or 8.3 short names (`PRIVAT~1`).

## Decision

An empty read-only overmount of `Personal/Private`, plus a mandatory fail-closed alias probe run by `setup-vault.sh --probe` and `doctor.sh`. `VAULT_PRIVATE_DIR` allowed a top-level `Private/` instead (recommended).

## Consequences

- Setup could require an `fsutil` step with Windows admin rights.
- Superseded: the owner dropped the hidden Private folder because agents may see everything ([ADR-027](0027-one-knowledge-base-for-all-heads.md)). The mask and probe are removed.

## Alternatives considered

- Mount each Personal subfolder individually (brittle).
- A tmpfs mask (writable, confusing).
