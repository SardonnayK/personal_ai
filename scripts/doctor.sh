#!/usr/bin/env bash
# Health and security checks for the running stack. Prints PASS, WARN or FAIL per check;
# exits 1 when any check FAILs (WARN does not fail). Safe to run any time; changes nothing.
# Usage: ./scripts/doctor.sh      (run after ./scripts/setup.sh, with the stack up)
# Checks: vault-svc validate; only vault-svc mounts the vault; one model at context 8192;
#         VRAM headroom; no/wrong token is refused on every endpoint; n8n has no egress;
#         published ports bind loopback; ollama and speaches unreachable from the host;
#         TZ agrees; tokens are long and distinct.
set -uo pipefail

# shellcheck source=lib/common.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib/common.sh"

case "${1:-}" in
  -h|--help) sed -n '2,8p' "${BASH_SOURCE[0]}"; exit 0 ;;
  '') ;;
  *) die "Unknown argument: $1 (this script takes none)" ;;
esac

require_cmd docker
require_cmd curl
load_env

npass=0; nwarn=0; nfail=0
pass() { npass=$((npass + 1)); printf 'PASS  %s\n' "$*"; }
warn_() { nwarn=$((nwarn + 1)); printf 'WARN  %s\n' "$*"; }
fail() { nfail=$((nfail + 1)); printf 'FAIL  %s\n' "$*"; }

HOST="${BIND_ADDR:-127.0.0.1}"
[ "$HOST" = "0.0.0.0" ] && HOST="127.0.0.1"
N8N="http://${HOST}:${N8N_PORT:-5678}"
VOICE="http://${HOST}:${VOICE_AGENT_PORT:-7860}"

code() { curl -s -o /dev/null -w '%{http_code}' --max-time 10 "$@" 2>/dev/null || true; }
dcp() { dc --profile voice --profile automation "$@"; }
cid() { dcp ps -q "$1" 2>/dev/null | head -n1; }

for s in vault-svc ollama n8n voice-agent; do
  [ -n "$(cid "$s")" ] || { printf 'FAIL  %s is not running. Start the stack: ./scripts/setup.sh\n' "$s"; exit 1; }
done

# 1. vault-svc validate
if out="$(dcp exec -T vault-svc python -m vault_svc validate 2>&1)"; then
  pass "vault-svc validate: $(printf '%s' "$out" | grep 'valid agent')"
else
  fail "vault-svc validate failed: $(printf '%s' "$out" | tr '\n' ' ')"
fi

