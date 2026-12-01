#!/bin/bash
# Try Alta.app without installing anything: the real film and server, with a pretend install that ends "awake".
#   bash apps/onboarding/demo.sh [--fast] [--fail]
#   --fast: the install "finishes" after 40 s instead of 4 min.  --fail: it ends with 2 checks to fix.
# Your answers are written to a temporary folder, never to ~/.config/alta.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
STEP_S=30; OK=true; FAILS=0
for a in "$@"; do case "$a" in --fast) STEP_S=5 ;; --fail) OK=false; FAILS=2 ;; esac; done
TMP="$(mktemp -d "${TMPDIR:-/tmp}/alta-demo.XXXXXX")"
trap 'kill "$SPID" 2>/dev/null || true; rm -rf "$TMP"' EXIT
printf 'Preparing your universe\n' > "$TMP/status"
python3 "$ROOT/install/onboarding/server.py" --page "$ROOT/install/onboarding/journey/index.html" \
  --ready "$TMP/ready.json" --status "$TMP/status" --done "$TMP/done.json" --answers "$TMP/answers.json" &
SPID=$!
for ((i=0; i<50; i++)); do [ ! -s "$TMP/ready.json" ] || break; sleep .1; done
/bin/bash "$ROOT/apps/onboarding/launch.sh" "$TMP/ready.json"
echo "Alta.app is open. Pretend install running (Ctrl-C to stop)."
for s in "Installing Homebrew and tools" "Installing OpenClaw" "Setting up your memory" "Waking the four forces" \
         "alta-bootstrap apply" "Verification"; do
  printf '%s\n' "$s" > "$TMP/status"; echo "  $s"; sleep "$STEP_S"
done
BOT="$(openclaw channels status --probe --json 2>/dev/null | python3 -c 'import json,sys
try: print(json.load(sys.stdin)["channels"]["telegram"]["probe"]["botInfo"]["username"])
except Exception: pass' || true)"
python3 -c 'import json,sys; json.dump({"ok": sys.argv[2] == "true", "fails": int(sys.argv[3]), "telegram": sys.argv[4] or None}, open(sys.argv[1], "w"))' \
  "$TMP/done.json" "$OK" "$FAILS" "$BOT"
printf 'Installer finished.\n' > "$TMP/status"
echo "Done${BOT:+ (Telegram @$BOT)}. The app shows the end screen. Ctrl-C to stop the server."
wait "$SPID"
