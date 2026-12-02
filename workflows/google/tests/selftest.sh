#!/bin/zsh
# tests/selftest.sh: install.sh and check.sh of the workflow google in temp dirs (no network, no real skills dir).
set -uo pipefail
ROOT=${0:A:h:h}
T=$(mktemp -d "${TMPDIR:-/tmp}/wf-google.XXXXXX"); trap 'rm -rf $T' EXIT
export HOME=$T/home XDG_DATA_HOME=$T/data; mkdir -p $HOME $T/skills
pass=0; failn=0
t() { local n=$1; shift; if "$@" >$T/out 2>&1; then pass=$((pass+1)); print "ok   $n"; else failn=$((failn+1)); print "FAIL $n"; sed 's/^/     /' $T/out; fi }
t "install copies the skill" zsh -c "zsh $ROOT/scripts/install.sh --skills-dir $T/skills | grep -q 'COPY skill' && [[ -f $T/skills/mail-calendar/SKILL.md ]]"
t "install again keeps it" zsh -c "zsh $ROOT/scripts/install.sh --skills-dir $T/skills | grep -q 'KEEP skill'"
print changed >> $T/skills/mail-calendar/SKILL.md
t "a changed copy is archived, never deleted" zsh -c "zsh $ROOT/scripts/install.sh --skills-dir $T/skills | grep -q ARCHIVE && ls $T/data/archive/*/google/ | grep -q mail-calendar"
t "check --install-only passes" zsh $ROOT/scripts/check.sh --install-only --skills-dir $T/skills
t "missing skills dir is a note, exit 0" zsh $ROOT/scripts/install.sh --skills-dir $T/none
print "selftest: $pass passed, $failn failed"
(( failn == 0 ))
