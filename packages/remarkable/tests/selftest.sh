#!/bin/zsh
# tests/selftest.sh (package remarkable): offline, no tablet, no network. Exit 1 on any failure.
#   rm-send.py selftest (temp dir, fake rmapi); rm-deliver --help; every script compiles; standalone (R-058): no
#   OpenClaw or Alta path in the code
set -u
ROOT=${0:A:h:h}; f=0
say() { print -r -- "$1 $2"; [[ $1 == FAIL ]] && f=$((f+1)); return 0; }
out=$(/usr/bin/python3 -I $ROOT/rm-send.py selftest 2>&1) && say OK "rm-send.py selftest ($(print -r -- $out | grep -c '^OK') OK)" || { say FAIL "rm-send.py selftest"; print -r -- $out | grep FAIL | head -5; }
for s in $ROOT/rm-*; do
  /usr/bin/python3 -I -c 'import sys; compile(open(sys.argv[1]).read(), sys.argv[1], "exec")' $s 2>/dev/null && say OK "${s:t} compiles" || say FAIL "${s:t} does not compile"
done
/usr/bin/python3 -I $ROOT/rm-deliver --help >/dev/null 2>&1; rc=$?; (( rc == 0 || rc == 64 )) && say OK "rm-deliver --help" || say FAIL "rm-deliver --help rc=$rc"
hits=$(grep -nE '\.openclaw|alta_system|\.config/alta|ALTA_' $ROOT/rm-* $ROOT/scripts/*.sh 2>/dev/null)
[[ -z $hits ]] && say OK "standalone: no OpenClaw or Alta path" || { say FAIL "standalone: Alta or OpenClaw path"; print -r -- $hits | head -5; }
hits=$(grep -nE '~/\.local/bin|\$HOME/\.local/bin|"\.local/bin' $ROOT/rm-* $ROOT/config/*.example 2>/dev/null)
[[ -z $hits ]] && say OK "no hard-coded user bin path (rmapi: config, PATH, then the XDG user bin dir)" || { say FAIL "hard-coded user bin path"; print -r -- $hits | head -5; }
# check.sh on a fresh HOME: not installed and not configured = WARN only, exit 0
T=$(mktemp -d); out=$(HOME=$T zsh $ROOT/scripts/check.sh --no-selftest 2>&1); rc=$?
(( rc == 0 )) && ! print -r -- $out | grep -q '^FAIL' && print -r -- $out | grep -q 'WARN .*not installed yet' \
  && say OK "check.sh on a fresh HOME: WARN only (not installed, not configured)" || { say FAIL "check.sh on a fresh HOME rc=$rc"; print -r -- $out | grep FAIL | head -3; }
mkdir -p $T/bin; HOME=$T zsh $ROOT/scripts/install.sh --link-dir $T/bin >/dev/null 2>&1
out=$(HOME=$T zsh $ROOT/scripts/check.sh --link-dir $T/bin --no-selftest 2>&1); rc=$?
(( rc == 0 )) && [[ $(print -r -- $out | grep -c '^OK .* -> clone') -ge 8 ]] && say OK "install.sh then check.sh: 8 links into the clone" || say FAIL "install.sh then check.sh rc=$rc"
ln -sfn $T/nowhere $T/bin/rm-watch.py; HOME=$T zsh $ROOT/scripts/check.sh --link-dir $T/bin --no-selftest >/dev/null 2>&1 && say FAIL "dangling link not reported" || say OK "dangling link = FAIL"
rm -rf $T
print "END selftest fail=$f"
(( f == 0 ))
