#!/bin/zsh
# scripts/check.sh [--link-dir DIR] [--no-selftest]   (package remarkable)
# Read-only, offline. Prints OK / WARN / FAIL lines, then END. Exit 0 = no FAIL, 1 = at least one FAIL.
#   - module.toml present; each command executable and parses (python compile / zsh -n)
#   - each <link dir>/<cmd> is a symlink resolving into this clone (scripts/install.sh links it). Not installed, or
#     installed from another checkout = WARN with the setup command (a fresh clone is not a broken one); a dangling
#     link or a regular file in the way = FAIL
#   - the config ~/.config/remarkable/config.json: rm-send.py check --if-configured (WARN when missing)
#   - tests/selftest.sh (temp HOME, no network), unless --no-selftest
set -uo pipefail
ROOT=${0:A:h:h}
ID=remarkable
CMDS=(rm-deliver rm-watch.py rm-pull-annotations.py rm-redraw.py rm-append-lines.py rm-write-queue.py rm-new-notebook.py rm-send.py)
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
    *python*) /usr/bin/python3 -I -c 'import sys; compile(open(sys.argv[1]).read(), sys.argv[1], "exec")' $src 2>/dev/null && ok "$c compiles" || fail "$c does not compile" ;;
    *zsh*) zsh -n $src 2>/dev/null && ok "$c parses" || fail "$c: zsh -n failed" ;;
    *) sh -n $src 2>/dev/null && ok "$c parses" || fail "$c: sh -n failed" ;;
  esac
  link=$LINKDIR/$c
  if [[ -L $link ]]; then
    if [[ ! -e $link ]]; then fail "$link dangles ($(readlink $link)); run scripts/install.sh"
    elif [[ ${link:A} == ${src:A} ]]; then ok "$link -> clone"
    else warn "$link is installed from another checkout (${link:A}), not this clone; to use this one: $ROOT/scripts/install.sh"; fi
  elif [[ -e $link ]]; then fail "$link is a regular file (scripts/install.sh archives it and links)"
  else warn "$link not installed yet (setup: $ROOT/scripts/install.sh)"; fi
done

while IFS= read -r line; do
  case $line in OK*) ok "rm-send ${line#OK }" ;; WARN*) warn "rm-send ${line#WARN }" ;; FAIL*) fail "rm-send ${line#FAIL }" ;; esac
done < <(/usr/bin/python3 -I $ROOT/rm-send.py check --if-configured 2>&1)

if (( SELF )) && [[ -f $ROOT/tests/selftest.sh ]]; then
  if out=$(zsh $ROOT/tests/selftest.sh 2>&1); then ok "selftest ($(print -r -- $out | tail -1))"
  else fail "selftest: $(print -r -- $out | grep -m3 FAIL | tr '\n' ' ')"; fi
fi
print "END fail=$fails"
(( fails == 0 ))
