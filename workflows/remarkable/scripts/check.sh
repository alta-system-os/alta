#!/bin/zsh
# scripts/check.sh [--link-dir DIR]   (workflow remarkable, alta-system/workflows)
# Read-only, offline. Prints OK / WARN / FAIL lines, then END. Exit 0 = no FAIL, 1 = at least one FAIL.
#   - module.toml, skills and remarkable-night-writes.sh present, syntax clean
#   - ~/.local/bin/remarkable-night-writes.sh links to this checkout's copy (or the runtime / other Alta checkout's);
#     not linked yet from a linked worktree = WARN (new at merge)
#   - the remarkable package is linked (~/.local/bin/rm-deliver into a packages/remarkable clone) and its check passes
#     (scripts/check.sh --no-selftest of that clone); still on the retired OS repo copy tools/remarkable = WARN (transition)
set -uo pipefail
ROOT=${0:A:h:h}
CHECKOUT=${ROOT:h}   # the alta-system/workflows checkout
_common=$(env -u GIT_DIR -u GIT_WORK_TREE git -C $ROOT rev-parse --path-format=absolute --git-common-dir 2>/dev/null)
RT=""; [[ $_common == */.git && ${_common:h:A} != ${CHECKOUT:A} ]] && RT=${_common:h:A}
ALT=()
for _v in ${ALTA_WORKFLOWS:-} ${ALTA_ENGINE:-} ${ALTA_OS_REPO:-} ${(f)"$(sed -nE 's/^(workflows|engine|os_repo)[[:space:]]*=[[:space:]]*"([^"]+)".*/\2/p' ${ALTA_SYSTEM_TOML:-$HOME/.config/alta/system.toml} 2>/dev/null)"}; do
  [[ -n $_v ]] && ALT+=(${${_v/#\~/$HOME}:A})
done
ID=remarkable
CMDS=(remarkable-night-writes.sh)
LINKDIR=$HOME/.local/bin
[[ ${1:-} == --link-dir ]] && LINKDIR=${2:?--link-dir needs a path}
fails=0
ok() { print "OK $*"; }
warn() { print "WARN $*"; }
fail() { print "FAIL $*"; fails=$((fails+1)); }

[[ -f $ROOT/module.toml ]] && ok "module.toml" || fail "module.toml missing at $ROOT"
for s in remarkable remarkable-redraw; do
  [[ -f $ROOT/skills/$s/SKILL.md ]] && ok "skill $s" || fail "skill $s missing"
done
for c in $CMDS; do
  src=$ROOT/$c
  if [[ ! -x $src ]]; then fail "$c missing or not executable"; continue; fi
  zsh -n $src 2>/dev/null && ok "$c syntax clean" || fail "$c: zsh -n failed"
  link=$LINKDIR/$c
  if [[ -L $link ]]; then
    if [[ ! -e $link ]]; then fail "$link dangles ($(readlink $link)); run scripts/install.sh"
    elif [[ ${link:A} == ${src:A} ]]; then ok "$link -> $src"
    elif [[ -n $RT && ${link:A} == $RT/$ID/$c ]]; then ok "$link -> ${link:A} (runtime checkout; this is a linked worktree)"
    elif [[ ${link:A} == */$ID/$c ]] && (( ${ALT[(Ie)${link:A:h:h}]} )); then ok "$link -> ${link:A} (Engine or OS repo checkout)"
    else fail "$link resolves to ${link:A}, not to $src"; fi
  elif [[ -e $link ]]; then fail "$link is a regular file (scripts/install.sh archives it and links)"
  elif [[ -n $RT ]]; then warn "$link not linked yet: new in this worktree, run scripts/install.sh from the runtime checkout after the merge"
  else fail "$link missing (scripts/install.sh)"; fi
done

d=$LINKDIR/rm-deliver
if [[ -L $d && -e $d && ${d:A} == */packages/remarkable/rm-deliver ]]; then
  pkg=${d:A:h}
  ok "package remarkable linked ($pkg)"
  if out=$(zsh $pkg/scripts/check.sh --link-dir $LINKDIR --no-selftest 2>&1); then ok "package check ($(print -r -- $out | tail -1))"
  else fail "package check: $(print -r -- $out | grep -m3 FAIL | tr '\n' ' ')"; fi
elif [[ -L $d && -e $d && ${d:A} == */tools/remarkable/rm-deliver ]]; then
  warn "package remarkable not switched yet: $d still resolves to the retired copy ${d:A}; run scripts/install.sh of the pinned clone ~/alta_system/alta-system/packages/remarkable (>= v0.2.0)"
else
  fail "package remarkable not linked: $d does not resolve into a packages/remarkable clone (run its scripts/install.sh)"
fi
print "END fail=$fails"
(( fails == 0 ))
