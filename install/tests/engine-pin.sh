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
git -C "$T/upstream" -c commit.gpgSign=false commit -q --allow-empty -m pinned
pin=$(git -C "$T/upstream" rev-parse HEAD)
git -C "$T/upstream" -c commit.gpgSign=false commit -q --allow-empty -m newest
newest=$(git -C "$T/upstream" rev-parse HEAD)
git config --global "url.file://$T/upstream.insteadOf" https://github.com/altasystem-ai/alta-system-os.git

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
grep -q "Engine verified at $pin" "$T/fresh" || fail "missing exact pin receipt"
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
reject wrong-head "$clean" "$newest" "" "Existing Engine must be clean"
[ "$(git -C "$clean" rev-parse HEAD)" = "$pin" ] || fail "wrong-head checkout was modified"
git -C "$clean" remote set-url origin https://github.com/another/engine.git
reject wrong-origin "$clean" "$pin" "" "Existing Engine must be clean"
git -C "$clean" remote set-url origin https://github.com/altasystem-ai/alta-system-os.git
: > "$clean/untracked"
reject dirty "$clean" "$pin" "" "Existing Engine must be clean"
absent="$T/unavailable/engine"
reject unavailable "$absent" 1111111111111111111111111111111111111111 "" "Cannot check out Engine"
[ ! -e "$absent" ] || fail "failed fetch left a checkout"
[ -z "$(find "${absent%/*}" -name '.engine-pinned.*' -print)" ] || fail "failed fetch left a staged checkout"
printf 'PASS failed fetch leaves no install or scratch checkout\n'
