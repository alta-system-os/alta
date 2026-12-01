#!/bin/zsh
# tests/run.sh: the repo's offline test run. The index check, then every workflow's own selftest (temp HOME, no network).
# A selftest that needs the Engine (alta-hook, lib) is skipped when no Engine is found (ALTA_ENGINE, else `engine` in
# ~/.config/alta/system.toml). Exit 0 = no failure.
set -uo pipefail
REPO=${0:A:h:h}
PY=${ALTA_PYTHON:-$(command -v python3.13 || command -v python3.12 || command -v python3.11 || command -v python3)}
rc=0
$PY -I $REPO/tests/index-check.py $REPO || rc=1
ENGINE=${ALTA_ENGINE:-$(sed -nE 's/^engine[[:space:]]*=[[:space:]]*"([^"]+)".*/\1/p' $HOME/.config/alta/system.toml 2>/dev/null | head -1)}
ENGINE=${~ENGINE}
for mt in $REPO/*/module.toml; do
  w=${mt:h}; id=${w:t}
  st=$w/tests/selftest.sh
  [[ -x $st ]] || { print "SKIP $id: no tests/selftest.sh"; continue; }
  if grep -q 'alta-hook\|ALTA_ENGINE' $st $w/*.sh(N) 2>/dev/null && [[ ! -x $ENGINE/scripts/run/alta-hook ]]; then
    print "SKIP $id: needs the Engine (set ALTA_ENGINE)"; continue
  fi
  out=$(ALTA_ENGINE=$ENGINE ALTA_WORKFLOWS=${ALTA_WORKFLOWS:-$REPO} $st 2>&1); r=$?   # alta-hook finds <id>/module.toml in this checkout
  if (( r == 0 )); then print "OK selftest $id"; else print "FAIL selftest $id (exit $r)"; print -r -- "$out" | tail -15 | sed 's/^/    /'; rc=1; fi
done
print "END rc=$rc"
exit $rc
