#!/usr/bin/env bash
# Manage vault projects. Idempotent.
# Usage: ./scripts/project.sh list | new <name>
#   list   projects under $VAULT_PATH/project (names starting with '_' are reserved, not listed)
#   new    scaffold project/<name>/readme.md; <name> is lowercase-kebab ^[a-z][a-z0-9-]{1,31}$
set -euo pipefail

# shellcheck source=lib/common.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib/common.sh"

usage() { sed -n '2,5p' "${BASH_SOURCE[0]}"; }

[ "$#" -ge 1 ] || { usage >&2; exit 2; }
CMD="$1"; shift

case "$CMD" in
  -h|--help|help) usage; exit 0 ;;
  list|new) ;;
  *) usage >&2; die "Unknown command: $CMD" ;;
esac

load_env

case "$CMD" in
  list)
    require_vault
    if [ -d "$VAULT_PATH/project" ]; then
      for d in "$VAULT_PATH"/project/*/; do
        [ -d "$d" ] || continue
        n="$(basename "$d")"
        case "$n" in _*) continue ;; esac
        printf '%s\n' "$n"
      done
    fi
    ;;

  new)
    [ "$#" -eq 1 ] || die "Usage: project.sh new <name>"
    validate_slug "$1" \
      || die "Invalid project name '$1'. Use lowercase kebab-case: ^[a-z][a-z0-9-]{1,31}\$ (no uppercase, spaces, '_' or '.')."
    require_vault
    [ -d "$VAULT_PATH/project" ] || die "'$VAULT_PATH/project' is missing. Run ./scripts/setup-vault.sh first."
    p="$VAULT_PATH/project/$1"
    created=0
    if [ ! -d "$p" ]; then
      mkdir -p "$p" || die "Could not create '$p'."
      created=$((created + 1))
    fi
    if [ ! -e "$p/readme.md" ]; then
      printf '%s\n' "# $1" \
        "Project notes for $1." \
        "Put reusable cross-project patterns in project/_patterns instead, with no client specifics." > "$p/readme.md"
      created=$((created + 1))
    fi
    log "Project '$1': $created item(s) created."
    ;;
esac
