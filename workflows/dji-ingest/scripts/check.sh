#!/bin/zsh
# scripts/check.sh [--link-dir DIR]   (workflow dji-ingest, alta-system/workflows)
# Read-only, offline. Prints OK / WARN / FAIL lines, then END. Exit 0 = no FAIL, 1 = at least one FAIL.
#   - module.toml present; every command executable and syntax clean (zsh -n / bash -n / Python compile in memory)
#   - each ~/.local/bin/<command> is a symlink resolving to this clone's copy.
#     From a linked worktree, a link to the runtime checkout's copy is OK too (R-051).
#     Transition (one release): a link that still resolves to an existing older copy, the retired pinned clone
#     (~/alta_system/alta-system/tools/dji-ingest/ or <OS repo>/tools/dji-ingest/<command>) is a WARN; run scripts/install.sh to re-point it.
#   - the tool's requirements (tool_checks below)
set -uo pipefail
ROOT=${0:A:h:h}
# From a linked git worktree the links stay on the runtime checkout (the main worktree): its copy is accepted too.
_common=$(env -u GIT_DIR -u GIT_WORK_TREE git -C $ROOT rev-parse --path-format=absolute --git-common-dir 2>/dev/null)
RT=""; [[ $_common == */.git && ${_common:h:A} != ${ROOT:h:A} ]] && RT=${_common:h:A}
# The other Alta checkout's copy is accepted too: a workflow installed from the Engine checkout while this copy is the OS
# repo's, or the reverse (ALTA_WORKFLOWS / ALTA_ENGINE / ALTA_OS_REPO, else ~/.config/alta/system.toml workflows / engine / os_repo).
ALT=()
for _v in ${ALTA_WORKFLOWS:-} ${ALTA_ENGINE:-} ${ALTA_OS_REPO:-} ${(f)"$(sed -nE 's/^(workflows|engine|os_repo)[[:space:]]*=[[:space:]]*"([^"]+)".*/\2/p' ${ALTA_SYSTEM_TOML:-$HOME/.config/alta/system.toml} 2>/dev/null)"}; do
  [[ -n $_v ]] && ALT+=(${${_v/#\~/$HOME}:A})
done
MODULE=dji-ingest
CMDS=(dji-ingest.sh dji-auto.sh)
LINKDIR=$HOME/.local/bin
[[ ${1:-} == --link-dir ]] && LINKDIR=${2:?--link-dir needs a path}
fails=0
ok() { print "OK $*"; }
warn() { print "WARN $*"; }
fail() { print "FAIL $*"; fails=$((fails+1)); }
have() { command -v $1 >/dev/null 2>&1 || [[ -x /opt/homebrew/bin/$1 ]]; }

[[ -f $ROOT/module.toml ]] && ok "module.toml" || fail "module.toml missing at $ROOT"
for CMD in $CMDS; do
  src=$ROOT/$CMD
  if [[ ! -x $src ]]; then fail "$src missing or not executable"; continue; fi
  case $(head -1 $src) in
    *python*) /usr/bin/python3 -I -c 'import sys; compile(open(sys.argv[1], encoding="utf-8").read(), sys.argv[1], "exec")' $src 2>/dev/null \
                && ok "$CMD executable, syntax clean" || fail "$CMD: Python compile failed" ;;
    *bash*)   bash -n $src 2>/dev/null && ok "$CMD executable, syntax clean" || fail "$CMD: bash -n failed" ;;
    *)        zsh -n $src 2>/dev/null && ok "$CMD executable, syntax clean" || fail "$CMD: zsh -n failed" ;;
  esac
  link=$LINKDIR/$CMD
  if [[ -L $link ]]; then
    if [[ ! -e $link ]]; then
      fail "$link is a dangling link ($(readlink $link)); run scripts/install.sh"
    elif [[ ${link:A} == ${src:A} ]]; then
      ok "$link -> $src"
    elif [[ -n $RT && ${link:A} == $RT/$MODULE/$CMD ]]; then
      ok "$link -> ${link:A} (runtime checkout; this is a linked worktree)"
    elif [[ ${link:A} == */$MODULE/$CMD ]] && (( ${ALT[(Ie)${link:A:h:h}]} )); then
      ok "$link -> ${link:A} (Engine or OS repo checkout)"
    elif [[ ${link:A} == */tools/$MODULE/$CMD ]]; then
      warn "$link still resolves to the pre-extraction copy ${link:A}; run scripts/install.sh"
    else
      fail "$link resolves to ${link:A}, not to $src"
    fi
  elif [[ -e $link ]]; then
    fail "$link is a regular file, not a link to $src (scripts/install.sh archives it and links)"
  else
    fail "$link missing (scripts/install.sh)"
  fi
done

tool_checks() {
  have ffmpeg && ok "ffmpeg" || fail "ffmpeg missing (brew install ffmpeg)"
  wx=${WHISPERX_CMD:-$HOME/.local/bin/whisperx-transcribe.sh}
  [[ -x $wx ]] && ok "tool whisperx: $wx" || fail "tool whisperx missing: $wx (install package whisperx: alta-system/packages/whisperx, scripts/install.sh of its clone)"
  [[ -e $LINKDIR/plaud-pull.py ]] && ok "tool plaud-pull: $LINKDIR/plaud-pull.py (Plaud transcripts next to the clips)" \
    || warn "tool plaud-pull not installed: Plaud transcripts and summaries will not land next to the clips"
  base=${ALTA_DATA_COLLECTION:-$HOME/alta_system/data_collection}
  [[ -d $base/dji ]] && ok "data collection $base/dji" || warn "$base/dji missing (created on the first import)"
}
tool_checks
print "END fail=$fails"
(( fails == 0 ))
