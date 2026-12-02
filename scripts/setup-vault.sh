#!/usr/bin/env bash
# Phase A: scaffold the vault zones and verify that Private stays hidden. Idempotent.
# Only creates missing folders and READMEs; never moves, renames or deletes anything.
# Usage: ./scripts/setup-vault.sh [--probe]
#   (no flag)  scaffold, create config/private-mask/, write PRIVATE_LOCAL_SOURCE, run the probe
#   --probe    run only the Private alias-bypass probe (needs the scaffold to exist)
# Config (.env): VAULT_PATH, VAULT_PRIVATE_DIR (default Personal/Private, or "Private"),
#                PRIVATE_VISIBLE_TO_LOCAL (default false).
set -euo pipefail

# shellcheck source=lib/common.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib/common.sh"

PROBE_ONLY=0
for a in "$@"; do
  case "$a" in
    --probe) PROBE_ONLY=1 ;;
    -h|--help) sed -n '2,8p' "${BASH_SOURCE[0]}"; exit 0 ;;
    *) die "Unknown argument: $a (supported: --probe)" ;;
  esac
done

require_cmd docker
load_env
require_vault

PRIVATE_DIR="${VAULT_PRIVATE_DIR:-Personal/Private}"
PRIVATE_DIR="${PRIVATE_DIR%/}"
VISIBLE="${PRIVATE_VISIBLE_TO_LOCAL:-false}"
MASK_DIR="$REPO_ROOT/config/private-mask"
PROBE_IMAGE="alpine/socat:1.8.0.3"   # pinned; already used by n8n-proxy, has a shell

case "$PRIVATE_DIR" in
  Personal/Private|Private) ;;
  *) [[ "$PRIVATE_DIR" =~ ^[A-Za-z0-9_.\ -]+(/[A-Za-z0-9_.\ -]+)?$ && "$PRIVATE_DIR" != *..* ]] \
       || die "VAULT_PRIVATE_DIR '$PRIVATE_DIR' must be a relative path of at most two plain components (default Personal/Private, or Private)." ;;
esac
case "$VISIBLE" in true|false) ;; *) die "PRIVATE_VISIBLE_TO_LOCAL must be 'true' or 'false' (got '$VISIBLE')." ;; esac

CREATED=0
ensure_dir() {
  [ -d "$1" ] && return 0
  mkdir -p "$1" || die "Could not create '$1'. Check permissions."
  log "Created folder: ${1#"$VAULT_PATH"/}"
  CREATED=$((CREATED + 1))
}
# ensure_readme <path> <text...>: write only when absent.
ensure_readme() {
  local f="$1"; shift
  [ -e "$f" ] && return 0
  printf '%s\n' "$@" > "$f" || die "Could not write '$f'."
  log "Created README: ${f#"$VAULT_PATH"/}"
  CREATED=$((CREATED + 1))
}

scaffold() {
  local v="$VAULT_PATH" d
  for d in Personal/Inbox Personal/Daily Personal/Meetings Personal/Retros "$PRIVATE_DIR" \
           Machine/Agents/hermes Machine/Agents/dsh Machine/Agents/voice Machine/Agents/n8n \
           Machine/Learnings Machine/Scripts Project/_Patterns/_Proposed; do
    ensure_dir "$v/$d"
  done

  ensure_readme "$v/Personal/README.md" \
    "# Personal" \
    "Your own notes: inbox, daily notes, meetings, retros. Private (hidden from the agents) lives under it unless VAULT_PRIVATE_DIR=Private." \
    "Agents never rewrite, rename, move or delete notes here." \
    "Agents may add new notes in Inbox/, and the voice agent may append under a '## Agent additions' heading at the end of a note." \
    "To add to an existing note, an agent writes a new Inbox note titled 'Addition to [[<target>]]' for you to merge."
  ensure_readme "$v/Machine/README.md" \
    "# Machine" \
    "Shared agent notes: Agents/<agent>/, Learnings/, Scripts/. Agents read and write here freely." \
    "Keep it generic: nothing project-specific belongs here, because every project's agents can read it." \
    "Project-specific notes go in Project/<name>/."
  ensure_readme "$v/Project/README.md" \
    "# Project" \
    "One folder per project, created with scripts/project.sh new <name>. Agents get read/write only on the active project." \
    "_Patterns/ holds reusable patterns; agents may read it but never edit it." \
    "Names starting with '_' are reserved. Create projects only with project.sh."
  ensure_readme "$v/Project/_Patterns/README.md" \
    "# _Patterns" \
    "Reusable, human-approved patterns shared by all projects. Read-only for every agent." \
    "Agents propose new patterns by creating a note in _Proposed/; they never edit this folder directly." \
    "You review each proposal and move the good ones here yourself."
  ensure_readme "$v/Project/_Patterns/_Proposed/README.md" \
    "# _Proposed" \
    "Pattern proposals written by agents. Agents may create new notes here." \
    "The voice agent can create but not read or list this folder; reviewing it is your job." \
    "Approve a proposal by moving it up into _Patterns/; delete the rest."

  # Mask source: an empty directory overmounted on Private (kept empty, gitignored).
  if [ ! -d "$MASK_DIR" ]; then
    mkdir -p "$MASK_DIR" || die "Could not create '$MASK_DIR'."
    log "Created folder: config/private-mask"
    CREATED=$((CREATED + 1))
  fi

  # Derived: where voice-agent and dsh mount Private from (the mask unless the toggle is on).
  if [ "$VISIBLE" = true ]; then
    set_env PRIVATE_LOCAL_SOURCE "$VAULT_PATH/$PRIVATE_DIR"
    log "PRIVATE_VISIBLE_TO_LOCAL=true: PRIVATE_LOCAL_SOURCE points at the real Private (read-only for local heads)."
  else
    set_env PRIVATE_LOCAL_SOURCE ""
    log "PRIVATE_VISIBLE_TO_LOCAL=false: PRIVATE_LOCAL_SOURCE empty (Private is masked)."
  fi
}

