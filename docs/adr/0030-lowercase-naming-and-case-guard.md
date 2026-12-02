# ADR-030: Lowercase naming and case guard

- **Status:** Accepted
- **Date:** 2026-12-02
- **Source:** v2 design ADR-030 (owner decision 8, v2 numbering); kept in v3
- **Amends:** [ADR-008](0008-vault-tree-and-idempotent-scaffold.md)

## Context

The owner wants lowercase agent-created names. On a case-insensitive Windows filesystem, `mkdir -p personal` silently succeeds on an existing `Personal/` folder.

## Decision

- Slug regex for agents and projects: `^[a-z][a-z0-9-]{1,31}$`. A leading `_` is reserved for system folders (`project/_patterns`).
- The validator reads the real directory entry name from `os.scandir`, not the path it opened.
- Agent-created file and folder names are normalised to lowercase kebab-case. Human note names are not constrained.
- `setup-vault.sh` has a case guard: if an entry differs only in case from a target, it stops and prints a two-step rename hint (`Personal` to `personal.tmp` to `personal`).
- Exempt names, because third-party tools fix them: `AGENTS.md`, `SKILL.md`. The v2 Hermes exemptions (`SOUL.md`, `MEMORY.md`, `USER.md`) are dropped in v3.

## Consequences

- An earlier TitleCase scaffold must be renamed by hand before setup runs (RAID R25).

## Alternatives considered

- None recorded in the source.
