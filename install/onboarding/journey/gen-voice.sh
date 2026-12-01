#!/bin/bash
# Regenerate every narrator line of the journey with one ElevenLabs voice.
# Usage: install/onboarding/journey/gen-voice.sh <voice_id> [--only n11,n12] [--dry-run]
# Lines come from SCRIPT.md (| id | text | rows). The API key is read from the macOS Keychain
# (service elevenlabs, account api-key) and only ever travels in curl's stdin config, never argv or output.
# After a run: python3 install/onboarding/embed.py (the installer carries the voice files).
set -euo pipefail
cd "$(dirname "$0")"

VOICE_ID="${1:-ZGgk7KqsgEdrlwJ93DA8}"                       # the single place the voice is chosen
MODEL=eleven_multilingual_v2
SETTINGS='{"stability":0.5,"similarity_boost":0.8,"style":0.35,"speed":0.9}'
FORMAT=mp3_44100_64                     # speech: small enough to embed in install.sh

[[ "$VOICE_ID" =~ ^[A-Za-z0-9]{10,40}$ ]] || { echo "usage: $0 <voice_id> [--only n01,n02] [--dry-run]" >&2; exit 2; }
shift
ONLY=""; DRY=0
while [ $# -gt 0 ]; do
  case "$1" in --only) ONLY="${2:-}"; shift 2 ;; --dry-run) DRY=1; shift ;; *) echo "unknown option $1" >&2; exit 2 ;; esac
done

LINES="$(sed -n 's/^| \(n[0-9][0-9]\) | \(.*\) |$/\1	\2/p' SCRIPT.md)"
[ -n "$LINES" ] || { echo "no lines found in SCRIPT.md" >&2; exit 1; }
total=0
while IFS=$'\t' read -r id text; do
  [ -z "$ONLY" ] || case ",$ONLY," in *",$id,"*) ;; *) continue ;; esac
  total=$((total + ${#text}))
done <<< "$LINES"
echo "voice $VOICE_ID, $total characters"
[ "$DRY" = 0 ] || exit 0

KEY="$(security find-generic-password -s elevenlabs -a api-key -w)" || { echo "ElevenLabs key not in Keychain" >&2; exit 1; }
mkdir -p voice
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
while IFS=$'\t' read -r id text; do
  [ -z "$ONLY" ] || case ",$ONLY," in *",$id,"*) ;; *) continue ;; esac
  python3 -I -c 'import json,sys; print(json.dumps({"text":sys.argv[1],"model_id":sys.argv[2],"voice_settings":json.loads(sys.argv[3])}))' \
    "$text" "$MODEL" "$SETTINGS" > "$TMP/body.json"
  printf 'header = "xi-api-key: %s"\n' "$KEY" | curl -fsS --max-time 90 --config - \
    -H 'Content-Type: application/json' -H 'Accept: audio/mpeg' --data-binary @"$TMP/body.json" \
    -o "$TMP/$id.mp3" "https://api.elevenlabs.io/v1/text-to-speech/$VOICE_ID?output_format=$FORMAT"
  mv "$TMP/$id.mp3" "voice/$id.mp3"
  echo "ok $id (${#text})"
done <<< "$LINES"
KEY=""
echo "done: $total characters; now run python3 install/onboarding/embed.py"
