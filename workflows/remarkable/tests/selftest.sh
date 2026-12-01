#!/bin/zsh
# tests/selftest.sh (workflow remarkable of alta-system/workflows): offline, temp HOME, no device. Exit 1 on any failure.
#   install.sh into a temp link dir and skills dir; the 0.1 config moves to ~/.config/remarkable/config.json with
#   data_dir, mode 600, old file kept; a second run keeps everything; remarkable-night-writes.sh calls
#   rm-write-queue.py apply --report-dir <workspace>/memory (fake rm-write-queue.py).
set -u
ROOT=${0:A:h:h}; f=0
say() { print -r -- "$1 $2"; [[ $1 == FAIL ]] && f=$((f+1)); return 0; }
T=$(mktemp -d -t remarkable-wf-selftest); T=${T:A}; trap 'rm -rf "$T"' EXIT
H=$T/home; mkdir -p $H/.config/alta $H/skills $H/bin
print -r -- '{"folders": {"inbox": "/Inbox"}, "default": "inbox"}' > $H/.config/alta/remarkable.json; chmod 600 $H/.config/alta/remarkable.json
out=$(HOME=$H ALTA_DATA_COLLECTION= zsh $ROOT/scripts/install.sh --link-dir $H/bin --skills-dir $H/skills 2>&1); rc=$?
(( rc == 0 )) && say OK "install exit 0" || say FAIL "install rc=$rc: $out"
l=$H/bin/remarkable-night-writes.sh; [[ -L $l && ${l:A} == ${ROOT:A}/remarkable-night-writes.sh ]] && say OK "night-writes linked" || say FAIL "night-writes link"
[[ -f $H/skills/remarkable/SKILL.md && -f $H/skills/remarkable-redraw/SKILL.md ]] && say OK "skills copied" || say FAIL "skills not copied"
c=$H/.config/remarkable/config.json
[[ -f $c && $(stat -f %Lp $c) == 600 ]] && say OK "config moved, mode 600" || say FAIL "config not moved or wrong mode"
dd=$(/usr/bin/python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["data_dir"])' $c 2>&1)
[[ $dd == "~/alta_system/data_collection/remarkable" ]] && say OK "data_dir = $dd" || say FAIL "data_dir = $dd"
[[ -f $H/.config/alta/remarkable.json ]] && say OK "old config kept" || say FAIL "old config gone"
out2=$(HOME=$H zsh $ROOT/scripts/install.sh --link-dir $H/bin --skills-dir $H/skills 2>&1)
[[ $out2 == *"KEEP config"* && $out2 == *"KEEP skill remarkable-redraw"* && $out2 != *LINK\ * ]] && say OK "second run keeps everything" || say FAIL "second run: $out2"
print -r -- '#!/bin/sh
echo "ARGS $*"' > $T/fake-rwq; chmod +x $T/fake-rwq
o=$(HOME=$H RM_WRITE_QUEUE=$T/fake-rwq OPENCLAW_WORKSPACE=$T/ws $ROOT/remarkable-night-writes.sh --quiet-min 5)
[[ $o == "ARGS apply --report-dir $T/ws/memory --quiet-min 5" ]] && say OK "night-writes passes --report-dir" || say FAIL "night-writes: $o"
zsh -n $ROOT/scripts/check.sh && say OK "check.sh parses" || say FAIL "check.sh parse"
print "END selftest fail=$f"
(( f == 0 ))
