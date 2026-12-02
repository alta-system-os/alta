#!/bin/bash
# Try Alta.app without installing anything: the real film, then the team (each agent asks its own questions),
# then the dashboard, with a pretend install running behind it that ends "awake".
#   bash apps/onboarding/demo.sh [--fast] [--fail] [--live]
#   --fast: the install "finishes" after 40 s instead of 4 min.  --fail: it ends with 2 checks to fix.
#   --live: the dashboard chats with your real OpenClaw agents (default: demo replies, nothing is sent to them).
# Answers, app state and chats go to a temporary folder, never to ~/.config/alta. The demo app is built in
# ~/Library/Caches/alta-onboarding/demo/Alta.app, so your ~/Applications/Alta.app is left alone.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
STEP_S=30; OK=true; FAILS=0; CHAT=demo
for a in "$@"; do case "$a" in --fast) STEP_S=5 ;; --fail) OK=false; FAILS=2 ;; --live) CHAT=openclaw ;; esac; done
TMP="$(mktemp -d "${TMPDIR:-/tmp}/alta-demo.XXXXXX")"
trap 'kill "$SPID" 2>/dev/null || true; rm -rf "$TMP"' EXIT
printf 'Preparing your universe\n' > "$TMP/status"
python3 "$ROOT/install/onboarding/server.py" --page "$ROOT/install/onboarding/journey/index.html" \
  --ready "$TMP/ready.json" --status "$TMP/status" --done "$TMP/done.json" --answers "$TMP/answers.json" \
  --state "$TMP/app.json" --chats "$TMP/chats.json" --chat "$CHAT" --idle-timeout 7200 &
SPID=$!
for ((i=0; i<50; i++)); do [ ! -s "$TMP/ready.json" ] || break; sleep .1; done
DATA="$HOME/Library/Caches/alta-onboarding/demo/data"; rm -rf "$DATA"
ALTA_APP_DATA="$DATA" ALTA_APP_CHAT="$CHAT" ALTA_APP_DEST="$HOME/Library/Caches/alta-onboarding/demo/Alta.app" /bin/bash "$ROOT/apps/onboarding/launch.sh" "$TMP/ready.json"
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
echo "Done${BOT:+ (Telegram @$BOT)}. The team shows it is awake. Ctrl-C to stop the demo."
wait "$SPID"
