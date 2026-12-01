#!/bin/bash
# Assemble the pinned upstream Electron runtime locally. No npm, DMG or Developer ID.
set -eu
ROOT="$(cd "$(dirname "$0")" && pwd)"
READY="$1"
VERSION=45.5.0
case "$(uname -m)" in
  arm64) ARCH=arm64; SHA=00d345b061064de7e6e2c02bec7ffa1adb7ef488fe4b673bd8ad3e059a182245 ;;
  x86_64) ARCH=x64; SHA=9ce4b0e25ce95e743b2d8f04ebfbfd76027060ff8b47829de22334fbdbdd4cc4 ;;
  *) exit 1 ;;
esac
DEST="$HOME/Applications/Alta.app"
CACHE="$HOME/Library/Caches/alta-onboarding"
mkdir -p "$CACHE" "$HOME/Applications"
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
/usr/bin/open -n "$DEST"
# Opening a bundle is not proof the renderer loaded. Require the shell's receipt.
for ((i=0; i<100; i++)); do
  [ ! -f "$READY.opened" ] || exit 0
  sleep .1
done
exit 1
