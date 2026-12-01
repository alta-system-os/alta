#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
export EXTERNAL_DRIVE_VOLUMES="$TMP/volumes" ALTA_MEDIA_LIBRARY="$TMP/library"
mkdir -p "$EXTERNAL_DRIVE_VOLUMES/Card/DCIM" "$EXTERNAL_DRIVE_VOLUMES/USB"
printf photo > "$EXTERNAL_DRIVE_VOLUMES/Card/DCIM/photo.JPG"
printf video > "$EXTERNAL_DRIVE_VOLUMES/USB/movie.mp4"
printf audio > "$EXTERNAL_DRIVE_VOLUMES/USB/audio.wav"
printf ignore > "$EXTERNAL_DRIVE_VOLUMES/USB/note.txt"
ln -s "$EXTERNAL_DRIVE_VOLUMES/USB/movie.mp4" "$EXTERNAL_DRIVE_VOLUMES/USB/link.mp4"
"$ROOT/external-drive-auto.sh"
test "$(find "$ALTA_MEDIA_LIBRARY" -type f | wc -l | tr -d ' ')" = 3
"$ROOT/external-drive-auto.sh"
test "$(find "$ALTA_MEDIA_LIBRARY" -type f | wc -l | tr -d ' ')" = 3
test -f "$EXTERNAL_DRIVE_VOLUMES/Card/DCIM/photo.JPG"
HOME="$TMP/home" "$ROOT/scripts/install.sh"
HOME="$TMP/home" "$ROOT/scripts/check.sh"
echo 'PASS external-drive-ingest: photo/video/audio, multiple volumes, idempotence, symlink exclusion, source preservation, install/check'
