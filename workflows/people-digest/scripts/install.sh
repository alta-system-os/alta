#!/bin/zsh
# scripts/install.sh [--dry-run] [--link-dir DIR] [--config FILE]   (workflow people-digest, alta-system/workflows)
#
# Idempotent installer, run from the workflow in the pinned Engine checkout:
#   link   ~/.local/bin/people-digest.py -> <this workflow>/people-digest.py
#            KEEP    already linked here
#            RELINK  a symlink to another path (e.g. the pre-extraction copy in an OS repo): re-pointed
#            ARCHIVE a regular file: moved to ~/.local/share/archive/<date>/people-digest/ first (never deleted)
#            LINK    no entry yet
#   config with --config FILE (the owner's copy, usually in the owner's OS repo): ~/.config/alta/people-digest.json
#          is linked to FILE with the same KEEP / RELINK / ARCHIVE / LINK rules. Without --config the config is left
#          alone (the tool runs on its defaults when there is none).
#   watch list: a missing ~/.openclaw/workspace/memory/network-watchlist.md is reported with the template path.
# --dry-run prints the actions and writes nothing. --link-dir overrides ~/.local/bin (tests).
# Exit 0 = installed (or nothing to do), 1 = something missing or failed, 2 = bad usage.
set -euo pipefail
ROOT=${0:A:h:h}
CMD=people-digest.py
LINKDIR=$HOME/.local/bin
CFG_SRC=""
DRY=0
while (( $# )); do
  case $1 in
    --dry-run) DRY=1 ;;
    --link-dir) shift; LINKDIR=${1:?--link-dir needs a path} ;;
    --config) shift; CFG_SRC=${1:?--config needs a file} ;;
    -h|--help) sed -n '2,15p' $0; exit 0 ;;
    *) print -u2 "install.sh: unknown argument $1"; exit 2 ;;
  esac
  shift
done
run() { if (( DRY )); then print "  would run: $*"; else "$@"; fi }

# place_link <link> <target> <archive name>
place_link() {
  local link=$1 src=$2 name=$3
  if [[ -L $link ]]; then
    if [[ ${link:A} == ${src:A} ]]; then
      print "KEEP $link -> $src"
    else
      print "RELINK $link: $(readlink $link) -> $src"
      run ln -sfn $src $link
    fi
  elif [[ -e $link ]]; then
    local arch=$HOME/.local/share/archive/$(date +%F)/people-digest
    print "ARCHIVE $link (regular file) to $arch/, then LINK -> $src"
    run mkdir -p $arch
    run mv $link $arch/$name.$(date +%H%M%S)
    run ln -s $src $link
  else
    print "LINK $link -> $src"
    run mkdir -p ${link:h}
    run ln -s $src $link
  fi
}

src=$ROOT/$CMD
[[ -x $src ]] || { print "FAIL $src missing or not executable"; exit 1; }
place_link $LINKDIR/$CMD $src $CMD

if [[ -n $CFG_SRC ]]; then
  CFG_SRC=${CFG_SRC:A}
  [[ -f $CFG_SRC ]] || { print "FAIL --config $CFG_SRC: no such file"; exit 1; }
  /usr/bin/python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1])); assert isinstance(d, dict)' $CFG_SRC 2>/dev/null \
    || { print "FAIL --config $CFG_SRC is not a JSON object"; exit 1; }
  place_link $HOME/.config/alta/people-digest.json $CFG_SRC people-digest.json
elif [[ -e $HOME/.config/alta/people-digest.json ]]; then
  print "KEEP config $HOME/.config/alta/people-digest.json"
else
  print "NOTE no config: defaults apply (dear_names off); see the docstring of $CMD"
fi

wl=$HOME/.openclaw/workspace/memory/network-watchlist.md
[[ -f $wl ]] && print "KEEP watch list $wl" \
  || print "NOTE no watch list yet: cp $ROOT/templates/people-watchlist.template.md $wl (auto contacts until then)"
exit 0
