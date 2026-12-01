#!/bin/zsh
# scripts/install.sh [--dry-run] [--link-dir DIR]   (package local-tts)
#
# Idempotent installer, run from a clone of this repo.
# For each command of the package (link dir: --link-dir, else $LOCAL_TTS_LINK_DIR, else ~/.local/bin):
#   link   <link dir>/<command> -> <this clone>/<command>
#            KEEP    already linked here
#            RELINK  a symlink to another path (for example an older copy): re-pointed
#            ARCHIVE a regular file: moved to ${XDG_DATA_HOME:-~/.local/share}/archive/<date>/local-tts/ first (never deleted)
#            LINK    no entry yet
# Then the requirements are reported (MISSING lines; nothing is installed for them, see README).
# --dry-run prints the actions and writes nothing.
# Exit 0 = installed (or nothing to do), 1 = something missing or failed, 2 = bad usage.
set -euo pipefail
ROOT=${0:A:h:h}
MODULE=local-tts
CMDS=(tts-synth.sh)
LINKDIR=${LOCAL_TTS_LINK_DIR:-$HOME/.local/bin}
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
    arch=${XDG_DATA_HOME:-$HOME/.local/share}/archive/$(date +%F)/$MODULE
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
REQ_BINS=("ffmpeg|brew install ffmpeg" "jq|brew install jq" "curl|macOS built-in" "bc|macOS built-in")
for r in $REQ_BINS; do
  b=${r%%|*}; how=${r#*|}
  if command -v $b >/dev/null 2>&1 || [[ -x /opt/homebrew/bin/$b ]]; then print "KEEP requirement $b"
  else print "MISSING requirement $b: $how"; rc=1; fi
done
exit $rc
