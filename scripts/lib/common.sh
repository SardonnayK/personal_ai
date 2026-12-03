#!/usr/bin/env bash
# Shared helpers for scripts/setup-*.sh. Source it; do not execute it.
# Works in bash on Linux, macOS, WSL2 and Git Bash.

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

log()  { printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*"; }
warn() { printf '[%s] WARN: %s\n' "$(date +%H:%M:%S)" "$*" >&2; }
die()  { printf '[%s] ERROR: %s\n' "$(date +%H:%M:%S)" "$*" >&2; exit 1; }

# Load .env (CRLF-safe) into the environment without overriding values the
# caller already exported.
load_env() {
  local f="$REPO_ROOT/.env" line key val
  [ -f "$f" ] || die ".env not found. Run: cp .env.example .env  and set VAULT_PATH."
  while IFS= read -r line || [ -n "$line" ]; do
    line="${line%$'\r'}"
    case "$line" in ''|'#'*) continue ;; esac
    key="${line%%=*}"; val="${line#*=}"
    [[ "$key" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || continue
    if [ -z "${!key+x}" ]; then export "$key=$val"; fi
  done < "$f"
}

require_cmd() { command -v "$1" >/dev/null 2>&1 || die "'$1' is required but not installed."; }

# Run docker compose from the repo root regardless of caller cwd.
dc() { (cd "$REPO_ROOT" && docker compose "$@"); }

require_vault() {
  [ -n "${VAULT_PATH:-}" ] || die "VAULT_PATH is empty in .env. Set it to your Obsidian vault directory."
  [ -d "$VAULT_PATH" ] || die "VAULT_PATH '$VAULT_PATH' does not exist on this host. Create or point it at your Obsidian vault (this repo never creates one)."
}

# wait_healthy <service> [timeout_seconds]
wait_healthy() {
  local svc="$1" timeout="${2:-120}" cid status waited=0
  while :; do
    cid="$(dc ps -q "$svc" 2>/dev/null || true)"
    if [ -z "$cid" ]; then
      die "Service '$svc' is not running. Start it with: docker compose up -d $svc"
    fi
    status="$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "$cid")"
    case "$status" in
      healthy) return 0 ;;
      none)    die "Service '$svc' has no healthcheck defined." ;;
      unhealthy) die "Service '$svc' is unhealthy. Inspect: docker compose logs $svc" ;;
    esac
    [ "$waited" -lt "$timeout" ] || die "Timed out after ${timeout}s waiting for '$svc' to be healthy (status: $status)."
    sleep 3; waited=$((waited + 3))
  done
}

# Escape a value for use as the sed replacement in set_env (\ & and the | delimiter).
_sed_escape() { printf '%s' "$1" | sed -e 's/[\\&|]/\\&/g'; }

# set_env <KEY> <VALUE>: write KEY=VALUE to .env, overwriting any existing value
# (appends when absent). Also exports it for this run.
set_env() {
  local key="$1" val="$2" f="${ENV_FILE:-$REPO_ROOT/.env}"
  if grep -qE "^${key}=" "$f"; then
    sed -i "s|^${key}=.*|${key}=$(_sed_escape "$val")|" "$f"
  else
    printf '\n%s=%s\n' "$key" "$val" >> "$f"
  fi
  chmod 600 "$f" 2>/dev/null || true   # .env holds secrets; ignore failure (NTFS mounts cannot do it)
  export "$key=$val"
}

# set_env_if_empty <KEY> <VALUE>: write to .env only if KEY is absent or empty.
# Never overwrites a non-empty value (returns 1 then). Also exports it for this run.
set_env_if_empty() {
  local key="$1" val="$2" cur f="${ENV_FILE:-$REPO_ROOT/.env}"
  cur="$(grep -E "^${key}=" "$f" | tail -n1 | cut -d= -f2- | tr -d '\r' || true)"
  [ -z "$cur" ] || return 1
  set_env "$key" "$val"
}

# validate_slug <name>: returns 0 if valid. Lowercase kebab only, 2-32 chars, no spaces.
# Used for agent and project names; a leading '_' is reserved for system folders (project/_patterns).
validate_slug() {
  [[ "${1:-}" =~ ^[a-z][a-z0-9-]{1,31}$ ]]
}
