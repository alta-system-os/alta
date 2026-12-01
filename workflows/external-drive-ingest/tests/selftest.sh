#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
export HOME="$TMP/home"
export EXTERNAL_DRIVE_VOLUMES="$TMP/volumes" ALTA_MEDIA_LIBRARY="$TMP/library"
mkdir -p "$EXTERNAL_DRIVE_VOLUMES/Card/DCIM" "$EXTERNAL_DRIVE_VOLUMES/USB"
printf photo > "$EXTERNAL_DRIVE_VOLUMES/Card/DCIM/photo.JPG"
printf video > "$EXTERNAL_DRIVE_VOLUMES/USB/movie.mp4"
printf audio > "$EXTERNAL_DRIVE_VOLUMES/USB/audio.wav"
printf ignore > "$EXTERNAL_DRIVE_VOLUMES/USB/note.txt"
ln -s "$EXTERNAL_DRIVE_VOLUMES/USB/movie.mp4" "$EXTERNAL_DRIVE_VOLUMES/USB/link.mp4"
"$ROOT/external-drive-ingest.sh"
test "$(find "$ALTA_MEDIA_LIBRARY" -type f | wc -l | tr -d ' ')" = 3
"$ROOT/external-drive-ingest.sh"
test "$(find "$ALTA_MEDIA_LIBRARY" -type f | wc -l | tr -d ' ')" = 3
test -f "$EXTERNAL_DRIVE_VOLUMES/Card/DCIM/photo.JPG"
HOME="$TMP/home" "$ROOT/scripts/install.sh" --no-load
HOME="$TMP/home" "$ROOT/scripts/check.sh" --no-load
plutil -lint "$ROOT/../../launchagents/ai.altasystem.external-drive-ingest.plist"
python3 "$ROOT/tests/mount_event.py"
# Exercise normal installation through bootstrap, but with a fake launchctl only.
cat > "$TMP/launchctl" <<'STUB'
#!/bin/sh
case "$1" in
  print) test -f "$HOME/loaded" ;;
  bootstrap) printf '%s\n' "$*" >> "$HOME/launchctl-calls"; touch "$HOME/loaded" ;;
  *) exit 99 ;;
esac
STUB
chmod +x "$TMP/launchctl"
export ALTA_BOOTSTRAP_LAUNCHCTL="$TMP/launchctl"
"$ROOT/scripts/install.sh"
"$ROOT/scripts/install.sh"
"$ROOT/scripts/check.sh"
test "$(wc -l < "$HOME/launchctl-calls" | tr -d ' ')" = 1
# An owner's differing plist must survive installation and fail the check.
printf '\n<!-- owner override -->\n' >> "$HOME/Library/LaunchAgents/ai.altasystem.external-drive-ingest.plist"
cp "$HOME/Library/LaunchAgents/ai.altasystem.external-drive-ingest.plist" "$TMP/owner.plist"
if "$ROOT/scripts/install.sh" --no-load > "$TMP/drift-install.log" 2>&1; then exit 1; fi
if "$ROOT/scripts/check.sh" --no-load > "$TMP/drift-check.log" 2>&1; then exit 1; fi
cmp "$TMP/owner.plist" "$HOME/Library/LaunchAgents/ai.altasystem.external-drive-ingest.plist"
echo 'PASS bootstrap installer: simulated load/check; idempotent registration; owner plist drift preserved and detected'
echo 'PASS external-drive-ingest: photo/video/audio, multiple volumes, idempotence, symlink exclusion, source preservation, install/check'
