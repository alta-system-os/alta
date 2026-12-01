#!/bin/zsh
# tests/selftest.sh (workflow briefing of alta-system/workflows): offline, temp HOME, fake owner. Exit 1 on any failure.
#   1. briefing-selftest.sh: hook points of both collects (good, failing, slow, out-of-contract, missing hooks) and the
#      brief composer (section D)
#   2. alta-hook of this checkout finds the workflow's module.toml (param default with an empty owner registry)
#   3. brief-compose.py contract on every block; podcast-episode.py --help
set -u
ROOT=${0:A:h:h}; f=0
E=${ALTA_ENGINE:-$(sed -nE 's/^engine[[:space:]]*=[[:space:]]*"([^"]+)".*/\1/p' $HOME/.config/alta/system.toml 2>/dev/null | head -1)}; export ALTA_ENGINE=${~E:A}   # the checkout holding the Engine (alta-hook); resolved before HOME is swapped
export ALTA_WORKFLOWS=${ALTA_WORKFLOWS:-${ROOT:h}}   # alta-hook finds briefing/module.toml in this checkout (INTERFACE.md v1)
say() { print -r -- "$1 $2"; [[ $1 == FAIL ]] && f=$((f+1)); return 0; }
out=$(zsh $ROOT/briefing-selftest.sh 2>&1); rc=$?
(( rc == 0 )) && say OK "briefing-selftest.sh ($(print -r -- $out | grep -c '^PASS') PASS)" || { say FAIL "briefing-selftest.sh rc=$rc"; print -r -- $out | grep '^FAIL' | head -5; }
T=$(mktemp -d -t briefing-pkg-selftest); trap 'rm -rf "$T"' EXIT
mkdir -p $T/home/.local/bin $T/home/.config/alta $T/core/overlays; print -r -- fakeowner-private-word > $T/home/.config/alta/privacy-keywords.txt
print -r -- $'schema = 1\nowner = "fakeowner"' > $T/system.toml
v=$(HOME=$T/home ALTA_OS_REPO=$T/core ALTA_SYSTEM_TOML=$T/system.toml $ALTA_ENGINE/scripts/run/alta-hook param briefing journal_folder 2>&1)
[[ $v == /Alta ]] && say OK "alta-hook param briefing journal_folder = /Alta (workflow default)" || say FAIL "alta-hook param briefing journal_folder: $v"
for b in $ROOT/blocks/*(/); do
  o=$(HOME=$T/home ALTA_OS_REPO=$T/core ALTA_SYSTEM_TOML=$T/system.toml /usr/bin/python3 -I $ROOT/brief-compose.py contract $b 2>&1) \
    && say OK "contract ${b:t}" || say FAIL "contract ${b:t}: $(print -r -- $o | grep -m1 FAIL)"
done
/usr/bin/python3 -I $ROOT/podcast-episode.py --help >/dev/null 2>&1 && say OK "podcast-episode.py --help" || say FAIL "podcast-episode.py --help"
print "END selftest fail=$f"
(( f == 0 ))
