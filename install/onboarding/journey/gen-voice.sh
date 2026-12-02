#!/bin/bash
# Regenerate the journey's voice lines, one section at a time, each with its own ElevenLabs voice.
# Usage: install/onboarding/journey/gen-voice.sh narration|questions|team [--voice ID] [--only n24,n25] [--dry-run]
# Lines come from SCRIPT.md (| id | text | rows under "## Narration" / "## Questions"). The API key is read from the
# macOS Keychain (service elevenlabs, account api-key) and only travels in curl's stdin config, never argv or output.
# After a run: python3 install/onboarding/embed.py (the installer carries the voice files).
set -euo pipefail
cd "$(dirname "$0")"

# ---- the per-section voice settings (the only place voices are chosen) ----
NARRATION_VOICE=ZGgk7KqsgEdrlwJ93DA8      # cinematic narrator, owner's choice 2026-12-01
NARRATION_SETTINGS='{"stability":0.5,"similarity_boost":0.8,"style":0.35,"speed":0.9}'
QUESTIONS_VOICE=SAz9YHcvj6GT2YYXdXww       # River, warm conversational, owner's choice 2026-12-01
QUESTIONS_SETTINGS='{"stability":0.55,"similarity_boost":0.8,"style":0.15,"speed":1.0}'
MODEL=eleven_multilingual_v2
FORMAT=mp3_44100_64                        # speech: small enough to embed in install.sh

usage() { echo "usage: $0 narration|questions|team [--voice ID] [--only n01,n02] [--dry-run]" >&2; exit 2; }
SECTION="${1:-}"; [ $# -gt 0 ] && shift
case "$SECTION" in
  narration) VOICE_ID="$NARRATION_VOICE"; SETTINGS="$NARRATION_SETTINGS"; HEAD='## Narration' ;;
  questions) VOICE_ID="$QUESTIONS_VOICE"; SETTINGS="$QUESTIONS_SETTINGS"; HEAD='## Questions' ;;
  team) VOICE_ID="$QUESTIONS_VOICE"; SETTINGS="$QUESTIONS_SETTINGS"; HEAD='## Team' ;;   # Alta.app: the team, in River's voice
  *) usage ;;
esac
ONLY=""; DRY=0
while [ $# -gt 0 ]; do
  case "$1" in
    --voice) VOICE_ID="${2:-}"; shift 2 ;;
    --only) ONLY="${2:-}"; shift 2 ;;
    --dry-run) DRY=1; shift ;;
    *) usage ;;
  esac
done
[[ "$VOICE_ID" =~ ^[A-Za-z0-9]{10,40}$ ]] || { echo "no voice set for $SECTION: pass --voice ID or set it at the top of $0" >&2; exit 2; }

LINES="$(awk -v h="$HEAD" '/^## /{on=($0==h)} on' SCRIPT.md | sed -n 's/^| \([nt][0-9][0-9]\) | \(.*\) |$/\1	\2/p')"
[ -n "$LINES" ] || { echo "no $SECTION lines found in SCRIPT.md" >&2; exit 1; }
total=0
while IFS=$'\t' read -r id text; do
  [ -z "$ONLY" ] || case ",$ONLY," in *",$id,"*) ;; *) continue ;; esac
  total=$((total + ${#text}))
done <<< "$LINES"
echo "$SECTION: voice $VOICE_ID, $total characters"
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
