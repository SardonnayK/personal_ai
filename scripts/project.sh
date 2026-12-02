#!/usr/bin/env bash
# Manage vault projects and the active project of each head. Idempotent.
# Usage: ./scripts/project.sh list | new <name> | show | use <hermes|dsh|voice> <name> | check
#   list   projects under $VAULT_PATH/Project (names starting with '_' are reserved, not listed)
#   new    scaffold Project/<name>/{README.md,_agents/hermes/memories,_agents/dsh}
#   show   print VOICE_/HERMES_/DSH_ACTIVE_PROJECT
#   use    set the head's active project in .env and print the follow-up command
#   check  re-validate all three variables (names valid, folders exist)
set -euo pipefail

# shellcheck source=lib/common.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib/common.sh"

usage() { sed -n '2,8p' "${BASH_SOURCE[0]}"; }

[ "$#" -ge 1 ] || { usage >&2; exit 2; }
CMD="$1"; shift

case "$CMD" in
  -h|--help|help) usage; exit 0 ;;
  list|new|show|use|check) ;;
  *) usage >&2; die "Unknown command: $CMD" ;;
esac

load_env

need_name() {
  validate_project_name "${1:-}" \
    || die "Invalid project name '${1:-}'. Use ^[A-Za-z0-9][A-Za-z0-9_.-]{0,62}\$ (no spaces; a leading '_' is reserved)."
}

# head_var <head>: env var name, service, setup script for a head.
head_var() {
  case "$1" in
    hermes) echo "HERMES_ACTIVE_PROJECT" ;;
    dsh)    echo "DSH_ACTIVE_PROJECT" ;;
    voice)  echo "VOICE_ACTIVE_PROJECT" ;;
    *) die "Unknown head '$1' (use hermes, dsh or voice)." ;;
  esac
}
head_service() { case "$1" in voice) echo "voice-agent" ;; *) echo "$1" ;; esac; }

case "$CMD" in
  list)
    require_vault
    if [ -d "$VAULT_PATH/Project" ]; then
      for d in "$VAULT_PATH"/Project/*/; do
        [ -d "$d" ] || continue
        n="$(basename "$d")"
        case "$n" in _*) continue ;; esac
        printf '%s\n' "$n"
      done
    fi
    ;;

  new)
    [ "$#" -eq 1 ] || die "Usage: project.sh new <name>"
    need_name "$1"
    require_vault
    [ -d "$VAULT_PATH/Project" ] || die "'$VAULT_PATH/Project' is missing. Run ./scripts/setup-vault.sh first."
    p="$VAULT_PATH/Project/$1"
    created=0
    for d in "$p" "$p/_agents/hermes/memories" "$p/_agents/dsh"; do
      [ -d "$d" ] && continue
      mkdir -p "$d" || die "Could not create '$d'."
      created=$((created + 1))
    done
    if [ ! -e "$p/README.md" ]; then
      printf '%s\n' "# $1" \
        "Project notes for $1. Agents with $1 as their active project can read and write here." \
        "_agents/hermes/memories holds Hermes' memory for this project; _agents/dsh holds DSH's notes." \
        "Put reusable cross-project patterns in Project/_Patterns/_Proposed instead." > "$p/README.md"
      created=$((created + 1))
    fi
    log "Project '$1': $created item(s) created."
    ;;

  show)
    printf 'VOICE_ACTIVE_PROJECT=%s\nHERMES_ACTIVE_PROJECT=%s\nDSH_ACTIVE_PROJECT=%s\n' \
      "${VOICE_ACTIVE_PROJECT:-}" "${HERMES_ACTIVE_PROJECT:-_none}" "${DSH_ACTIVE_PROJECT:-_none}"
    ;;

  use)
    [ "$#" -eq 2 ] || die "Usage: project.sh use <hermes|dsh|voice> <name>"
    var="$(head_var "$1")"; svc="$(head_service "$1")"; head="$1"
    need_name "$2"
    require_vault
    [ -d "$VAULT_PATH/Project/$2" ] || die "Project '$2' does not exist. Create it first: ./scripts/project.sh new $2"
    set_env "$var" "$2"
    log "Set $var=$2 in .env."
    if dc --profile '*' config --services 2>/dev/null | grep -qx "$svc"; then
      case "$head" in
        voice) log "Recreate the service to apply:  docker compose --profile voice up -d $svc" ;;
        *)     log "Recreate the service to apply:  docker compose --profile $head up -d $svc"
               log "Then configure the fresh per-project volume:  ./scripts/setup-$head.sh --configure" ;;
      esac
    else
      warn "Service '$svc' is not defined in docker-compose.yml yet; skipping the recreate. .env is updated and takes effect once the service exists."
    fi
    ;;

  check)
    require_vault
    bad=0
    for pair in "VOICE_ACTIVE_PROJECT:${VOICE_ACTIVE_PROJECT:-}:empty" \
                "HERMES_ACTIVE_PROJECT:${HERMES_ACTIVE_PROJECT:-_none}:none" \
                "DSH_ACTIVE_PROJECT:${DSH_ACTIVE_PROJECT:-_none}:none"; do
      var="${pair%%:*}"; rest="${pair#*:}"; val="${rest%:*}"; unset_ok="${rest##*:}"
      if { [ "$unset_ok" = empty ] && [ -z "$val" ]; } || { [ "$unset_ok" = none ] && [ "$val" = "_none" ]; }; then
        log "$var: ${val:-(empty)} ok"; continue
      fi
      if ! validate_project_name "$val"; then
        warn "$var='$val' is not a valid project name."; bad=1
      elif [ ! -d "$VAULT_PATH/Project/$val" ]; then
        warn "$var='$val': folder Project/$val does not exist."; bad=1
      else
        log "$var: $val ok"
      fi
    done
    [ "$bad" -eq 0 ] || die "Active-project check failed. Fix with: ./scripts/project.sh use <hermes|dsh|voice> <name>"
    ;;
esac
