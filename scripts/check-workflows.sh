#!/usr/bin/env bash
# Static checks on n8n/workflows/*.json (needs jq; no stack required). Exit 1 on any failure.
#   1. Each agent node's tool sub-nodes equal the tool-profiles.json set for its profile
#      (agent node name contains orchestrator, reader or writer).
#   2. Tool nodes fix their identity headers on the canvas: no $fromAI in any header.
#   3. run-subagent's Route switch has the 4 routes plus a fallback output.
#   4. Every Ollama node has numCtx 8192, keepAlive 30m, think false and temperature 0.
#   5. Every webhook has header auth; every file has a top-level id.
#   6. The chat trigger uses n8n user auth and an allowedOrigins list (no basic auth, no wildcard).
#   7. No $fromAI in any tool url or method.
#   8. Every run-subagent tool node sends X-Job and X-Session.
#   9. "Nudge voice" does not follow redirects.
set -euo pipefail

# shellcheck source=lib/common.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib/common.sh"
require_cmd jq

PROFILES="$REPO_ROOT/config/tool-profiles.json"
fails=0
fail() { printf 'FAIL: %s\n' "$*" >&2; fails=$((fails + 1)); }
ok() { printf 'ok:   %s\n' "$*"; }
# verify <ok message> <fail message> <command...>: run quietly, report either way.
verify() { local okmsg="$1" failmsg="$2"; shift 2; if "$@" >/dev/null; then ok "$okmsg"; else fail "$failmsg"; fi; }

shopt -s nullglob
files=("$REPO_ROOT"/n8n/workflows/*.json)
[ "${#files[@]}" -gt 0 ] || die "No workflows in n8n/workflows/*.json"

for f in "${files[@]}"; do
  base="$(basename "$f")"
  jq -e '.id | type == "string" and length > 0' "$f" >/dev/null || fail "$base: no top-level id"

  # 1. tool sets per agent node
  while IFS= read -r agent; do
    case "$agent" in
      *orchestrator*) profile=orchestrator ;;
      *reader*) profile=reader ;;
      *writer*) profile=writer ;;
      *) fail "$base: agent node '$agent' does not name its profile (orchestrator, reader or writer)"; continue ;;
    esac
    have="$(jq -r --arg a "$agent" '[.connections | to_entries[] | select(.value.ai_tool != null)
              | select(any(.value.ai_tool[][]; .node == $a)) | .key] | sort | join(",")' "$f")"
    want="$(jq -r --arg p "$profile" '[.[$p][].name] | sort | join(",")' "$PROFILES")"
    if [ "$have" = "$want" ]; then ok "$base: '$agent' tools = $profile profile ($want)"
    else fail "$base: '$agent' has tools [$have], profile '$profile' wants [$want]"; fi
  done < <(jq -r '.nodes[] | select(.type == "@n8n/n8n-nodes-langchain.agent") | .name' "$f")

  # 2. no model-controlled identity headers
  bad="$(jq -r '.nodes[] | select(.type | test("httpRequestTool|toolWorkflow"))
        | select([.parameters.headerParameters.parameters[]?.value] | any(tostring | contains("$fromAI")))
        | .name' "$f")"
  verify "$base: no tool header uses \$fromAI" "$base: \$fromAI in headers of: $bad" test -z "$bad"

  # 7. no model-controlled url or method
  bad="$(jq -r '.nodes[] | select(.type | test("httpRequestTool|toolWorkflow|httpRequest"))
        | select([.parameters.url, .parameters.method] | any(. != null and (tostring | contains("$fromAI"))))
        | .name' "$f")"
  verify "$base: no \$fromAI in any url or method" "$base: \$fromAI in url or method of: $bad" test -z "$bad"

  # 6. chat trigger: n8n user auth, explicit origins
  while IFS= read -r n; do
    # shellcheck disable=SC2016  # $n is a jq variable
    verify "$base: chat trigger '$n' uses n8nUserAuth with allowedOrigins" \
      "$base: chat trigger '$n' needs authentication n8nUserAuth and options.allowedOrigins (no *)" \
      jq -e --arg n "$n" '.nodes[] | select(.name == $n) | .parameters.authentication == "n8nUserAuth"
        and ((.parameters.options.allowedOrigins // "*") | (. != "*" and length > 0))' "$f"
  done < <(jq -r '.nodes[] | select(.type == "@n8n/n8n-nodes-langchain.chatTrigger") | .name' "$f")

  # 4. Ollama nodes
  while IFS= read -r n; do
    if jq -e --arg n "$n" '.nodes[] | select(.name == $n) | .parameters.options
         | .numCtx == 8192 and .keepAlive == "30m" and .think == false and .temperature == 0' "$f" >/dev/null; then
      ok "$base: Ollama node '$n' numCtx 8192, keepAlive 30m, think false, temperature 0"
    else fail "$base: Ollama node '$n' must have numCtx 8192, keepAlive \"30m\", think false, temperature 0"; fi
  done < <(jq -r '.nodes[] | select(.type == "@n8n/n8n-nodes-langchain.lmChatOllama") | .name' "$f")

  # 5. webhooks need auth
  while IFS= read -r n; do
    # shellcheck disable=SC2016  # $n is a jq variable
    verify "$base: webhook '$n' uses header auth" "$base: webhook '$n' has no header auth" \
      jq -e --arg n "$n" '.nodes[] | select(.name == $n) | .parameters.authentication == "headerAuth"' "$f"
  done < <(jq -r '.nodes[] | select(.type == "n8n-nodes-base.webhook") | .name' "$f")
done

# 3. Route switch
rs="$REPO_ROOT/n8n/workflows/run-subagent.json"
if [ -f "$rs" ]; then
  got="$(jq -r '[.nodes[] | select(.name == "Route") | .parameters.rules.values[].conditions.conditions[0].rightValue] | join(",")' "$rs")"
  want="reader:local,reader:cloud,writer:local,writer:cloud"
  verify "run-subagent: Route has the 4 routes" "run-subagent: Route routes are [$got], want [$want]" test "$got" = "$want"
  verify "run-subagent: Route has a fallback output" "run-subagent: Route has no fallback output" \
    jq -e '.nodes[] | select(.name == "Route") | .parameters.options.fallbackOutput == "extra"' "$rs"
  # 8. identity headers on every tool node
  while IFS= read -r n; do
    # shellcheck disable=SC2016  # $n is a jq variable
    verify "run-subagent: tool '$n' sends X-Job and X-Session" "run-subagent: tool '$n' lacks X-Job or X-Session" \
      jq -e --arg n "$n" '.nodes[] | select(.name == $n) | [.parameters.headerParameters.parameters[]?.name]
        | (index("X-Job") != null) and (index("X-Session") != null)' "$rs"
  done < <(jq -r '.nodes[] | select(.type == "n8n-nodes-base.httpRequestTool") | .name' "$rs")
  # 9. the nudge must not follow redirects
  verify "run-subagent: Nudge voice does not follow redirects" "run-subagent: Nudge voice must set options.redirect.redirect.followRedirects false" \
    jq -e '.nodes[] | select(.name == "Nudge voice") | .parameters.options.redirect.redirect.followRedirects == false' "$rs"
  verify "run-subagent: Route fallback is wired" "run-subagent: Route fallback output is not wired" \
    jq -e '.connections.Route.main | length == 5 and (.[4] | length) > 0' "$rs"
else
  fail "run-subagent.json is missing"
fi

[ "$fails" -eq 0 ] || die "$fails check(s) failed."
log "All workflow checks passed."
