#!/bin/zsh
# tests/selftest.sh (workflow ipad of alta-system/workflows): offline, temp HOME, no device. Exit 1 on any failure.
#   deliver contract test (tests/test_deliver_contract.py --no-render; the remarkable package clone and the briefing
#   workflow are used when present)
set -u
ROOT=${0:A:h:h}
out=$(/usr/bin/python3 -I $ROOT/tests/test_deliver_contract.py --no-render 2>&1); rc=$?
print -r -- $out | grep -E '^(FAIL|SKIP)' | head -20
print -r -- $out | tail -1
exit $rc
