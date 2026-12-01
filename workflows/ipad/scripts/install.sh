#!/bin/zsh
# scripts/install.sh [--dry-run] [--link-dir DIR]   (workflow ipad, alta-system/workflows)
#
# Idempotent installer, run from the folder ipad (the alta-system/workflows clone).
# For each command of the tool:
#   link   ~/.local/bin/<command> -> <this clone>/<command>
#            KEEP    already linked here
#            RELINK  a symlink to another path (the retired package clone ~/alta_system/alta-system/packages/ipad, or OS repo tools/ipad): re-pointed
#            ARCHIVE a regular file: moved to ~/.local/share/archive/<date>/ipad/ first (never deleted)
#            LINK    no entry yet
# Then the requirements are reported (MISSING lines; nothing is installed for them, see README).
# --dry-run prints the actions and writes nothing. --link-dir overrides ~/.local/bin (tests).
# Exit 0 = installed (or nothing to do), 1 = something missing or failed, 2 = bad usage.
set -euo pipefail
ROOT=${0:A:h:h}
MODULE=ipad
CMDS=(ipad-deliver)
LINKDIR=$HOME/.local/bin
DRY=0
while (( $# )); do
  case $1 in
    --dry-run) DRY=1 ;;
    --link-dir) shift; LINKDIR=${1:?--link-dir needs a path} ;;
    -h|--help) sed -n '2,13p' $0; exit 0 ;;
    *) print -u2 "install.sh: unknown argument $1"; exit 2 ;;
  esac
  shift
done
run() { if (( DRY )); then print "  would run: $*"; else "$@"; fi }
rc=0

for CMD in $CMDS; do
  src=$ROOT/$CMD
  [[ -x $src ]] || { print "FAIL $src missing or not executable"; rc=1; continue; }
  link=$LINKDIR/$CMD
  if [[ -L $link ]]; then
    if [[ ${link:A} == ${src:A} ]]; then
      print "KEEP $link -> $src"
    else
      print "RELINK $link: $(readlink $link) -> $src"
      run ln -sfn $src $link
    fi
  elif [[ -e $link ]]; then
    arch=$HOME/.local/share/archive/$(date +%F)/$MODULE
    print "ARCHIVE $link (regular file) to $arch/, then LINK -> $src"
    run mkdir -p $arch
    run mv $link $arch/$CMD.$(date +%H%M%S)
    run ln -s $src $link
  else
    print "LINK $link -> $src"
    run mkdir -p $LINKDIR
    run ln -s $src $link
  fi
done

# Requirements (reported only).
[[ -x /usr/bin/brctl ]] && print "KEEP requirement /usr/bin/brctl" || print "MISSING requirement /usr/bin/brctl (macOS iCloud Drive)"
[[ -d "$HOME/Library/Mobile Documents/com~apple~CloudDocs" ]] && print "KEEP requirement iCloud Drive" || print "NOTE iCloud Drive folder missing (sign in to iCloud, turn on iCloud Drive)"
exit $rc
