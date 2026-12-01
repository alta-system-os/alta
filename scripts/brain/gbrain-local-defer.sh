#!/bin/zsh
# gbrain-local: free RAM for a heavy local job (WhisperX large-v3) on a 16 GB Mac.
#   hold <tag>     unload Ollama models now and pause gbrain autopilot (worker stops claiming jobs)
#   release <tag>  resume autopilot, only if this script paused it and no other hold is active
#   unload         just unload the Ollama models (keep_alive 0)
#   status         print active holds and loaded models (read-only)
# Never prints on stdout except for `status`; never fails the caller (exit 0), so it is safe in pipelines
# such as whisperx-transcribe.sh whose stdout is the transcript.
set -uo pipefail
export PATH="$HOME/.bun/bin:/opt/homebrew/bin:$PATH"
HOST="${OLLAMA_HOST:-127.0.0.1:11434}"
STATE="$HOME/.local/share/gbrain-local/holds"
REASON="gbrain-local-defer"
mkdir -p "$STATE"

unload() {
  local names
  names=$(curl -fs -m 3 "http://$HOST/api/ps" 2>/dev/null | python3 -I -c 'import json,sys
try: print("\n".join(m["name"] for m in json.load(sys.stdin).get("models",[])))
except Exception: pass' 2>/dev/null)
  for m in ${(f)names}; do
    curl -fs -m 10 "http://$HOST/api/generate" -d "{\"model\":\"$m\",\"keep_alive\":0}" >/dev/null 2>&1
  done
}

prune() {  # drop holds whose process is gone
  for f in "$STATE"/*(N); do kill -0 "${f:t:e}" 2>/dev/null || rm -f "$f"; done
}

case "${1:-}" in
  hold)
    tag="${2:-job}"; prune
    holds=("$STATE"/*(N))
    : > "$STATE/$tag.${PPID}"
    unload
    if (( ${#holds} == 0 )); then
      # Respect a pause someone else set (paused_reason non-null): never pause or resume over it.
      if gbrain autopilot --status --json 2>/dev/null | grep -q '"paused_reason": *null'; then
        gbrain autopilot pause --reason "$REASON" >/dev/null 2>&1 && : > "$STATE/.paused-by-us"
      fi
    fi ;;
  release)
    tag="${2:-job}"; rm -f "$STATE/$tag.${PPID}"; prune
    holds=("$STATE"/*(N))
    if (( ${#holds} == 0 )) && [[ -f "$STATE/.paused-by-us" ]]; then
      gbrain autopilot resume >/dev/null 2>&1; rm -f "$STATE/.paused-by-us"
    fi ;;
  unload) unload ;;
  status)
    prune; echo "holds: $(ls "$STATE" 2>/dev/null | tr '\n' ' ')"
    curl -fs -m 3 "http://$HOST/api/ps" 2>/dev/null || echo "ollama not answering" ;;
  --help|-h|*) echo "usage: gbrain-local-defer.sh hold <tag> | release <tag> | unload | status" ;;
esac
exit 0
