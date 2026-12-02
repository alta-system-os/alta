#!/bin/bash
# Assemble the pinned upstream Electron runtime locally. No npm, DMG or Developer ID.
#   launch.sh READY_JSON   the installer: open on its running server (the film), then the app keeps going on its own
#   launch.sh              build and open the standalone app (its own local server; the film once, then the team)
# ALTA_APP_DEST: where to put the bundle (default /Applications/Alta.app, so Finder, Spotlight and Launchpad list it;
# ~/Applications/Alta.app when /Applications is not writable; tests use a scratch folder).
# ALTA_APP_NO_OPEN=1: build only. ALTA_APP_DATA (+ ALTA_APP_CHAT): a demo build that never uses ~/.config/alta.
set -eu
ROOT="$(cd "$(dirname "$0")" && pwd)"
SRC="$(cd "$ROOT/../.." && pwd)"   # repo root, or the installer's unpacked payload (same layout)
READY="${1:-}"
VERSION=45.5.0
case "$(uname -m)" in
  arm64) ARCH=arm64; SHA=00d345b061064de7e6e2c02bec7ffa1adb7ef488fe4b673bd8ad3e059a182245 ;;
  x86_64) ARCH=x64; SHA=9ce4b0e25ce95e743b2d8f04ebfbfd76027060ff8b47829de22334fbdbdd4cc4 ;;
  *) exit 1 ;;
esac
if [ -n "${ALTA_APP_DEST:-}" ]; then DEST="$ALTA_APP_DEST"
elif [ -w /Applications ]; then DEST=/Applications/Alta.app
else DEST="$HOME/Applications/Alta.app"; fi
OLD=""   # an earlier Alta build in ~/Applications: moved to the Trash once the new one is in place (one Alta, not two)
if [ -z "${ALTA_APP_DEST:-}" ] && [ "$DEST" = /Applications/Alta.app ] && [ -f "$HOME/Applications/Alta.app/Contents/Resources/alta-onboarding.marker" ]; then
  OLD="$HOME/Applications/Alta.app"
fi
CACHE="$HOME/Library/Caches/alta-onboarding"
mkdir -p "$CACHE" "$(dirname "$DEST")"
TMP="$(mktemp -d "$CACHE/build.XXXXXX")"
CHILD=""
cleanup() { [ -z "$CHILD" ] || kill "$CHILD" 2>/dev/null || :; rm -rf "$TMP"; }
trap cleanup EXIT
trap 'exit 130' INT TERM
ZIP="$CACHE/electron-v$VERSION-darwin-$ARCH.zip"
valid_zip() { [ -f "$ZIP" ] && [ "$(shasum -a 256 "$ZIP" | cut -d ' ' -f 1)" = "$SHA" ]; }
if ! valid_zip; then
  curl --fail --silent --show-error --location --proto '=https' --tlsv1.2 --connect-timeout 10 --max-time 180 \
    "https://github.com/electron/electron/releases/download/v$VERSION/electron-v$VERSION-darwin-$ARCH.zip" -o "$TMP/electron.zip" &
  CHILD=$!; wait "$CHILD"; CHILD=""
  [ "$(shasum -a 256 "$TMP/electron.zip" | cut -d ' ' -f 1)" = "$SHA" ] || exit 1
  mv "$TMP/electron.zip" "$ZIP"
