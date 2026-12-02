#!/usr/bin/env bash
# Scaffold the lowercase vault tree. Idempotent.
# Only creates what is missing; never moves, renames, overwrites or deletes anything.
# Usage: ./scripts/setup-vault.sh
# Config (.env): VAULT_PATH (must already exist).
# Agent folders are seeded from config/agents-seed/<name>/{agent.md,index.md} only when
# that file is missing; memory.md, journal/ (and log/ for sol) are created empty.
set -euo pipefail

# shellcheck source=lib/common.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib/common.sh"

case "${1:-}" in
  -h|--help) sed -n '2,7p' "${BASH_SOURCE[0]}"; exit 0 ;;
  '') ;;
  *) die "Unknown argument: $1 (this script takes none)" ;;
esac

load_env
require_vault

SEED_DIR="$REPO_ROOT/config/agents-seed"
ORCHESTRATOR="sol"

# Case guard: a TitleCase tree from an earlier version must be renamed by hand first.
# Lists real directory entries, so it also works on case-insensitive filesystems.
case_guard() {
  local e name lower bad=0
  for e in "$VAULT_PATH"/*/; do
    [ -d "$e" ] || continue
    name="$(basename "$e")"
    lower="$(printf '%s' "$name" | tr '[:upper:]' '[:lower:]')"
    case "$lower" in
      personal|project|machine)
        if [ "$name" != "$lower" ]; then
          warn "Found '$name'; the vault now uses lowercase '$lower'."
          bad=1
        fi ;;
    esac
  done
  [ "$bad" -eq 0 ] || die "TitleCase folders found. Rename them to lowercase, then re-run (two steps on case-insensitive disks): mv Personal personal.tmp && mv personal.tmp personal (same for Project and Machine; also rename subfolders to lowercase, e.g. Inbox -> inbox)."
}

CREATED=0
ensure_dir() {
  [ -d "$1" ] && return 0
  mkdir -p "$1" || die "Could not create '$1'. Check permissions."
  log "Created folder: ${1#"$VAULT_PATH"/}"
  CREATED=$((CREATED + 1))
}
# ensure_file <path> <text...>: write only when absent.
ensure_file() {
  local f="$1"; shift
  [ -e "$f" ] && return 0
  printf '%s\n' "$@" > "$f" || die "Could not write '$f'."
  log "Created file: ${f#"$VAULT_PATH"/}"
  CREATED=$((CREATED + 1))
}
# ensure_seed <seed-file> <dest>: copy from the repo seed only when the destination is absent.
ensure_seed() {
  [ -e "$2" ] && return 0
  [ -f "$1" ] || die "Seed file '$1' is missing from the repo."
  cp "$1" "$2" || die "Could not write '$2'."
  log "Created file: ${2#"$VAULT_PATH"/}"
  CREATED=$((CREATED + 1))
}

scaffold() {
  local v="$VAULT_PATH" d a n
  for d in personal/inbox personal/daily personal/meetings personal/retros \
           project/_patterns machine/shared machine/agents; do
    ensure_dir "$v/$d"
  done

  ensure_file "$v/personal/readme.md" \
    "# personal" \
    "Your own notes: inbox, daily notes, meetings, retros." \
    "Agents add new notes in inbox/ and append to daily/ notes. They change one of your existing notes only when your own request names it; anything else becomes a suggestion note in inbox/."
  ensure_file "$v/project/readme.md" \
    "# project" \
    "One folder per project, created with scripts/project.sh new <name> (lowercase-kebab name)." \
    "_patterns/ holds reusable patterns with no client or personal specifics."
  ensure_file "$v/project/_patterns/readme.md" \
    "# _patterns" \
    "Reusable patterns shared by all projects. Keep them generic: no client or personal details."
  ensure_file "$v/machine/readme.md" \
    "# machine" \
    "Agent-owned notes: shared/ and agents/<name>/. Each agent folder holds agent.md (owner-edited), index.md, memory.md and journal/." \
    "Agents never write agent.md or memory.md."
  ensure_file "$v/machine/shared/index.md" \
    "# shared" \
    "Notes every agent reads. user.md is written only by the nightly consolidate step."
  ensure_file "$v/machine/shared/user.md" \
    "# user" \
    "What the agents know about the owner. Maintained by the nightly consolidate step; do not edit by hand."

  # Agent folders: one per seed.
  for a in "$SEED_DIR"/*/; do
    [ -d "$a" ] || continue
    n="$(basename "$a")"
    validate_slug "$n" || die "Seed folder '$n' is not a valid slug (^[a-z][a-z0-9-]{1,31}\$)."
    ensure_dir "$v/machine/agents/$n"
    ensure_seed "$a/agent.md" "$v/machine/agents/$n/agent.md"
    ensure_seed "$a/index.md" "$v/machine/agents/$n/index.md"
    ensure_file "$v/machine/agents/$n/memory.md" \
      "# memory: $n" \
      "Long-term memory. Written only by the nightly consolidate step."
    ensure_dir "$v/machine/agents/$n/journal"
    if [ "$n" = "$ORCHESTRATOR" ]; then
      ensure_dir "$v/machine/agents/$n/log"
    fi
  done
}

case_guard
scaffold
log "Vault scaffold complete: $CREATED item(s) created."
