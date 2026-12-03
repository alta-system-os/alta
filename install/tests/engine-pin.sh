#!/bin/bash
# Exercise the real installer helpers with two commits in a file:// Git fixture. No network or install.
set -eu
cd "$(dirname "$0")/../.." || exit 1
ROOT=$PWD
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
case "$T" in /*) ;; *) exit 1 ;; esac
mkdir "$T/home" "$T/upstream"
export HOME="$T/home" GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL="$T/home/.gitconfig"
export GIT_CONFIG_COUNT=0
unset GIT_CONFIG_PARAMETERS GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_COMMON_DIR
GIT_ALLOW_PROTOCOL=file; export GIT_ALLOW_PROTOCOL
git config --global user.email tester@example.invalid
git config --global user.name "Installer offline test"
git init -q "$T/upstream"
printf 'v1\n' > "$T/upstream/README"; git -C "$T/upstream" add README
git -C "$T/upstream" -c commit.gpgSign=false commit -q -m pinned
pin=$(git -C "$T/upstream" rev-parse HEAD)
printf 'v2\n' > "$T/upstream/README"
git -C "$T/upstream" -c commit.gpgSign=false commit -q -am newest
newest=$(git -C "$T/upstream" rev-parse HEAD)
git config --global "url.file://$T/upstream.insteadOf" https://github.com/alta-system-os/alta.git

{
  printf '%s\n' 'set -u' 'die() { echo "FAIL $*" >&2; exit 1; }' 'ok() { echo "OK $*"; }'
  awk '/^# ---------- Client pilot release ----------/{p=1} /^# Idempotent block/{p=0} p' "$ROOT/install.sh"
  printf '%s\n' 'engine_pin_install'
} > "$T/probe.sh"

fail() { printf 'Test failed: %s\n' "$*" >&2; exit 1; }
clean="$T/client/engine"
ALTA_ENGINE_SHA="$pin" ENGINE_DIR="$clean" bash "$T/probe.sh" > "$T/fresh"
[ "$(git -C "$clean" rev-parse HEAD)" = "$pin" ] || fail "fresh checkout did not use approved commit"
! git -C "$clean" symbolic-ref -q HEAD >/dev/null || fail "fresh Engine must be detached"
grep -q "Alta System OS verified at $pin" "$T/fresh" || fail "missing exact pin receipt"
printf 'PASS fresh install uses approved SHA, not default branch\n'

# No fetch required for an exact clean rerun. A foreign Git context must not redirect verification.
GIT_ALLOW_PROTOCOL=none GIT_DIR="$T/upstream/.git" GIT_WORK_TREE="$T/upstream" \
  ALTA_ENGINE_SHA="$pin" ENGINE_DIR="$clean" bash "$T/probe.sh" >/dev/null
printf 'PASS clean pinned rerun does not fetch and ignores inherited Git working-tree context\n'

reject() {
  local name=$1 target=$2 pinarg=$3 selection=$4 expected=$5
  if ALTA_ENGINE_SHA="$pinarg" ALTA_WITH="$selection" ENGINE_DIR="$target" bash "$T/probe.sh" >"$T/$name.log" 2>&1; then
    fail "$name unexpectedly succeeded"
  fi
  grep -Fq "$expected" "$T/$name.log" || { cat "$T/$name.log"; fail "$name missing failure context"; }
  printf 'PASS %s\n' "$name"
}
reject floating "$T/floating/engine" main "" "full 40-character"
reject unpinned-selection "$T/unpinned/engine" "" ipad "requires an approved"
reject invalid-selection "$T/invalid/engine" "$pin" "ipad,,briefing" "comma-separated list"
head_is() { [ "$(git -C "$clean" rev-parse HEAD)" = "$1" ] || fail "$2"; }

# Upgrade: a clean earlier install (shallow, detached at the old pin) moves to the new pin, detached like a fresh one.
ALTA_ENGINE_SHA="$newest" ENGINE_DIR="$clean" bash "$T/probe.sh" > "$T/upgrade"
head_is "$newest" "upgrade did not move to the new pin"
! git -C "$clean" symbolic-ref -q HEAD >/dev/null || fail "upgraded Engine must be detached"
grep -q "Alta System OS moved from ${pin:0:7} to ${newest:0:7}" "$T/upgrade" || fail "missing move receipt"
grep -q "Alta System OS verified at $newest" "$T/upgrade" || fail "missing pin receipt after upgrade"
printf 'PASS clean older checkout moves to the new pin, detached\n'
ALTA_ENGINE_SHA="$pin" ENGINE_DIR="$clean" bash "$T/probe.sh" > "$T/back"
head_is "$pin" "moving back to an older approved pin failed"
printf 'PASS clean checkout moves back to an older pin that is on origin\n'

# Ignored files (caches) do not block a move.
printf 'cache\n' > "$clean/.git/info/exclude"; mkdir "$clean/cache"; : > "$clean/cache/x"
ALTA_ENGINE_SHA="$newest" ENGINE_DIR="$clean" bash "$T/probe.sh" >/dev/null
head_is "$newest" "ignored files blocked the move"
[ -e "$clean/cache/x" ] || fail "ignored file lost in the move"
ALTA_ENGINE_SHA="$pin" ENGINE_DIR="$clean" bash "$T/probe.sh" >/dev/null
printf 'PASS ignored files neither block nor get lost\n'

git -C "$clean" remote set-url origin https://github.com/another/engine.git
reject wrong-origin "$clean" "$newest" "" "Existing Alta System OS checkout must be clean"
head_is "$pin" "wrong-origin checkout was modified"
reject wrong-origin-same-pin "$clean" "$pin" "" "Existing Alta System OS checkout must be clean"
git -C "$clean" remote set-url origin https://github.com/alta-system-os/alta.git

printf 'mine\n' > "$clean/README"
reject modified "$clean" "$newest" "" "has local changes: README. Nothing was changed. Commit or stash"
head_is "$pin" "modified checkout was moved"
[ "$(cat "$clean/README")" = mine ] || fail "modified file was overwritten"
git -C "$clean" add README
reject staged "$clean" "$newest" "" "has local changes: README"
reject dirty-same-pin "$clean" "$pin" "" "has local changes: README"
git -C "$clean" reset -q --hard
: > "$clean/untracked"; : > "$clean/untracked2"
reject untracked "$clean" "$newest" "" "has local changes: untracked (and 1 more)"
head_is "$pin" "untracked checkout was moved"
rm "$clean/untracked" "$clean/untracked2"

# A local commit on the detached HEAD is not on origin: moving away would orphan it.
git -C "$clean" -c commit.gpgSign=false commit -q --allow-empty -m local
mine=$(git -C "$clean" rev-parse HEAD)
reject local-commit "$clean" "$newest" "" "local commits would be lost. Nothing was changed."
head_is "$mine" "checkout with a local commit was moved"
git -C "$clean" checkout -q --detach "$pin"

reject upgrade-unavailable "$clean" 1111111111111111111111111111111111111111 "" "Cannot download Alta System OS"
head_is "$pin" "failed upgrade fetch moved the checkout"
ALTA_ENGINE_SHA="$pin" ENGINE_DIR="$clean" bash "$T/probe.sh" >/dev/null || fail "checkout unusable after refusals"
printf 'PASS refusals leave the checkout as it was\n'

# An earlier unpinned install (ALTA_ENGINE_SHA= clones the default branch): a full clone on main moves to the pin, detached,
# and its branch stays.
cloned="$T/cloned/engine"
git clone -q https://github.com/alta-system-os/alta.git "$cloned"
branch=$(git -C "$cloned" symbolic-ref --short HEAD)
ALTA_ENGINE_SHA="$pin" ENGINE_DIR="$cloned" bash "$T/probe.sh" >/dev/null
[ "$(git -C "$cloned" rev-parse HEAD)" = "$pin" ] || fail "branch checkout did not move to the pin"
! git -C "$cloned" symbolic-ref -q HEAD >/dev/null || fail "moved branch checkout must be detached"
[ "$(git -C "$cloned" rev-parse "$branch")" = "$newest" ] || fail "moving to the pin changed the cloned branch"
printf 'PASS full clone on a branch moves to the pin and keeps its branch\n'
absent="$T/unavailable/engine"
reject unavailable "$absent" 1111111111111111111111111111111111111111 "" "Cannot download Alta System OS"
[ ! -e "$absent" ] || fail "failed fetch left a checkout"
[ -z "$(find "${absent%/*}" -name '.engine-pinned.*' -print)" ] || fail "failed fetch left a staged checkout"
printf 'PASS failed fetch leaves no install or scratch checkout\n'

# The old path (.../engine) of an earlier install moves to .../os and stays as a symlink; anything else stays put.
{
  printf '%s\n' 'set -u' 'die() { echo "FAIL $*" >&2; exit 1; }' 'ok() { echo "OK $*"; }' 'warn() { echo "WARN $*"; }'
  awk '/^# ---------- Client pilot release ----------/{p=1} /^# Idempotent block/{p=0} p' "$ROOT/install.sh"
  awk '/^ENGINE_DIR="\$HOME\/alta_system\/alta-system\/os"$/{p=1} /^if \[ -n "\$ENGINE_SHA" \]; then$/{p=0} p' "$ROOT/install.sh" \
    | grep -v '^step '
  printf '%s\n' 'exit 0'
} > "$T/legacy.sh"
grep -q 'LEGACY_ENGINE_DIR=' "$T/legacy.sh" || fail "legacy move slice not found"
base="$HOME/alta_system/alta-system"; mkdir -p "$base"
git clone -q https://github.com/alta-system-os/alta.git "$base/engine"
bash "$T/legacy.sh" > "$T/legacy" || fail "legacy move failed"
[ -d "$base/os/.git" ] && [ -L "$base/engine" ] && [ "$(readlink "$base/engine")" = os ] || fail "old checkout not moved to os with a symlink"
grep -q 'OK moved' "$T/legacy" || fail "missing move receipt"
bash "$T/legacy.sh" > "$T/legacy2" && ! grep -q 'moved' "$T/legacy2" || fail "second run must not move again"
printf 'PASS old engine path moves to os and stays as a symlink\n'
trash_dir="$T/trash"; mkdir "$trash_dir"; mv "$base/os" "$base/engine" "$trash_dir/"
git init -q "$base/engine"; git -C "$base/engine" remote add origin https://example.invalid/other.git
git -C "$base/engine" -c commit.gpgSign=false commit -q --allow-empty -m other
bash "$T/legacy.sh" > "$T/legacy3"
[ -d "$base/engine/.git" ] && [ ! -L "$base/engine" ] && [ ! -e "$base/os" ] || fail "another repository at the old path must stay"
printf 'PASS another repository at the old engine path is left alone\n'