fi
# Never replace an unrelated app. Existing Alta builds are backed up, not deleted.
if [ -e "$DEST" ] && [ ! -f "$DEST/Contents/Resources/alta-onboarding.marker" ]; then exit 1; fi
/usr/bin/ditto -x -k "$ZIP" "$TMP/unpacked"
APP="$TMP/unpacked/Electron.app"
RES="$APP/Contents/Resources"
mkdir -p "$RES/app"
cp "$ROOT/main.cjs" "$ROOT/package.json" "$RES/app/"
# The local site the app serves on its own: server, film (with its voice lines), the team and dashboard page.
mkdir -p "$RES/app/site/journey/voice" "$RES/app/site/app"
cp "$SRC/install/onboarding/server.py" "$SRC/install/onboarding/qr.py" "$RES/app/site/"
cp "$SRC/install/onboarding/journey/index.html" "$RES/app/site/journey/"
cp "$SRC/install/onboarding/app/app.html" "$RES/app/site/app/"
for f in "$SRC"/install/onboarding/journey/voice/n*.mp3; do [ ! -f "$f" ] || cp "$f" "$RES/app/site/journey/voice/"; done
# A demo build (demo.sh) keeps its scratch data and demo replies even when the app later runs its own server.
if [ -n "${ALTA_APP_DATA:-}" ]; then
  python3 -c 'import json,sys; json.dump({"data": sys.argv[2], "chat": sys.argv[3]}, open(sys.argv[1], "w"))' \
    "$RES/app/config.json" "$ALTA_APP_DATA" "${ALTA_APP_CHAT:-demo}"
fi
if [ -n "$READY" ]; then
python3 - "$READY" "$RES/app/launch.json" <<'PYTHON'
import json, os, sys
source, target = sys.argv[1:]
with open(source) as f:
    launch = json.load(f)
launch['receipt'] = os.path.abspath(source) + '.opened'
with open(target, 'w') as f:
    json.dump(launch, f)
os.chmod(target, 0o600)
PYTHON
rm -f "$READY.opened"
fi
printf '%s\n' "$VERSION" > "$RES/alta-onboarding.marker"
# Custom galaxy icon, no Electron branding in the Dock.
mkdir -p "$TMP/alta.iconset"
for n in 16 32 128 256 512; do
  sips -z "$n" "$n" "$ROOT/icon.png" --out "$TMP/alta.iconset/icon_${n}x${n}.png" >/dev/null
  n2=$((n * 2)); sips -z "$n2" "$n2" "$ROOT/icon.png" --out "$TMP/alta.iconset/icon_${n}x${n}@2x.png" >/dev/null
done
iconutil -c icns "$TMP/alta.iconset" -o "$RES/alta.icns"
/usr/libexec/PlistBuddy -c 'Set :CFBundleName Alta' "$APP/Contents/Info.plist"
/usr/libexec/PlistBuddy -c 'Set :CFBundleDisplayName Alta' "$APP/Contents/Info.plist" 2>/dev/null || /usr/libexec/PlistBuddy -c 'Add :CFBundleDisplayName string Alta' "$APP/Contents/Info.plist"
/usr/libexec/PlistBuddy -c 'Set :CFBundleIdentifier ai.altasystem.onboarding' "$APP/Contents/Info.plist"
/usr/libexec/PlistBuddy -c 'Set :CFBundleIconFile alta.icns' "$APP/Contents/Info.plist"
xattr -dr com.apple.quarantine "$APP" 2>/dev/null || :
codesign --force --deep -s - "$APP" >/dev/null 2>&1
codesign --verify --deep "$APP" >/dev/null 2>&1
if [ -e "$DEST" ]; then
  mkdir -p "$HOME/.Trash"
  mv "$DEST" "$HOME/.Trash/Alta-onboarding-$(date +%Y%m%d-%H%M%S)-$$.app"
fi
mv "$APP" "$DEST"
if [ -n "$OLD" ]; then mkdir -p "$HOME/.Trash"; mv "$OLD" "$HOME/.Trash/Alta-onboarding-$(date +%Y%m%d-%H%M%S)-$$-old.app" 2>/dev/null || :; fi
[ "${ALTA_APP_NO_OPEN:-}" != 1 ] || exit 0
/usr/bin/open -n "$DEST"
[ -n "$READY" ] || exit 0
# Opening a bundle is not proof the renderer loaded. Require the shell's receipt.
for ((i=0; i<100; i++)); do
  [ ! -f "$READY.opened" ] || exit 0
  sleep .1
done
exit 1
