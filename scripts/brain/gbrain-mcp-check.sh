#!/bin/zsh
# gbrain-mcp-check: read-only health check of the shared gbrain MCP HTTP server (A1 plan, 2026-11-24).
# Verifies: LaunchAgent ai.altasystem.gbrain-mcp loaded, listening on loopback only (127.0.0.1:3131),
# answers HTTP, and the OpenClaw gbrain entry points at it (no per-session stdio serves left).
# Never writes, never restarts. Exit 0 = OK, 1 = FAIL. Before the switch it reports "not installed" and exits 0.
# usage: gbrain-mcp-check.sh [--quiet]
set -uo pipefail
case "${1:-}" in --help|-h) sed -n 2,6p "$0" | sed 's/^# \{0,1\}//'; exit 0 ;; esac
QUIET=0; [[ "${1:-}" == "--quiet" ]] && QUIET=1
fail=0
ok()  { (( QUIET )) || echo "OK   $*"; }
bad() { echo "FAIL $*"; fail=1; }
PORT="${GBRAIN_MCP_PORT:-3131}"
LABEL=ai.altasystem.gbrain-mcp

if ! launchctl print "gui/$(id -u)/$LABEL" >/dev/null 2>&1; then
  ok "$LABEL not installed (shared HTTP MCP not switched on; stdio mode)"; exit 0
fi
ok "$LABEL loaded"
if lsof -nP -iTCP:"$PORT" -sTCP:LISTEN 2>/dev/null | grep -q "127.0.0.1:$PORT"; then ok "listening on 127.0.0.1:$PORT"
else bad "nothing listening on 127.0.0.1:$PORT"; fi
if lsof -nP -iTCP:"$PORT" -sTCP:LISTEN 2>/dev/null | grep -q -E "\*:$PORT|0\.0\.0\.0:$PORT"; then bad "listens on all interfaces (expected loopback only)"; fi
code=$(curl -s -o /dev/null -m 3 -w '%{http_code}' "http://127.0.0.1:$PORT/mcp" 2>/dev/null || echo 000)
[[ "$code" != 000 ]] && ok "HTTP answers on /mcp ($code)" || bad "no HTTP answer on /mcp"
OC_CFG="${OPENCLAW_CONFIG:-$HOME/.openclaw/openclaw.json}"
url=$(python3 -I -c 'import json,sys; print((json.load(open(sys.argv[1])).get("mcp",{}).get("servers",{}).get("gbrain") or {}).get("url",""))' "$OC_CFG" 2>/dev/null)
[[ "$url" == "http://127.0.0.1:$PORT/mcp" ]] && ok "openclaw gbrain -> $url" || bad "openclaw gbrain entry is not the shared server (url='${url:-none}')"
# Only stdio serves spawned by the OpenClaw Gateway count; interactive Claude Code sessions keep their own (out of scope).
stdio=0; other=0
while read -r pid ppid; do
  if ps -o command= -p "$ppid" 2>/dev/null | grep -qi openclaw; then stdio=$((stdio+1)); else other=$((other+1)); fi
done < <(ps -axo pid=,ppid=,command= | awk '$3=="bun" && $4 ~ /\/gbrain$/ && $5=="serve" && $6=="--surface" {print $1, $2}')
(( stdio == 0 )) && ok "no Gateway stdio gbrain serve left ($other from interactive sessions, out of scope)" || bad "$stdio Gateway stdio gbrain serve still running"
exit $fail
