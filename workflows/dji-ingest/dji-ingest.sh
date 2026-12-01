#!/bin/zsh
# dji-ingest.sh [YYYY-MM-DD] : copy that day's DJI MP4s into the data collection and extract audio.
# Idempotent: skips files already copied (same size) and audio already extracted. Never deletes from the card.
# Prints one line per clip: CLIP <video> <audio> <status>   (status done = Plaud transcript and summary present)
# Environment: ALTA_DATA_COLLECTION (default ~/alta_system/data_collection), DJI_VOLUMES (default /Volumes),
# TZ (the default day is today in local time).
setopt null_glob
export PATH="$PATH:/opt/homebrew/bin"
DAY="${1:-$(date +%Y-%m-%d)}"; YMD="${DAY//-/}"
VOLS="${DJI_VOLUMES:-/Volumes}"
BASE="${ALTA_DATA_COLLECTION:-$HOME/alta_system/data_collection}"
VOL=""; for v in $VOLS/*; do [[ -n $(echo $v/DCIM/DJI_*(N)) ]] && { VOL="$v"; break; }; done
DEST="$BASE/dji/${DAY:0:4}/$DAY"; mkdir -p "$DEST"
if [ -n "$VOL" ]; then
  echo "VOLUME $VOL"
  for f in $VOL/DCIM/DJI_*/*.(MP4|mp4); do
    # DJI names are DJI_YYYYMMDDhhmmss_NNNN_D.MP4; fall back to mtime when the name has no date
    n="${f:t}"; d=""; [[ "$n" =~ 'DJI_([0-9]{8})' ]] && d="${match[1]}"
    [ -z "$d" ] && d=$(stat -f '%Sm' -t '%Y%m%d' "$f")
    [ "$d" = "$YMD" ] || continue
    if [ ! -f "$DEST/$n" ] || [ $(stat -f%z "$f") != $(stat -f%z "$DEST/$n") ]; then cp -p "$f" "$DEST/$n" || { echo "COPYFAIL $n"; continue; }; fi
  done
else
  echo "VOLUME none (processing already-copied files only)"
fi
for v in $DEST/*.(MP4|mp4); do
  a="${v:r}.m4a"
  if [ ! -s "$a" ]; then
    ffmpeg -nostdin -loglevel error -y -i "$v" -vn -map 0:a:0 -c:a copy "$a" 2>/dev/null \
      || ffmpeg -nostdin -loglevel error -y -i "$v" -vn -map 0:a:0 -c:a aac -b:a 128k "$a" || { echo "AUDIOFAIL ${v:t}"; continue; }
  fi
  st=pending; [ -s "${v:r}.transcript.md" ] && [ -s "${v:r}.summary.md" ] && st=done
  echo "CLIP $v $a $st"
done
