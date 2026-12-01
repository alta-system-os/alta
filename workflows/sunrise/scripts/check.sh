#!/bin/zsh
# scripts/check.sh [--link-dir DIR]   (workflow sunrise, alta-system/workflows)
# Read-only, offline. Prints OK / WARN / FAIL lines, then END. Exit 0 = no FAIL, 1 = at least one FAIL.
#   - module.toml present; every command executable and syntax clean (zsh -n / bash -n / Python compile in memory)
#   - each ~/.local/bin/<command> is a symlink resolving to this clone's copy.
#     From a linked worktree, a link to the runtime checkout's copy is OK too (R-051).
#     Transition (one release): a link that still resolves to an existing older copy, the retired pinned clone
#     (~/alta_system/alta-system/tools/sunrise/ or <OS repo>/tools/sunrise/<command>) is a WARN; run scripts/install.sh to re-point it.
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
MODULE=sunrise
CMDS=(sunrise.py)
LINKDIR=$HOME/.local/bin
if [[ ${1:-} == --link-dir ]]; then
  LINKDIR=${2:?--link-dir needs a path}
  shift 2
fi
INSTALL_ONLY=0
if [[ ${1:-} == --install-only ]]; then
  INSTALL_ONLY=1
  shift
fi
if (( $# )); then print -u2 "usage: check.sh [--link-dir DIR] [--install-only]"; exit 2; fi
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
  have python3 && ok "python3" || fail "python3 missing"
  if (( INSTALL_ONLY )); then
    ok "installation verified; location not checked"
    return
  fi
  # never runs sunrise.py (a phone fix rewrites the cache); validates the cached place only
  loc=${SUNRISE_LOCATION:-$HOME/.local/share/bedtime-briefing/location.json}
  if [[ -f $loc ]]; then
    /usr/bin/python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1])); float(d["lat"]); float(d["lon"])' $loc 2>/dev/null \
      && ok "cached place $loc" || fail "cached place $loc is not {name, lat, lon, tz} JSON"
  else
    fail "cached place $loc missing (write {\"name\",\"lat\",\"lon\",\"tz\"} once, or let a phone fix create it)"
  fi
  if [[ -n ${SUNRISE_NODE:-} ]]; then ok "phone node from SUNRISE_NODE"
  else
    hook=${commands[alta-hook]:-$HOME/.local/bin/alta-hook}
    if [[ -x $hook ]]; then
      n=$(ALTA_TOOL_DIRS=${ROOT:h} $hook param sunrise node 2>/dev/null)
      [[ -n $n ]] && ok "phone node set (owner param node)" || warn "no phone node (owner param node empty): cached place only"
    else
      warn "alta-hook not found: no phone node, cached place only"
    fi
  fi
}
tool_checks
print "END fail=$fails"
(( fails == 0 ))
