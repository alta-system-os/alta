#!/usr/bin/env bash
# tts-synth.sh: turn a long text into one audio file with a local OpenAI-compatible TTS server
# (for example mlx-audio serving Qwen3-TTS with a reference voice). Nothing leaves the machine.
#
# Usage:
#   tts-synth.sh <in.txt> <out.ogg|out.opus|out.mp3|out.wav> [--silence 0.6] [--lang <code>]
#                [--ref-audio <wav>] [--ref-text "<text>"] [--model <id>] [--max-chars 350]
#   tts-synth.sh check        # read-only: server reachable + ffmpeg/jq present
#
# Input: plain text, paragraphs separated by blank lines. A line "[pause]" adds a
# longer silence (2x). Paragraphs longer than --max-chars are split on sentences.
#
# Voice settings, highest first: flags, environment (LOCAL_TTS_BASE_URL, LOCAL_TTS_MODEL, LOCAL_TTS_REF_AUDIO,
# LOCAL_TTS_REF_TEXT, LOCAL_TTS_LANG), then a JSON voice block in $LOCAL_TTS_CONFIG (default
# ${XDG_CONFIG_HOME:-~/.config}/local-tts/config.json): {"baseUrl", "model", "extraBody": {"ref_audio",
# "ref_text", "lang_code"}}. LOCAL_TTS_CONFIG_KEY (dot path, e.g. "tts.providers.openai") reads the block from
# inside a larger JSON file instead of its root. baseUrl defaults to http://127.0.0.1:8791/v1. No lang_code: the
# request carries none (the server's default).
set -euo pipefail

CONFIG="${LOCAL_TTS_CONFIG:-${XDG_CONFIG_HOME:-$HOME/.config}/local-tts/config.json}"
CONFIG_KEY="${LOCAL_TTS_CONFIG_KEY:-}"
[[ -z "$CONFIG_KEY" || "$CONFIG_KEY" =~ ^[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]+)*$ ]] || { echo "ERROR bad LOCAL_TTS_CONFIG_KEY" >&2; exit 2; }
# cfg <dot path inside the voice block>: empty when the file, the block or the key is missing.
cfg() {
  [[ -r "$CONFIG" ]] || return 0
  jq -r --arg k "$CONFIG_KEY" --arg f "$1" \
    '(if $k == "" then . else getpath($k | split(".")) end) // {} | getpath($f | split(".")) // empty' "$CONFIG" 2>/dev/null || true
}
BASE="${LOCAL_TTS_BASE_URL:-$(cfg baseUrl)}"; BASE="${BASE:-http://127.0.0.1:8791/v1}"

if [[ "${1:-}" == "check" ]]; then
  command -v ffmpeg >/dev/null || { echo "FAIL ffmpeg missing"; exit 1; }
  command -v jq >/dev/null || { echo "FAIL jq missing"; exit 1; }
  curl -fsS -m 5 "$BASE/models" >/dev/null || { echo "FAIL tts server unreachable at $BASE"; exit 1; }
  echo "OK tts-synth ($BASE)"; exit 0
fi

[[ $# -ge 2 ]] || { sed -n '2,11p' "$0"; exit 2; }
IN="$1"; OUT="$2"; shift 2
[[ -s "$IN" ]] || { echo "ERROR input empty: $IN" >&2; exit 2; }

MODEL="${LOCAL_TTS_MODEL:-$(cfg model)}"
REF_AUDIO="${LOCAL_TTS_REF_AUDIO:-$(cfg extraBody.ref_audio)}"
REF_TEXT="${LOCAL_TTS_REF_TEXT:-$(cfg extraBody.ref_text)}"
LANG_CODE="${LOCAL_TTS_LANG:-$(cfg extraBody.lang_code)}"
SILENCE=0.6; MAX_CHARS=350

while [[ $# -gt 0 ]]; do
  case "$1" in
    --silence) SILENCE="$2"; shift 2;;
    --lang) LANG_CODE="$2"; shift 2;;
    --ref-audio) REF_AUDIO="$2"; shift 2;;
    --ref-text) REF_TEXT="$2"; shift 2;;
    --model) MODEL="$2"; shift 2;;
    --max-chars) MAX_CHARS="$2"; shift 2;;
    *) echo "ERROR unknown flag $1" >&2; exit 2;;
  esac
