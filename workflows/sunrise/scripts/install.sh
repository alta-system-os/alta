#!/bin/zsh
# scripts/install.sh [--dry-run] [--link-dir DIR]   (workflow sunrise, alta-system/workflows)
#
# Idempotent installer, run from the folder sunrise (the alta-system/workflows clone).
# For each command of the tool:
#   link   ~/.local/bin/<command> -> <this clone>/<command>
#            KEEP    already linked here
#            RELINK  a symlink to another path (e.g. the retired pinned clone ~/alta_system/alta-system/tools/sunrise): re-pointed
#            ARCHIVE a regular file: moved to ~/.local/share/archive/<date>/sunrise/ first (never deleted)
#            LINK    no entry yet
# Then the requirements are reported (MISSING lines; nothing is installed for them, see README).
# --dry-run prints the actions and writes nothing. --link-dir overrides ~/.local/bin (tests).
# Exit 0 = installed (or nothing to do), 1 = something missing or failed, 2 = bad usage.
set -euo pipefail
ROOT=${0:A:h:h}
MODULE=sunrise
CMDS=(sunrise.py)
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

# Requirements (reported only): "name|how" pairs.
REQ_BINS=("python3|macOS (Xcode command line tools)")
for r in $REQ_BINS; do
  b=${r%%|*}; how=${r#*|}
  if command -v $b >/dev/null 2>&1 || [[ -x /opt/homebrew/bin/$b ]]; then print "KEEP requirement $b"
  else print "MISSING requirement $b: $how"; rc=1; fi
done
exit $rc
