#!/bin/zsh
# gbrain-local: read-only health check of local inference for gbrain.
# Verifies: Ollama LaunchAgent up on loopback, required models present, gbrain config points at ollama,
# the gbrain MCP serve leak guard (OpenClaw MCP idle TTL, pool size, serve count), and the autopilot daemon (E11).
# Never writes, pulls, or calls a remote API. Exit 0 = all OK, 1 = at least one FAIL.
# usage: gbrain-local-check.sh [--quiet]
# Env: GBRAIN_LOCAL_EMBED, GBRAIN_LOCAL_CHAT (overrides). Model names come from one config, the gbrain config
# (embedding_model, facts.extraction_model), never from a script default (known issue G2, alta-system/install).
set -uo pipefail
export PATH="$HOME/.bun/bin:/opt/homebrew/bin:$PATH"

case "${1:-}" in
  --help|-h) echo "usage: gbrain-local-check.sh [--quiet]   (read-only: ollama up, models present, gbrain config local)"; exit 0 ;;
esac
QUIET=0; [[ "${1:-}" == "--quiet" ]] && QUIET=1
fail=0
ok()  { (( QUIET )) || echo "OK   $*"; }
bad() { echo "FAIL $*"; fail=1; }

HOST="${OLLAMA_HOST:-127.0.0.1:11434}"

