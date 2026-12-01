#!/bin/zsh
# tests/selftest.sh: install.sh, check.sh and the config-driven parts of people-digest.py in a temp HOME
# (no network, never calls wacli, never touches ~/.local, ~/.config or real watch lists).
set -uo pipefail
ROOT=${0:A:h:h}
T=$(mktemp -d /tmp/people-digest-selftest.XXXXXX); T=${T:A}
trap 'rm -rf $T' EXIT
pass=0; failn=0
t() { local name=$1; shift; if "$@" >$T/out 2>&1; then pass=$((pass+1)); print "ok   $name"; else failn=$((failn+1)); print "FAIL $name"; sed 's/^/     /' $T/out; fi }
not() { ! "$@"; }
H=$T/home; mkdir -p $H
inst() { HOME=$H zsh $ROOT/scripts/install.sh "$@"; }
chk() { HOME=$H zsh $ROOT/scripts/check.sh "$@"; }
nd() { HOME=$H WACLI_BIN=/nonexistent /usr/bin/python3 -I $ROOT/people-digest.py "$@"; }
L=$H/.local/bin/people-digest.py
C=$H/.config/alta/people-digest.json

t "check fails on an empty HOME (no link)" not chk
t "install links, notes no config and no watch list" eval 'out=$(inst) && [[ $out == *"LINK $L"* && $out == *"NOTE no config"* && $out == *"NOTE no watch list"* ]]'
t "the link points at the clone" eval '[[ -L $L && ${L:A} == $ROOT/people-digest.py ]]'
t "install twice: KEEP (idempotent)" eval 'out=$(inst) && [[ $out == *"KEEP $L"* ]]'
t "check passes once installed" chk
# config
mkdir -p $T/owner/notes
cat > $T/owner/notes/practice.md <<'EOF'
# Notes

## Daily list
1. Close people: Alice Martin, Bob et Carla Diaz
2. Other line: Zed

## Next
EOF
print -r -- "{\"watchlist\": \"$T/owner/wl.md\", \"out_root\": \"$T/owner/out\", \"dear_names\": {\"file\": \"$T/owner/notes/practice.md\", \"section\": \"Daily list\", \"item\": \"1.\"}}" > $T/owner/cfg.json
t "install --config links the owner's config" eval 'out=$(inst --config $T/owner/cfg.json) && [[ $out == *"LINK $C"* && ${C:A} == $T/owner/cfg.json ]]'
t "install --config twice: KEEP" eval 'out=$(inst --config $T/owner/cfg.json) && [[ $out == *"KEEP $C"* ]]'
t "install --config refuses a missing file" not inst --config $T/owner/nope.json
print 'not json' > $T/owner/bad.json
t "install --config refuses invalid JSON" not inst --config $T/owner/bad.json
t "dear_names reads the configured item" eval 'out=$(HOME=$H /usr/bin/python3 -I -c "import runpy; print(runpy.run_path(\"$ROOT/people-digest.py\")[\"parse_dear\"]())") && [[ $out == *Alice\ Martin*Bob*Carla\ Diaz* && $out != *Zed* ]]'
t "config paths are used (watch list, out root)" eval 'out=$(HOME=$H /usr/bin/python3 -I -c "import runpy; g=runpy.run_path(\"$ROOT/people-digest.py\"); print(g[\"WATCHLIST\"], g[\"OUT_ROOT\"])") && [[ $out == "$T/owner/wl.md $T/owner/out" ]]'
t "--social-targets runs on the configured watch list" nd --social-targets
t "a broken config stops with PEOPLE_DIGEST_ERROR" eval 'out=$(PEOPLE_DIGEST_CONFIG=$T/owner/bad.json nd --social-targets 2>&1); [[ $? -ne 0 && $out == *PEOPLE_DIGEST_ERROR* ]]'
t "check FAILs on a broken config" eval 'PEOPLE_DIGEST_CONFIG=$T/owner/bad.json HOME=$H zsh $ROOT/scripts/check.sh >/dev/null; [[ $? -ne 0 ]]'
t "without config dear_names is off" eval 'out=$(HOME=$T/empty PEOPLE_DIGEST_CONFIG=$T/none.json /usr/bin/python3 -I -c "import runpy; print(len(runpy.run_path(\"$ROOT/people-digest.py\")[\"parse_dear\"]()))") && [[ $out == 0 ]]'
t "watch-list accept writes to the configured watch list only" eval 'nd --watchlist-accept "Alice Martin" --relation amie >/dev/null && grep -q "Alice Martin" $T/owner/wl.md && [[ ! -e $H/.openclaw ]]'
# link transitions
mkdir -p $T/os/tools/people-digest && cp $ROOT/people-digest.py $T/os/tools/people-digest/ && ln -sfn $T/os/tools/people-digest/people-digest.py $L
t "check WARNs (exit 0) on the pre-extraction link" eval 'out=$(chk) && [[ $out == *"WARN"*"pre-extraction"* ]]'
t "install re-points it" eval 'out=$(inst) && [[ $out == *RELINK* ]] && [[ ${L:A} == $ROOT/people-digest.py ]]'
rm $L; print 'old copy' > $L
t "install archives a regular file, never deletes it" eval 'inst >/dev/null && [[ -L $L ]] && ls $H/.local/share/archive/*/people-digest/people-digest.py.* >/dev/null'
ln -sfn /usr/bin/true $L
t "check FAILs on a link elsewhere" not chk
t "--link-dir is honoured" eval 'inst --link-dir $T/lb >/dev/null && [[ -L $T/lb/people-digest.py ]] && chk --link-dir $T/lb >/dev/null'
mkdir -p $T/other/people-digest
cp $ROOT/people-digest.py $T/other/people-digest/
ln -sfn $T/other/people-digest/people-digest.py $L
t "check rejects an unconfigured workflow checkout" not chk
t "check accepts the configured workflows checkout" eval 'ALTA_SYSTEM_TOML=$T/none.toml ALTA_WORKFLOWS=$T/other chk'
print "selftest: $pass passed, $failn failed"
(( failn == 0 ))