done
[[ -n "$MODEL" ]] || { echo "ERROR no model (config, LOCAL_TTS_MODEL or --model)" >&2; exit 2; }

WORK="$(mktemp -d "${TMPDIR:-/tmp}/tts-synth.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT

# Split into chunks: one file per chunk, "PAUSE" marker files for [pause].
/usr/bin/python3 -I - "$IN" "$WORK" "$MAX_CHARS" <<'PY'
import re, sys, pathlib
src, work, maxc = sys.argv[1], pathlib.Path(sys.argv[2]), int(sys.argv[3])
text = pathlib.Path(src).read_text(encoding="utf-8")
paras = [re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n\s*\n", text)]
chunks = []
for p in paras:
    if not p:
        continue
    if p.lower() == "[pause]":
        chunks.append(("pause", "")); continue
    if len(p) <= maxc:
        chunks.append(("text", p)); continue
    sents = re.split(r"(?<=[.!?…])\s+", p)
    cur = ""
    for s in sents:
        if cur and len(cur) + 1 + len(s) > maxc:
            chunks.append(("text-cont", cur)); cur = s
        else:
            cur = f"{cur} {s}".strip()
    if cur:
        chunks.append(("text", cur))
for i, (kind, t) in enumerate(chunks):
    (work / f"{i:04d}.{kind}").write_text(t, encoding="utf-8")
PY

ffmpeg_q() { ffmpeg -hide_banner -loglevel error -y "$@"; }
ffmpeg_q -f lavfi -i anullsrc=r=24000:cl=mono -t "$SILENCE" "$WORK/sil.wav"
ffmpeg_q -f lavfi -i anullsrc=r=24000:cl=mono -t 0.25 "$WORK/sil_short.wav"
ffmpeg_q -f lavfi -i anullsrc=r=24000:cl=mono -t "$(echo "$SILENCE*2" | bc)" "$WORK/sil_long.wav"

LIST="$WORK/list.txt"; : > "$LIST"
n=0
for f in "$WORK"/[0-9]*.*; do
  kind="${f##*.}"
  if [[ "$kind" == "pause" ]]; then echo "file '$WORK/sil_long.wav'" >> "$LIST"; continue; fi
  body="$(jq -n --arg m "$MODEL" --arg t "$(cat "$f")" --arg ra "$REF_AUDIO" --arg rt "$REF_TEXT" --arg l "$LANG_CODE" \
    '{model:$m, input:$t, voice:"default", response_format:"wav"}
     + (if $l != "" then {lang_code:$l} else {} end)
     + (if $ra != "" then {ref_audio:$ra, ref_text:$rt} else {} end)')"
  raw="$WORK/raw_$n.wav"; ok=0
  for attempt in 1 2 3; do
    if curl -fsS -m 300 -H 'Content-Type: application/json' -d "$body" "$BASE/audio/speech" -o "$raw" && [[ -s "$raw" ]]; then ok=1; break; fi
    sleep 3
  done
  [[ $ok == 1 ]] || { echo "ERROR synthesis failed on chunk $n" >&2; exit 1; }
  ffmpeg_q -i "$raw" -ar 24000 -ac 1 "$WORK/seg_$n.wav"
  echo "file '$WORK/seg_$n.wav'" >> "$LIST"
  if [[ "$kind" == "text-cont" ]]; then echo "file '$WORK/sil_short.wav'" >> "$LIST"; else echo "file '$WORK/sil.wav'" >> "$LIST"; fi
  n=$((n+1))
done

mkdir -p "$(dirname "$OUT")"
case "$OUT" in
  *.ogg|*.opus) ffmpeg_q -f concat -safe 0 -i "$LIST" -c:a libopus -b:a 32k -ac 1 "$OUT";;
  *.mp3) ffmpeg_q -f concat -safe 0 -i "$LIST" -c:a libmp3lame -b:a 64k -ac 1 "$OUT";;
  *) ffmpeg_q -f concat -safe 0 -i "$LIST" "$OUT";;
esac
dur="$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$OUT")"
echo "$OUT duration=${dur%.*}s chunks=$n"