# G1 tool side (ruling 2026-11-26): gbrain runs on Postgres + pgvector only. PGLite is single-process, so this
# check's `gbrain config get` would fight the shared serve for it. `gbrain engine status --json` never opens the brain.
engine=$(gbrain engine status --json 2>/dev/null | python3 -I -c 'import json,sys
try: d=json.loads(sys.stdin.read())
except ValueError: d={}
print(d.get("effective_engine") or "" if isinstance(d,dict) else "")' 2>/dev/null)
if [[ "$engine" == postgres ]]; then ok "gbrain engine postgres"
else bad "gbrain engine ${engine:-unknown} (expected postgres; PGLite is unsupported next to the shared serve, known issue G1)"; fi

if v=$(curl -fs -m 3 "http://$HOST/api/version"); then ok "ollama up on $HOST $v"; else bad "ollama not answering on $HOST (launchctl print gui/$(id -u)/ai.altasystem.ollama)"; fi
if lsof -nP -iTCP:11434 -sTCP:LISTEN 2>/dev/null | grep -q -E '\*:11434|0\.0\.0\.0:11434'; then bad "ollama listens on all interfaces (expected loopback only)"; else ok "ollama loopback only"; fi

tags=$(curl -fs -m 3 "http://$HOST/api/tags" 2>/dev/null || true)
cfg_embed=$(gbrain config get embedding_model 2>/dev/null || true)
cfg_chat=$(gbrain config get facts.extraction_model 2>/dev/null || true)
EMBED="${GBRAIN_LOCAL_EMBED:-${cfg_embed#ollama:}}"
CHAT="${GBRAIN_LOCAL_CHAT:-${cfg_chat#ollama:}}"
[[ -n "$EMBED" ]] || bad "no embedding model in the gbrain config (gbrain config set embedding_model ...)"
[[ -n "$CHAT" ]] || bad "no chat model in the gbrain config (gbrain config set facts.extraction_model ...)"
for m in $EMBED $CHAT; do
  if print -r -- "$tags" | grep -q "\"name\":\"$m\""; then ok "model present: $m"; else bad "model missing: $m (gbrain-local-pull.sh $m)"; fi
done

[[ "$cfg_embed" == ollama:* ]] && ok "gbrain embedding_model=$cfg_embed" || bad "gbrain embedding_model=$cfg_embed (expected ollama:*)"
if [[ "$cfg_chat" == ollama:* ]]; then ok "gbrain facts.extraction_model=$cfg_chat"; else bad "gbrain facts.extraction_model=${cfg_chat:-unset} (expected ollama:*)"; fi
for k in models.chat models.expansion models.dream.synthesize models.tier.reasoning; do
  val=$(gbrain config get "$k" 2>/dev/null || true)
  [[ "$val" == ollama:* ]] && ok "gbrain $k=$val" || bad "gbrain $k=${val:-unset} (expected ollama:*)"
done

# MCP serve leak guard (2026-11-24): the Gateway keeps one `gbrain serve` per session; without an idle TTL
# they pile up (17 seen, 70 Postgres connections, pool_exhausted). Expect a TTL, a small pool, and few serves.
OC_CFG="${OPENCLAW_CONFIG:-$HOME/.openclaw/openclaw.json}"
if [[ -r "$OC_CFG" ]]; then
  read -r ttl pool <<<"$(python3 -I -c 'import json,sys; m=json.load(open(sys.argv[1])).get("mcp",{}); g=m.get("servers",{}).get("gbrain",{}); print(m.get("sessionIdleTtlMs") or 0, "http" if g.get("url") else ((g.get("env") or {}).get("GBRAIN_POOL_SIZE") or "unset"))' "$OC_CFG" 2>/dev/null || echo '0 unset')"
  (( ttl > 0 )) && ok "openclaw mcp.sessionIdleTtlMs=$ttl" || bad "openclaw mcp.sessionIdleTtlMs unset (gbrain serve leak; openclaw config set mcp.sessionIdleTtlMs 900000)"
  if [[ "$pool" == http ]]; then ok "gbrain MCP entry is HTTP (one shared serve, default pool <= 10)"
  else [[ "$pool" != unset ]] && ok "gbrain MCP GBRAIN_POOL_SIZE=$pool" || bad "gbrain MCP GBRAIN_POOL_SIZE unset (default pool 10 per serve; openclaw config set mcp.servers.gbrain.env.GBRAIN_POOL_SIZE '\"3\"')"; fi
fi
serves=$(ps -axo command= | grep -c '^bun [^ ]*/gbrain serve ')
max_serves="${GBRAIN_LOCAL_MAX_SERVES:-8}"
if [[ -x "$HOME/.local/bin/gbrain-serve-reaper.sh" ]]; then
  r=$("$HOME/.local/bin/gbrain-serve-reaper.sh" check 2>&1); [[ $? -eq 0 ]] && ok "${r#OK   }" || bad "${r#FAIL } (gbrain-serve-reaper.sh)"
fi
(( serves <= max_serves )) && ok "gbrain serve processes: $serves (max $max_serves)" || bad "gbrain serve processes: $serves > $max_serves (MCP runtimes leaking; openclaw mcp reload)"

# E11 (2026-11-27): the brain maintenance daemon, installed by `gbrain autopilot --install` (alta-bootstrap S3, after the
# brain gate). Present and loaded, else FAIL. It takes its database URL from ~/.gbrain/config.json, gbrain's own file:
# this check only tests that the file exists and is mode 600 (never reads, copies or prints it, nor the plist values).
GC="$HOME/.gbrain/config.json"
if [[ ! -f "$GC" ]]; then bad "~/.gbrain/config.json missing (gbrain init; alta-bootstrap apply, step S3 brain)"
elif [[ "$(stat -f %Lp "$GC")" != 600 ]]; then bad "~/.gbrain/config.json is not mode 600 (it holds the database URL: chmod 600; re-run gbrain's installer if it keeps changing)"
else ok "~/.gbrain/config.json present, mode 600"; fi
AP="$HOME/Library/LaunchAgents/com.gbrain.autopilot.plist"
if [[ ! -f "$AP" ]]; then bad "com.gbrain.autopilot missing (alta-bootstrap apply, step S3 gbrain autopilot, or: gbrain autopilot --install --target macos --no-inject --yes)"
elif ! launchctl print "gui/$(id -u)/com.gbrain.autopilot" >/dev/null 2>&1; then bad "com.gbrain.autopilot present but not loaded (launchctl bootstrap gui/$(id -u) $AP)"
else ok "com.gbrain.autopilot present and loaded"; fi

exit $fail
