#!/bin/zsh
# scripts/install.sh [--dry-run] [--skills-dir DIR] [--no-skills] [--no-pages]   (workflow rhythms, alta-system/workflows)
#
# Idempotent installer, run from the folder rhythms:
#   engine  the clock is the Engine's: ~/.local/bin/alta-rhythm (linked at S4). Missing: FAIL (Engine too old), nothing
#           else is written.
#   skills  skills/<name>/ copied into the OpenClaw workshop skills dir ($ALTA_WORKSHOP_SKILLS, default
#           ~/.openclaw/agents/main/agent/workshop-skills)
#             KEEP    the live copy is identical
#             ARCHIVE a differing live copy is moved to ~/.local/share/archive/<date>/rhythms/skills/ first (never deleted)
#             COPY    no live copy yet
#           --no-skills skips them. With the skills in place, the Engine's automation "Daemon · rhythm" (created
#           disabled by alta-bootstrap M3) starts firing once the owner or main enables it.
#   pages   `alta-rhythm pages`: the live clock and the explainer page next to the galaxy page
#           (~/.local/share/galaxy/site/rhythms.html, universe.html). --no-pages skips them.
# --dry-run prints the actions and writes nothing. Exit 0 = installed (or nothing to do), 1 = something missing or
# failed, 2 = bad usage.
set -euo pipefail
ROOT=${0:A:h:h}
ID=rhythms
SKILLS=(rhythms rhythm-planning rhythm-checkin rhythm-scorecard rhythm-cleanup rhythm-quarterly rhythm-charter)
SKILLDIR=${ALTA_WORKSHOP_SKILLS:-$HOME/.openclaw/agents/main/agent/workshop-skills}
RHYTHM=${ALTA_RHYTHM_BIN:-$HOME/.local/bin/alta-rhythm}
DRY=0 NOSKILLS=0 NOPAGES=0
while (( $# )); do
  case $1 in
    --dry-run) DRY=1 ;;
    --skills-dir) shift; SKILLDIR=${1:?--skills-dir needs a path} ;;
    --no-skills) NOSKILLS=1 ;;
    --no-pages) NOPAGES=1 ;;
    -h|--help) sed -n '2,18p' $0; exit 0 ;;
    *) print -u2 "install.sh: unknown argument $1"; exit 2 ;;
  esac
  shift
done
run() { if (( DRY )); then print "  would run: $*"; else "$@"; fi }
ARCH=$HOME/.local/share/archive/$(date +%F)/$ID
rc=0

if [[ ! -x $RHYTHM ]]; then
  print "FAIL $RHYTHM missing: the rhythms workflow needs an Engine with alta-rhythm (alta-bootstrap apply links it at S4)"
  exit 1
fi
print "KEEP $RHYTHM -> ${RHYTHM:A}"

if (( NOSKILLS )); then
  print "SKIP skills (--no-skills): ${SKILLS[*]}"
elif [[ ! -d $SKILLDIR ]]; then
  print "NOTE skills dir $SKILLDIR missing (no OpenClaw agent here yet): skills not installed, the automation stays quiet"
else
  for s in $SKILLS; do
    src=$ROOT/skills/$s dst=$SKILLDIR/$s
    [[ -f $src/SKILL.md ]] || { print "FAIL $src/SKILL.md missing"; rc=1; continue; }
    if [[ -f $dst/SKILL.md ]] && diff -rq $src $dst >/dev/null 2>&1; then print "KEEP skill $s"; continue; fi
    if [[ -e $dst ]]; then
      print "ARCHIVE skill $s to $ARCH/skills/, then COPY"
      run mkdir -p $ARCH/skills; run mv $dst $ARCH/skills/$s.$(date +%H%M%S)
    else print "COPY skill $s"; fi
    run mkdir -p $dst; run cp -R $src/. $dst/
  done
fi

if (( NOPAGES )); then
  print "SKIP pages (--no-pages)"
elif (( DRY )); then
  print "  would run: $RHYTHM pages"
elif out=$($RHYTHM pages 2>&1); then
  print -r -- "${out//$'\n'/ ; }"
else
  print "WARN alta-rhythm pages failed (the checkpoints still run): ${out[-300,-1]}"
fi

exit $rc
