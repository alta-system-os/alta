#!/bin/zsh
# scripts/install.sh [--dry-run] [--skills-dir DIR]   (workflow google, alta-system/workflows)
# Idempotent. The package google (installed first) links alta-google and registers its MCP server with the agent
# runtimes. This workflow adds the mail-calendar skill to the OpenClaw workshop skills dir
# ($ALTA_WORKSHOP_SKILLS, default ~/.openclaw/agents/main/agent/workshop-skills); a differing live copy is archived first.
# Exit 0 = installed, 1 = failed, 2 = bad usage.
set -euo pipefail
ROOT=${0:A:h:h}
SKILLDIR=${ALTA_WORKSHOP_SKILLS:-$HOME/.openclaw/agents/main/agent/workshop-skills}
DRY=0
while (( $# )); do
  case $1 in
    --dry-run) DRY=1 ;;
    --skills-dir) shift; SKILLDIR=${1:?--skills-dir needs a path} ;;
    -h|--help) sed -n '2,6p' $0; exit 0 ;;
    *) print -u2 "install.sh: unknown argument $1"; exit 2 ;;
  esac
  shift
done
run() { if (( DRY )); then print "  would run: $*"; else "$@"; fi }
s=mail-calendar src=$ROOT/skills/mail-calendar dst=$SKILLDIR/mail-calendar
if [[ ! -d $SKILLDIR ]]; then print "NOTE skills dir $SKILLDIR missing (no OpenClaw agent yet): skill not installed"
elif [[ -f $dst/SKILL.md ]] && diff -q $src/SKILL.md $dst/SKILL.md >/dev/null; then print "KEEP skill $s"
else
  if [[ -e $dst ]]; then
    arch=${XDG_DATA_HOME:-$HOME/.local/share}/archive/$(date +%F)/google
    print "ARCHIVE $dst to $arch/"; run mkdir -p $arch; run mv $dst $arch/$s.$(date +%H%M%S)
  fi
  print "COPY skill $s -> $dst"; run cp -R $src $dst
fi
command -v alta-google >/dev/null 2>&1 || [[ -x $HOME/.local/bin/alta-google ]] || print "NOTE alta-google not linked yet (package google)"
exit 0
