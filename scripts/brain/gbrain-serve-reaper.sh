#!/bin/zsh
# gbrain-serve-reaper: safety net against orphaned stdio `gbrain serve` processes (incident 2026-11-24).
# Reaps ONLY a serve whose owner is gone: parent is launchd (ppid 1), or no live owner
# (openclaw-gateway, claude, codex) anywhere up its ancestor chain. A serve attached to a
# live session is never touched; autopilot, jobs workers and `serve --http` are never matched.
# SIGTERM first, SIGKILL only after 10 s if it is still there. Logs PID, PPID and age.
# usage: gbrain-serve-reaper.sh [--dry-run|check]   (check = read-only, exit 1 if orphans exist)
# Until pulse.py/operator exist, run every 10 min by LaunchAgent ai.altasystem.gbrain-serve-reaper.
set -uo pipefail
MODE="${1:-run}"
case "$MODE" in
  --help|-h) sed -n 2,8p "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
  run|--dry-run|check) ;;
  *) echo "unknown mode: $MODE" >&2; exit 2 ;;
esac
LOG="${GBRAIN_REAPER_LOG:-$HOME/Library/Logs/gbrain-serve-reaper.log}"
log() { print -r -- "$(date '+%Y-%m-%dT%H:%M:%S%z') $*" | tee -a "$LOG"; }
mkdir -p "${LOG:h}"

owner_alive() {  # walk ancestors of $1; 0 if a live owner process is found
  local c=$1 pp comm
  while (( c > 1 )); do
    pp=$(ps -o ppid= -p "$c" 2>/dev/null | tr -d ' ') || return 1
    [[ -z "$pp" ]] && return 1
    (( pp == 1 )) && return 1
    comm=$(ps -o comm= -p "$pp" 2>/dev/null)
    case "${comm:t}" in
      openclaw-gateway|claude|codex|OpenClaw) return 0 ;;
    esac
    c=$pp
  done
  return 1
}

orphans=()
for p in $(ps -axo pid=,command= | awk '$2=="bun" && $3 ~ /\/gbrain$/ && $4=="serve" && $0 !~ / --http/ {print $1}'); do
  owner_alive "$p" || orphans+=("$p")
done

if [[ "$MODE" == check ]]; then
  (( ${#orphans} == 0 )) && { echo "OK   no orphaned gbrain serve"; exit 0; }
  echo "FAIL ${#orphans} orphaned gbrain serve: ${orphans[*]}"; exit 1
fi

for p in "${orphans[@]}"; do
  info=$(ps -o ppid=,etime=,rss= -p "$p" 2>/dev/null | awk '{print "ppid="$1" age="$2" rss_kb="$3}')
  [[ -z "$info" ]] && continue
  if [[ "$MODE" == --dry-run ]]; then log "DRY  would SIGTERM gbrain serve pid=$p $info"; continue; fi
  kill -TERM "$p" 2>/dev/null && log "TERM gbrain serve pid=$p $info"
done
[[ "$MODE" == --dry-run ]] && exit 0
if (( ${#orphans} )); then
  sleep 10
  for p in "${orphans[@]}"; do
    kill -0 "$p" 2>/dev/null && { kill -KILL "$p" 2>/dev/null; log "KILL gbrain serve pid=$p (ignored SIGTERM 10 s)"; }
  done
fi
exit 0