# 2. Only vault-svc mounts the vault or a zone (any destination at or under /vault, /srv/vault or a zone name)
bad=""
vs="$(cid vault-svc)"
for c in $(dcp ps -q); do
  [ "$c" = "$vs" ] && continue
  name="$(docker inspect -f '{{.Name}}' "$c")"
  while read -r dest; do
    [ -n "$dest" ] || continue
    case "$dest" in
      /vault|/vault/*|/srv/vault|/srv/vault/*|/personal|/personal/*|/project|/project/*|/machine|/machine/*) bad="$bad ${name#/}:$dest" ;;
    esac
  done < <(docker inspect -f '{{range .Mounts}}{{println .Destination}}{{end}}' "$c")
  if [ -n "${VAULT_PATH:-}" ] && docker inspect -f '{{range .Mounts}}{{println .Source}}{{end}}' "$c" | grep -qF "${VAULT_PATH#/mnt/}"; then
    bad="$bad ${name#/}:(source under VAULT_PATH)"
  fi
done
zones="$(docker inspect -f '{{range .Mounts}}{{println .Destination}}{{end}}' "$vs" | grep -c '^/srv/vault/')"
if [ -n "$bad" ]; then fail "vault or zone mounted outside vault-svc:$bad"
elif [ "$zones" -ne 3 ]; then fail "vault-svc has $zones zone mounts (expected 3)"
else pass "only vault-svc mounts the vault (3 zones; no other container has a vault or zone mount)"; fi

# 3. ollama ps: one model, context 8192
ps_out="$(dcp exec -T ollama ollama ps 2>&1 | tr -d '\r')"
nmodels="$(printf '%s\n' "$ps_out" | tail -n +2 | grep -c .)"
if [ "$nmodels" -eq 0 ]; then
  warn_ "ollama ps shows no loaded model (it loads on first use; ask the voice agent or chat page something, then re-run)"
elif [ "$nmodels" -gt 1 ]; then
  fail "ollama ps shows $nmodels models loaded (expected 1): $(printf '%s\n' "$ps_out" | tail -n +2 | awk '{print $1}' | tr '\n' ' ')"
else
  # fixed-width table: cut the CONTEXT column by the header's column offsets (PROCESSOR has spaces)
  ctx="$(printf '%s\n' "$ps_out" | awk 'NR==1{c=index($0,"CONTEXT"); n=index($0,"RUNNER"); if(!n) n=index($0,"UNTIL")}
    NR==2&&c&&n{v=substr($0,c,n-c); gsub(/ /,"",v); print v}')"
  mdl="$(printf '%s\n' "$ps_out" | tail -n +2 | awk '{print $1}')"
  if [ "$ctx" = "8192" ]; then pass "ollama ps: one model ($mdl), context 8192"
  else fail "ollama ps: $mdl context is '${ctx:-unknown}' (expected 8192). Full output: $(printf '%s' "$ps_out" | tr '\n' '|')"; fi
fi

# 4. VRAM headroom (host nvidia-smi; meaningful with the model and Speaches loaded)
if command -v nvidia-smi >/dev/null 2>&1; then
  free="$(nvidia-smi --query-gpu=memory.free --format=csv,noheader,nounits 2>/dev/null | head -n1 | tr -d ' ')"
  if [[ "$free" =~ ^[0-9]+$ ]]; then
    sp_loaded="$(dcp exec -T speaches curl -fsS http://localhost:8000/api/ps 2>/dev/null | tr -d '[:space:]')"
    if [ "$free" -lt 500 ]; then
      warn_ "VRAM free is ${free} MiB (< 500). Expect slowdowns or reloads when the model and Speaches both stay resident (speaches loaded: ${sp_loaded:-unknown})"
    else
      pass "VRAM free ${free} MiB (>= 500 MiB headroom; ollama models loaded: $nmodels)"
    fi
  else
    warn_ "nvidia-smi gave no VRAM reading"
  fi
else
  warn_ "nvidia-smi not found on this host; VRAM headroom not checked"
fi

# 5. Token-negative checks: no token and a wrong token must be refused (401 or 403)
refused() { [ "$1" = 401 ] || [ "$1" = 403 ]; }
neg() { # neg <label> <header-name or ''> <url> : POST with no token, then with a wrong one
  local label="$1" hdr="$2" url="$3" a b
  a="$(code -X POST "$url" -H 'Content-Type: application/json' -d '{}')"
  if [ -n "$hdr" ]; then b="$(code -X POST "$url" -H "$hdr: wrong-token-doctor" -H 'Content-Type: application/json' -d '{}')"; else b="$a"; fi
  if refused "$a" && refused "$b"; then pass "$label refuses no token ($a) and a wrong token ($b)"
  else fail "$label: no token -> '$a', wrong token -> '$b' (expected 401 or 403)"; fi
}
neg "orchestrator webhook" X-Orch-Token "$N8N/webhook/orchestrator"
neg "run-subagent webhook" X-Job-Token "$N8N/webhook/run-subagent"
neg "capture-note webhook" X-Capture-Token "$N8N/webhook/capture-note"
neg "voice /internal/jobs" X-Job-Token "$VOICE/internal/jobs/doctor"
# vault-svc has no host port: probe from inside its container.
if vout="$(dcp exec -T vault-svc python - <<'PY' 2>&1
import urllib.error, urllib.request
def code(path, auth=None):
    r = urllib.request.Request("http://127.0.0.1:8080" + path)
    if auth:
        r.add_header("Authorization", auth)
    try:
        return urllib.request.urlopen(r, timeout=10).status
    except urllib.error.HTTPError as e:
        return e.code
print(code("/agents"), code("/agents", "Bearer wrong-token-doctor"), code("/agents", "Basic abc"))
PY
)"; then
  read -r a b c <<<"$vout"
  if refused "$a" && refused "$b" && refused "$c"; then pass "vault-svc refuses no token ($a), a wrong token ($b) and a wrong scheme ($c)"
  else fail "vault-svc /agents: no token '$a', wrong token '$b', wrong scheme '$c' (expected 401 or 403)"; fi
else
  fail "could not probe vault-svc: $vout"
fi

# 6. n8n has no egress: every network is internal, and a real connection attempt fails
leaks=""
for net in $(docker inspect -f '{{range $k,$v := .NetworkSettings.Networks}}{{println $k}}{{end}}' "$(cid n8n)"); do
  [ "$(docker network inspect -f '{{.Internal}}' "$net")" = "true" ] || leaks="$leaks $net"
done
if [ -n "$leaks" ]; then
  fail "n8n is attached to non-internal network(s):$leaks"
elif dcp exec -T n8n wget -q -T 5 -O /dev/null http://1.1.1.1/ 2>/dev/null; then
  fail "n8n reached the internet (wget http://1.1.1.1/ succeeded)"
else
  pass "n8n has no egress (internal networks only; outbound connection attempt failed)"
fi

# 7. Published ports bind loopback only
badports=""; nports=0
for c in $(dcp ps -q); do
  name="$(docker inspect -f '{{.Name}}' "$c")"
  while read -r p ip; do
    [ -n "$p" ] || continue
    nports=$((nports + 1))
    [ "$ip" = "127.0.0.1" ] || badports="$badports ${name#/}:$p->$ip"
  done < <(docker inspect -f '{{range $p,$b := .NetworkSettings.Ports}}{{range $b}}{{println $p .HostIp}}{{end}}{{end}}' "$c")
done
if [ -z "$badports" ]; then pass "all $nports published port(s) bind 127.0.0.1"
else
  case "${BIND_ADDR:-127.0.0.1}" in
    0.0.0.0|::|'') fail "published port(s) exposed on all interfaces:$badports. Set BIND_ADDR=127.0.0.1 in .env" ;;
    *) warn_ "published port(s) not on loopback (BIND_ADDR=${BIND_ADDR}, deliberate?):$badports" ;;
  esac
fi

# 7b. Ollama and Speaches have no auth, so they must not be reachable from the host
# (no published port, and nothing answering on their default host ports).
exposed=""
for s in ollama speaches; do
  c="$(cid "$s")"; [ -n "$c" ] || continue
  [ -z "$(docker inspect -f '{{range $p,$b := .NetworkSettings.Ports}}{{range $b}}{{.HostPort}} {{end}}{{end}}' "$c")" ] || exposed="$exposed $s(published)"
done
for pp in "ollama:${OLLAMA_PORT:-11434}" "speaches:${SPEACHES_PORT:-8000}"; do
  [ "$(code "http://127.0.0.1:${pp#*:}/")" = "000" ] || exposed="$exposed ${pp%%:*}(answers on ${pp#*:})"
done
if [ -z "$exposed" ]; then pass "ollama and speaches are not reachable from the host (no published ports)"
else fail "unauthenticated service(s) reachable from the host:$exposed. Remove the debug override: docker compose --profile voice --profile automation up -d"; fi

# 8. TZ agrees across containers (env value and the offset the container clock really uses)
want_tz="${TZ:-Africa/Johannesburg}"
tzbad=""; tzseen=""
for s in vault-svc voice-agent n8n; do
  c="$(cid "$s")"; [ -n "$c" ] || continue
  tz="$(docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$c" | sed -n 's/^TZ=//p' | head -n1)"
  off="$(dcp exec -T "$s" date +%z 2>/dev/null | tr -d '\r')"
  tzseen="$tzseen $s=${tz:-unset}(${off:-?})"
  [ "$tz" = "$want_tz" ] || tzbad="$tzbad $s"
done
offs="$(printf '%s\n' "$tzseen" | grep -oE '\([+-][0-9]{4}\)' | sort -u | wc -l)"
if [ -n "$tzbad" ]; then fail "TZ differs from .env ($want_tz) in:$tzbad ($tzseen )"
elif [ "$offs" -ne 1 ]; then fail "containers disagree on the clock offset:$tzseen"
else pass "TZ $want_tz agrees across containers:$tzseen"; fi

# 9. Tokens: at least 32 chars and distinct (lengths only; values are never printed)
toks=(VAULT_SVC_TOKEN_N8N VAULT_SVC_TOKEN_VOICE VAULT_SVC_TOKEN_CONSOLIDATE ORCH_TOKEN JOB_TOKEN N8N_CAPTURE_TOKEN)
short=""; lens=""; dup=""
for t in "${toks[@]}"; do
  v="${!t:-}"
  lens="$lens $t=${#v}"
  [ "${#v}" -ge 32 ] || short="$short $t"
  for u in "${toks[@]}"; do
    [[ "$t" < "$u" ]] && [ -n "$v" ] && [ "$v" = "${!u:-}" ] && dup="$dup $t=$u"
  done
done
if [ -n "$short" ]; then fail "token(s) shorter than 32 chars:$short (lengths:$lens)"
elif [ -n "$dup" ]; then fail "tokens are not distinct (equal pairs:$dup)"
else pass "${#toks[@]} tokens, all >= 32 chars and distinct (lengths:$lens)"; fi

printf '\n%s PASS, %s WARN, %s FAIL\n' "$npass" "$nwarn" "$nfail"
[ "$nfail" -eq 0 ]
