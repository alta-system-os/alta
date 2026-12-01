#!/bin/zsh
# tests/selftest.sh: install.sh, check.sh and sunrise.py in a temp HOME with a fake openclaw and a fake alta-hook
# (no network, never touches ~/.local or the real location cache).
set -uo pipefail
ROOT=${0:A:h:h}
T=$(mktemp -d /tmp/sunrise-selftest.XXXXXX); T=${T:A}
trap 'rm -rf $T' EXIT
pass=0; failn=0
t() { local name=$1; shift; if "$@" >$T/out 2>&1; then pass=$((pass+1)); print "ok   $name"; else failn=$((failn+1)); print "FAIL $name"; sed 's/^/     /' $T/out; fi }
not() { ! "$@"; }
H=$T/home; mkdir -p $H/.local/share/bedtime-briefing
FAKE=$T/fakebin; mkdir -p $FAKE
LOC=$H/.local/share/bedtime-briefing/location.json
# fake alta-hook: prints $T/node for "param sunrise node" and records ALTA_TOOL_DIRS
print -r -- "#!/bin/sh
[ \"\$1 \$2 \$3\" = 'param sunrise node' ] || exit 64
echo \"\$ALTA_TOOL_DIRS\" > $T/tooldirs; cat $T/node 2>/dev/null; exit 0" > $FAKE/alta-hook
# fake openclaw: answers with $T/fix for the node in $T/node, records the args
print -r -- "#!/bin/sh
echo \"\$*\" > $T/oc-args; [ -f $T/fix ] && cat $T/fix || exit 1" > $FAKE/openclaw
chmod +x $FAKE/*
ENVS=(HOME=$H PATH=$FAKE:/usr/bin:/bin)
inst() { env $ENVS zsh $ROOT/scripts/install.sh "$@"; }
chk() { env $ENVS zsh $ROOT/scripts/check.sh "$@"; }
sr() { env $ENVS TZ=UTC /usr/bin/python3 -I $ROOT/sunrise.py "$@"; }
L=$H/.local/bin/sunrise.py

t "check fails on an empty HOME" not chk
t "install links the command and exits 0" eval 'inst && [[ -L $L && ${L:A} == $ROOT/sunrise.py ]]'
t "install again: KEEP (idempotent)" eval 'out=$(inst) && [[ $out == *"KEEP $L"* ]]'
t "check still fails without a cached place" eval 'out=$(chk); [[ $? -ne 0 && $out == *"cached place"*missing* ]]'
# London, 2026-06-21: NOAA sunrise 04:43 / sunset 21:21 BST (Europe/London)
print '{"name": "London", "lat": 51.5074, "lon": -0.1278, "tz": "Europe/London"}' > $LOC
t "check passes once installed with a cached place (WARN: no node)" eval 'out=$(chk) && [[ $out == *"WARN no phone node"* ]]'
mkdir -p $T/os/tools/sunrise && cp $ROOT/sunrise.py $T/os/tools/sunrise/ && ln -sfn $T/os/tools/sunrise/sunrise.py $L
t "check WARNs (exit 0) on the pre-extraction link" eval 'out=$(chk) && [[ $out == *"WARN"*"pre-extraction"* ]]'
t "install re-points it" eval 'out=$(inst) && [[ $out == *RELINK* && ${L:A} == $ROOT/sunrise.py ]]'
rm $T/os/tools/sunrise/sunrise.py; ln -sfn $T/os/tools/sunrise/sunrise.py $L
t "check FAILs on a dangling link (copy removed at merge)" not chk
inst >/dev/null

t "cached place, no node: known London midsummer times in the place's tz" eval 'out=$(sr 2026-06-21) && [[ $out == "SUNRISE 2026-06-21 04:4"[2-4]" sunset 21:2"[0-2]" place=London source=config" ]]'
t "no node: openclaw is never called" eval '[[ ! -e $T/oc-args ]]'
print -n 'node-abc123' > $T/node
print '{"location": {"latitude": 13.756, "longitude": 100.502}}' > $T/fix
t "node from alta-hook: phone fix used, source=phone" eval 'out=$(sr 2026-06-21) && [[ $out == *"place=current position source=phone"* ]]'
t "alta-hook got this clone's parent in ALTA_TOOL_DIRS; openclaw got --node" eval '[[ $(<$T/tooldirs) == ${ROOT:h} && $(<$T/oc-args) == "nodes location get --node node-abc123 --json" ]]'
t "the phone fix rewrote the cache and kept tz" eval '/usr/bin/python3 -I -c "import json,sys; d=json.load(open(sys.argv[1])); assert d[\"lat\"]==13.756 and d[\"tz\"]==\"Europe/London\" and d[\"name\"]==\"last phone fix\"" $LOC'
t "SUNRISE_NODE wins over alta-hook" eval 'rm -f $T/tooldirs; env $ENVS SUNRISE_NODE=other-node /usr/bin/python3 -I $ROOT/sunrise.py 2026-06-21 >/dev/null && [[ ! -e $T/tooldirs && $(<$T/oc-args) == *"--node other-node"* ]]'
t "a malformed node value is ignored (no openclaw call)" eval 'rm -f $T/oc-args; env $ENVS "SUNRISE_NODE=bad node;rm" /usr/bin/python3 -I $ROOT/sunrise.py 2026-06-21 >/dev/null && [[ ! -e $T/oc-args ]]'
rm $T/fix
t "phone fails: falls back to the cache" eval 'out=$(sr 2026-06-21) && [[ $out == *"source=config"* ]]'
print '{"name": "Svalbard", "lat": 78.22, "lon": 15.65, "tz": "Arctic/Longyearbyen"}' > $LOC
t "polar day: SUNRISE_UNKNOWN, exit 0" eval 'out=$(sr 2026-06-21) && [[ $out == "SUNRISE_UNKNOWN polar day/night" ]]'
rm $LOC $T/node
t "no place at all: SUNRISE_UNKNOWN no location, exit 0" eval 'out=$(sr 2026-06-21) && [[ $out == "SUNRISE_UNKNOWN no location"* ]]'
print '{"name": "NoTz", "lat": 0.0, "lon": 0.0}' > $LOC
t "no tz in the place: local time (TZ=UTC here), equator ~06:0x" eval 'out=$(sr 2026-03-20) && [[ $out == "SUNRISE 2026-03-20 06:0"* ]]'
t "default date: today or tomorrow" eval 'out=$(sr) && d=$(TZ=UTC date +%F) && d2=$(TZ=UTC date -v+1d +%F) && [[ $out == "SUNRISE $d "* || $out == "SUNRISE $d2 "* ]]'
print "selftest: $pass passed, $failn failed"
(( failn == 0 ))
