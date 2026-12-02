#!/bin/zsh
# scripts/check.sh [--install-only] [--skills-dir DIR]   (workflow google). Read-only, offline. OK/WARN/FAIL, END.
set -uo pipefail
ROOT=${0:A:h:h}
SKILLDIR=${ALTA_WORKSHOP_SKILLS:-$HOME/.openclaw/agents/main/agent/workshop-skills}
ONLY=0
while (( $# )); do case $1 in --install-only) ONLY=1 ;; --skills-dir) shift; SKILLDIR=$1 ;; esac; shift; done
fails=0
[[ -f $ROOT/skills/mail-calendar/SKILL.md ]] && print "OK skill source" || { print "FAIL skills/mail-calendar/SKILL.md missing"; fails=1; }
if [[ -d $SKILLDIR ]]; then
  diff -q $ROOT/skills/mail-calendar/SKILL.md $SKILLDIR/mail-calendar/SKILL.md >/dev/null 2>&1 \
    && print "OK skill mail-calendar installed" || print "WARN skill mail-calendar not installed or differs (scripts/install.sh)"
fi
AG=$(command -v alta-google || print $HOME/.local/bin/alta-google)
if [[ -x $AG ]]; then print "OK alta-google at $AG"
  (( ONLY )) || { $AG status >/dev/null 2>&1 && print "OK Google connected" || print "WARN Google not connected (alta-google connect)"; }
else print "WARN alta-google not linked (package google)"; fi
print END
(( fails == 0 ))
