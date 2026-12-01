#!/bin/zsh
# scripts/check.sh [--link-dir DIR] [--no-selftest]   (workflow briefing, alta-system/workflows)
# Read-only, offline. Prints OK / WARN / FAIL lines, then END. Exit 0 = no FAIL, 1 = at least one FAIL.
#   - module.toml present; each command executable and parses (python compile / zsh -n)
#   - each ~/.local/bin/<cmd> is a symlink resolving to this checkout's copy. From a linked worktree, a link to the
#     runtime checkout's copy is OK too (R-051); so is a link to the other Alta checkout's copy (Engine or OS repo,
#     from ALTA_ENGINE / ALTA_OS_REPO / system.toml). A link still on the retired package clone
#     (packages/briefing) or OS repo tools/ is a WARN: run scripts/install.sh.
#   - no ~/.local/bin/briefing-hook left (retired package wrapper)
#   - fillers: each hook command of <core>/overlays/briefing/hooks.toml links to <core>/overlays/briefing/hooks/<name>
#   - tests/selftest.sh (temp HOME, no network), unless --no-selftest
set -uo pipefail
ROOT=${0:A:h:h}
CHECKOUT=${ROOT:h}   # the alta-system/workflows checkout
ENGINE=${ALTA_ENGINE:-$(sed -nE 's/^engine[[:space:]]*=[[:space:]]*"([^"]+)".*/\1/p' ${ALTA_SYSTEM_TOML:-$HOME/.config/alta/system.toml} 2>/dev/null | head -1)}; ENGINE=${~ENGINE}
[[ -z $ENGINE && -L $HOME/.local/bin/alta-hook ]] && ENGINE=${${:-$HOME/.local/bin/alta-hook}:A:h:h:h}   # <engine>/scripts/run/alta-hook
_common=$(env -u GIT_DIR -u GIT_WORK_TREE git -C $ROOT rev-parse --path-format=absolute --git-common-dir 2>/dev/null)
RT=""; [[ $_common == */.git && ${_common:h:A} != ${CHECKOUT:A} ]] && RT=${_common:h:A}
ALT=()
for _v in ${ALTA_WORKFLOWS:-} ${ALTA_ENGINE:-} ${ALTA_OS_REPO:-} ${(f)"$(sed -nE 's/^(workflows|engine|os_repo)[[:space:]]*=[[:space:]]*"([^"]+)".*/\2/p' ${ALTA_SYSTEM_TOML:-$HOME/.config/alta/system.toml} 2>/dev/null)"}; do
  [[ -n $_v ]] && ALT+=(${${_v/#\~/$HOME}:A})
done
ID=briefing
CMDS=(briefing-collect.sh bedtime-collect.sh briefing-render.sh briefing-annot-watch.sh ai-news.py podcast-episode.py)
LINKDIR=$HOME/.local/bin
SELF=1
while (( $# )); do
  case $1 in
    --link-dir) shift; LINKDIR=${1:?--link-dir needs a path} ;;
    --no-selftest) SELF=0 ;;
    *) print -u2 "check.sh: unknown argument $1"; exit 2 ;;
  esac
  shift
done
fails=0
ok() { print "OK $*"; }
warn() { print "WARN $*"; }
fail() { print "FAIL $*"; fails=$((fails+1)); }

[[ -f $ROOT/module.toml ]] && ok "module.toml" || fail "module.toml missing at $ROOT"
for c in $CMDS; do
  src=$ROOT/$c
  if [[ ! -x $src ]]; then fail "$c missing or not executable"; continue; fi
  case $(head -1 $src) in
    *python*) /usr/bin/python3 -I -c 'import sys; compile(open(sys.argv[1], encoding="utf-8").read(), sys.argv[1], "exec")' $src 2>/dev/null && ok "$c compiles" || fail "$c does not compile" ;;
    *zsh*) zsh -n $src 2>/dev/null && ok "$c parses" || fail "$c: zsh -n failed" ;;
    *) sh -n $src 2>/dev/null && ok "$c parses" || fail "$c: sh -n failed" ;;
  esac
  link=$LINKDIR/$c
  if [[ -L $link ]]; then
    if [[ ! -e $link ]]; then fail "$link dangles ($(readlink $link)); run scripts/install.sh"
    elif [[ ${link:A} == ${src:A} ]]; then ok "$link -> $src"
    elif [[ -n $RT && ${link:A} == $RT/$ID/$c ]]; then ok "$link -> ${link:A} (runtime checkout; this is a linked worktree)"
    elif [[ ${link:A} == */$ID/$c ]] && (( ${ALT[(Ie)${link:A:h:h}]} )); then ok "$link -> ${link:A} (Engine or OS repo checkout)"
    elif [[ ${link:A} == */packages/$ID/$c || ${link:A} == */tools/$ID/$c || ${link:A} == */tools/morning-podcast/$c ]]; then
      warn "$link still resolves to the retired copy ${link:A}; run scripts/install.sh"
    else fail "$link resolves to ${link:A}, not to $src (scripts/install.sh)"; fi
  elif [[ -e $link ]]; then fail "$link is a regular file (scripts/install.sh archives it and links)"
  else fail "$link missing (scripts/install.sh)"; fi
done
[[ -L $LINKDIR/briefing-hook || -e $LINKDIR/briefing-hook ]] && warn "$LINKDIR/briefing-hook still present (retired package wrapper; scripts/install.sh archives it)"

core=${ALTA_OS_REPO:-}
if [[ -z $core ]]; then
  r=$(/usr/bin/python3 -I $ENGINE/lib/alta_owner.py $ENGINE 2>/dev/null) && r=${${(f)r}[1]} && [[ $r == os_repo$'\t'* ]] && core=${r#os_repo$'\t'}
fi
core=${~core}
reg=$core/overlays/$ID/hooks.toml
if [[ -z $core || ! -f $reg ]]; then warn "no owner registry ($reg): hooks use their defaults"
else
  for name in ${(u)$(sed -n 's/^command *= *\[ *"\([A-Za-z0-9][A-Za-z0-9._-]*\)".*/\1/p' $reg)}; do
    link=$LINKDIR/$name
    if [[ -L $link && -e $link && ${link:A} == */overlays/$ID/hooks/$name ]]; then ok "filler $name -> ${link:A}"
    else warn "filler $name not linked to $core/overlays/$ID/hooks/$name (scripts/install.sh); the hook falls back to its default"; fi
  done
fi

if (( SELF )) && [[ -f $ROOT/tests/selftest.sh ]]; then
  if out=$(zsh $ROOT/tests/selftest.sh 2>&1); then ok "selftest ($(print -r -- $out | tail -1))"
  else fail "selftest: $(print -r -- $out | grep -m3 FAIL | tr '\n' ' ')"; fi
fi
print "END fail=$fails"
(( fails == 0 ))