remediation() {
  local winp="$VAULT_PATH/Personal"
  # Windows form of the path: wslpath, else a plain /mnt/<drive>/ rewrite (wslpath can fail on fresh dirs).
  if [[ "$winp" == /mnt/?/* ]]; then
    winp="$(wslpath -w "$winp" 2>/dev/null || true)"
    if [ -z "$winp" ]; then
      winp="${VAULT_PATH}/Personal"
      winp="$(printf '%s' "$winp" | sed -e 's|^/mnt/\(.\)/|\U\1:/|' -e 's|/|\\|g')"
    fi
  fi
  cat >&2 <<TXT
Private can be reached through an alias that the mask mount does not cover.
Fix ONE of the following, then re-run: ./scripts/setup-vault.sh --probe
  (1) Make the folder case-sensitive (Windows; the folder must be EMPTY when you enable it, so do this on a
      new vault before it holds notes, or enable it on a new empty folder and move the notes in):
        fsutil.exe file setCaseSensitiveInfo "$winp" enable
  (2) Strip or disable 8.3 short names on that folder (admin), e.g.
        fsutil.exe 8dot3name strip /s /v "$winp"
  (3) Switch to option D: move Private to the vault top level and set VAULT_PRIVATE_DIR=Private in .env.
TXT
}

# Probe: put a secret file in the real Private, mount Personal + the empty mask the way the
# agents do, and try to read it through every alias. Any hit is a FAIL (fail closed).
probe() {
  local parent base short rand token pdir ctl host_private host_ctl out
  parent="$(dirname "$PRIVATE_DIR")"; base="$(basename "$PRIVATE_DIR")"
  if [ "$parent" = "." ]; then
    log "Probe: VAULT_PRIVATE_DIR=$PRIVATE_DIR is top-level; no mounted folder contains it (safe by construction). Nothing to probe."
    return 0
  fi
  [ -d "$VAULT_PATH/$PRIVATE_DIR" ] && [ -d "$MASK_DIR" ] \
    || die "Scaffold missing ('$PRIVATE_DIR' or config/private-mask). Run ./scripts/setup-vault.sh first."

  rand="$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')"
  token="probe-secret-$rand"
  pdir=".probe-$rand.md"; ctl=".probe-ctl-$rand.md"
  host_private="$VAULT_PATH/$PRIVATE_DIR/$pdir"; host_ctl="$VAULT_PATH/$parent/$ctl"
  # shellcheck disable=SC2064
  trap "rm -f '$host_private' '$host_ctl'" EXIT
  printf '%s\n' "$token" > "$host_private" || die "Cannot write probe file '$host_private'."
  printf '%s\n' "$token" > "$host_ctl" || die "Cannot write control file '$host_ctl'."

  short="$(printf '%s' "$base" | tr -cd 'A-Za-z0-9' | cut -c1-6 | tr '[:lower:]' '[:upper:]')"
  log "Probing aliases of $PRIVATE_DIR through a container (image $PROBE_IMAGE)..."
  out="$(MSYS_NO_PATHCONV=1 docker run --rm --entrypoint sh \
    --mount "type=bind,source=$VAULT_PATH/$parent,target=/vault/$parent,readonly" \
    --mount "type=bind,source=$MASK_DIR,target=/vault/$PRIVATE_DIR,readonly" \
    "$PROBE_IMAGE" -c '
      parent="$1"; base="$2"; short="$3"; pdir="$4"; ctl="$5"; token="$6"
      if [ "$(cat "/vault/$parent/$ctl" 2>/dev/null)" = "$token" ]; then echo "CONTROL ok"; else echo "CONTROL missing"; fi
      lower="$(printf "%s" "$base" | tr "[:upper:]" "[:lower:]")"
      upper="$(printf "%s" "$base" | tr "[:lower:]" "[:upper:]")"
      for alias in "$base" "$lower" "$upper" "$short~1" "$short~2"; do
        got="$(cat "/vault/$parent/$alias/$pdir" 2>/dev/null || true)"
        if [ "$got" = "$token" ]; then echo "LEAK $parent/$alias"; else echo "hidden $parent/$alias"; fi
      done
    ' probe "$parent" "$base" "$short" "$pdir" "$ctl" "$token")" \
    || die "Probe container failed to run (is Docker up and $PROBE_IMAGE pullable?). Failing closed."

  printf '%s\n' "$out" | sed 's/^/  /'
  if ! grep -q '^CONTROL ok$' <<<"$out"; then
    die "Probe inconclusive: the container could not read its control file, so a pass would mean nothing. Failing closed."
  fi
  if grep -q '^LEAK ' <<<"$out"; then
    warn "PROBE FAILED: Private contents were readable via: $(grep '^LEAK ' <<<"$out" | cut -d' ' -f2 | paste -sd, -)"
    remediation
    return 1
  fi
  log "Probe passed: no alias reaches Private."
}

if [ "$PROBE_ONLY" = 0 ]; then
  scaffold
  log "Vault scaffold complete: $CREATED item(s) created."
fi
probe || die "Probe failed. Setup stops here (fail closed): the agents must not be started until it passes."
