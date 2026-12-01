#!/bin/zsh
# scripts/check.sh [--link-dir DIR]   (workflow people-digest, alta-system/workflows)
# Read-only, offline (never calls wacli, never opens the browser). Prints OK / WARN / FAIL lines, then END.
# Exit 0 = no FAIL, 1 = at least one FAIL.
#   - module.toml and the watch-list template present; people-digest.py executable, compiles, --help runs
#   - WhatsApp stays read-only: the script sets WACLI_READONLY="1" and passes "--read-only" to wacli
#   - --social-targets runs (reads the watch list and the config only)
#   - ~/.config/alta/people-digest.json, when present, is a JSON object
#   - ~/.local/bin/people-digest.py is a symlink resolving to this workflow's copy.
#     Transition (one release): a link that still resolves to an existing pre-extraction copy
#     (<OS repo>/tools/people-digest/people-digest.py) is a WARN; run scripts/install.sh to re-point it.
set -uo pipefail
ROOT=${0:A:h:h}
_common=$(env -u GIT_DIR -u GIT_WORK_TREE git -C "$ROOT" rev-parse --path-format=absolute --git-common-dir 2>/dev/null)
RT=""; [[ $_common == */.git && ${_common:h:A} != ${ROOT:h:A} ]] && RT=${_common:h:A}
ALT=()
for _v in ${ALTA_WORKFLOWS:-} ${ALTA_ENGINE:-} ${ALTA_OS_REPO:-} ${(f)"$(sed -nE 's/^(workflows|engine|os_repo)[[:space:]]*=[[:space:]]*"([^"]+)".*/\2/p' ${ALTA_SYSTEM_TOML:-$HOME/.config/alta/system.toml} 2>/dev/null)"}; do
  [[ -n $_v ]] && ALT+=(${${_v/#\~/$HOME}:A})
done
CMD=people-digest.py
LINKDIR=$HOME/.local/bin
[[ ${1:-} == --link-dir ]] && LINKDIR=${2:?--link-dir needs a path}
PY=/usr/bin/python3
fails=0
ok() { print "OK $*"; }
warn() { print "WARN $*"; }
fail() { print "FAIL $*"; fails=$((fails+1)); }

[[ -f $ROOT/module.toml ]] && ok "module.toml" || fail "module.toml missing at $ROOT"
[[ -f $ROOT/templates/people-watchlist.template.md ]] && ok "watch-list template" || fail "templates/people-watchlist.template.md missing"
src=$ROOT/$CMD
if [[ -x $src ]]; then
  if $PY -I -c 'import sys; compile(open(sys.argv[1]).read(), sys.argv[1], "exec")' $src 2>/dev/null; then
    ok "$CMD executable, compiles"
  else
    fail "$CMD does not compile"
  fi
  $PY -I $src --help >/dev/null 2>&1 && ok "$CMD --help" || fail "$CMD --help failed"
  if grep -qF 'WACLI_READONLY="1"' $src && grep -qF '"--read-only"' $src; then
    ok "wacli calls are read-only (WACLI_READONLY=1 + --read-only)"
  else
    fail "$CMD lost its wacli read-only guard (WACLI_READONLY=\"1\" and \"--read-only\")"
  fi
  $PY -I $src --social-targets >/dev/null 2>&1 && ok "$CMD --social-targets" || fail "$CMD --social-targets failed"
else
  fail "$src missing or not executable"
fi

cfg=${PEOPLE_DIGEST_CONFIG:-$HOME/.config/alta/people-digest.json}
if [[ -e $cfg ]]; then
  if $PY -I -c 'import json,sys; assert isinstance(json.load(open(sys.argv[1])), dict)' $cfg 2>/dev/null; then
    ok "config $cfg"
  else
    fail "config $cfg is not a JSON object"
  fi
else
  ok "no config file: defaults apply (dear_names off)"
fi

link=$LINKDIR/$CMD
if [[ -L $link ]]; then
  if [[ ! -e $link ]]; then
    fail "$link is a dangling link ($(readlink $link)); run scripts/install.sh"
  elif [[ ${link:A} == ${src:A} ]]; then
    ok "$link -> $src"
  elif [[ -n $RT && ${link:A} == $RT/people-digest/$CMD ]]; then
    ok "$link -> ${link:A} (runtime checkout)"
  elif [[ ${link:A} == */people-digest/$CMD ]] && (( ${ALT[(Ie)${link:A:h:h}]} )); then
    ok "$link -> ${link:A} (Engine or OS repo checkout)"
  elif [[ ${link:A} == */tools/people-digest/$CMD ]]; then
    warn "$link still resolves to the pre-extraction copy ${link:A}; run scripts/install.sh"
  else
    fail "$link resolves to ${link:A}, not to $src"
  fi
elif [[ -e $link ]]; then
  fail "$link is a regular file, not a link to $src (scripts/install.sh archives it and links)"
else
  fail "$link missing (scripts/install.sh)"
fi
print "END fail=$fails"
(( fails == 0 ))
