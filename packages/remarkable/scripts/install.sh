#!/bin/zsh
# scripts/install.sh [--dry-run] [--link-dir DIR]   (package remarkable)
#
# Idempotent installer, run from the package's clone (any folder):
#   link    ~/.local/bin/<cmd> -> <this clone>/<cmd> for each command of CMDS below
#             KEEP    already linked here
#             RELINK  a symlink to another path (e.g. the pre-extraction copy in an OS repo): re-pointed
#             ARCHIVE a regular file: moved to ~/.local/share/archive/<date>/remarkable/ first (never deleted)
#             LINK    no entry yet
# The config (~/.config/remarkable/config.json, mode 600) is never written here: a NOTE says how to create it. --dry-run prints the actions and writes nothing.
# Exit 0 = installed (or nothing to do), 1 = something missing or failed, 2 = bad usage.
set -euo pipefail
ROOT=${0:A:h:h}
ID=remarkable
CMDS=(rm-deliver rm-watch.py rm-pull-annotations.py rm-redraw.py rm-append-lines.py rm-write-queue.py rm-new-notebook.py rm-send.py)
LINKDIR=$HOME/.local/bin
DRY=0
while (( $# )); do
  case $1 in
    --dry-run) DRY=1 ;;
    --link-dir) shift; LINKDIR=${1:?--link-dir needs a path} ;;
    -h|--help) sed -n '2,12p' $0; exit 0 ;;
    *) print -u2 "install.sh: unknown argument $1"; exit 2 ;;
  esac
  shift
done
run() { if (( DRY )); then print "  would run: $*"; else "$@"; fi }
ARCH=$HOME/.local/share/archive/$(date +%F)/$ID
rc=0

link_one() {   # link_one <src> <name>
  local src=$1 link=$LINKDIR/$2
  [[ -x $src ]] || { print "FAIL $src missing or not executable"; rc=1; return; }
  if [[ -L $link ]]; then
    if [[ ${link:A} == ${src:A} ]]; then print "KEEP $link -> $src"
    else print "RELINK $link: $(readlink $link) -> $src"; run ln -sfn $src $link; fi
  elif [[ -e $link ]]; then
    print "ARCHIVE $link (regular file) to $ARCH/, then LINK -> $src"
    run mkdir -p $ARCH; run mv $link $ARCH/$2.$(date +%H%M%S); run ln -s $src $link
  else
    print "LINK $link -> $src"; run mkdir -p $LINKDIR; run ln -s $src $link
  fi
}

for c in $CMDS; do link_one $ROOT/$c $c; done

cfg=$HOME/.config/remarkable/config.json
if [[ -f $cfg ]]; then print "KEEP config $cfg"
else print "NOTE no config yet: cp $ROOT/config/config.json.example $cfg, fill it in, chmod 600 (rm-send.py and rm-deliver put are off until then)"; fi

exit $rc
