#!/bin/zsh
# dji-auto.sh [YYYY-MM-DD] : full local DJI pipeline: dji-ingest.sh (copy + audio), then WhisperX (tool whisperx:
# large-v3, CPU int8, via whisperx-transcribe.sh) for every clip without a transcript.
# Writes <clip>.whisperx.md next to the video (Plaud, run in parallel, owns <clip>.transcript.md / .summary.md). Idempotent.
# Prints the dji-ingest lines, then per clip:
#   TRANSCRIBED <transcript> | SKIP <transcript> (exists) | WXFAIL <audio>, then END <n transcribed> <n failed>
# Environment: as dji-ingest.sh, plus WHISPERX_CMD (default ~/.local/bin/whisperx-transcribe.sh), DJI_AUTO_LOCK
# (default /tmp/dji-auto.lock) and DJI_WX_RETRY_SLEEP (seconds between retries of a preempted run, default 15).
setopt null_glob
L="${DJI_AUTO_LOCK:-/tmp/dji-auto.lock}"; if ! mkdir "$L" 2>/dev/null; then echo "BUSY another dji-auto run is in progress"; exit 0; fi; trap 'rmdir "$L"' EXIT
DAY="${1:-$(date +%Y-%m-%d)}"
WX="${WHISPERX_CMD:-$HOME/.local/bin/whisperx-transcribe.sh}"
"${0:A:h}/dji-ingest.sh" "$DAY"
BASE="${ALTA_DATA_COLLECTION:-$HOME/alta_system/data_collection}"
DEST="$BASE/dji/${DAY:0:4}/$DAY"; ok=0; ko=0
for a in $DEST/*.m4a; do
  t="${a:r}.whisperx.md"
  if [ -s "$t" ]; then echo "SKIP $t"; continue; fi
  # batch priority: single WhisperX slot, yields to voice notes, waits for RAM (see the whisperx tool)
  tries=0
  while :; do
    txt=$(WX_PRIORITY=batch "$WX" "$a"); rc=$?
    [[ $rc -eq 75 && $tries -lt 10 ]] || break
    tries=$((tries+1)); echo "WXRETRY $a (preempted or slot busy, try $tries)"; sleep "${DJI_WX_RETRY_SLEEP:-15}"
  done
  [[ $rc -eq 76 ]] && echo "WXRAM $a (free RAM stayed < 35 % for 30 min)"
  if [ $rc -eq 0 ] && [ -n "$txt" ]; then
    { echo "# Transcript ${a:t:r}"; echo; echo "Source: WhisperX large-v3 (local), $(date '+%Y-%m-%d %H:%M')"; echo; echo "$txt"; } > "$t"
    echo "TRANSCRIBED $t"; ok=$((ok+1))
  else echo "WXFAIL $a"; ko=$((ko+1)); fi
done
echo "END $ok $ko"
