#!/bin/zsh
# scripts/check.sh [--skills-dir DIR] [--no-selftest]   (workflow rhythms, alta-system/workflows)
# Read-only, offline. Prints OK / WARN / FAIL lines, then END. Exit 0 = no FAIL, 1 = at least one FAIL.
#   - module.toml present; every skill of the workflow has a SKILL.md whose name is its folder
#   - ~/.local/bin/alta-rhythm executable (Engine, S4) and its `due --json` and `context --json` parse
#   - each skill installed in the workshop skills dir and identical to this checkout's copy (a missing skills dir is a
#     WARN: no OpenClaw agent on this machine yet; a missing or differing skill is a FAIL / WARN: run scripts/install.sh)
#   - the pages next to the galaxy page (WARN when missing: scripts/install.sh or alta-map build renders them)
#   - tests/selftest.sh (temp HOME, no network), unless --no-selftest
# The automation "Daemon · rhythm" lives in the Gateway: alta-bootstrap check (M3) reports it, not this script.
set -uo pipefail
ROOT=${0:A:h:h}
SKILLS=(rhythms rhythm-planning rhythm-checkin rhythm-scorecard rhythm-cleanup rhythm-quarterly rhythm-charter)
SKILLDIR=${ALTA_WORKSHOP_SKILLS:-$HOME/.openclaw/agents/main/agent/workshop-skills}
RHYTHM=${ALTA_RHYTHM_BIN:-$HOME/.local/bin/alta-rhythm}
SITE=$HOME/.local/share/galaxy/site
SELF=1
while (( $# )); do
  case $1 in
    --skills-dir) shift; SKILLDIR=${1:?--skills-dir needs a path} ;;
    --no-selftest) SELF=0 ;;
    *) print -u2 "check.sh: unknown argument $1"; exit 2 ;;
  esac
  shift
done
fails=0
ok() { print "OK $*"; }
warn() { print "WARN $*"; }
fail() { print "FAIL $*"; fails=$((fails+1)); }
PY=/usr/bin/python3; [[ -x $PY ]] || PY=python3

[[ -f $ROOT/module.toml ]] && ok "module.toml" || fail "module.toml missing at $ROOT"
for s in $SKILLS; do
  f=$ROOT/skills/$s/SKILL.md
  if [[ ! -f $f ]]; then fail "skills/$s/SKILL.md missing"; continue; fi
  n=$(sed -n '2,5s/^name:[[:space:]]*//p' $f | head -1)
  [[ $n == $s ]] && ok "skill $s (source)" || fail "skills/$s/SKILL.md: name '$n' is not '$s'"
done

if [[ ! -x $RHYTHM ]]; then
  fail "$RHYTHM missing or not executable (Engine with alta-rhythm, linked at S4)"
else
  ok "$RHYTHM -> ${RHYTHM:A}"
  if $RHYTHM due --json --skills-dir $SKILLDIR 2>/dev/null | $PY -I -c 'import json,sys; d=json.load(sys.stdin); assert "due" in d' 2>/dev/null; then
    ok "alta-rhythm due --json parses"
  else fail "alta-rhythm due --json does not parse"; fi
  if $RHYTHM context planning --json 2>/dev/null | $PY -I -c 'import json,sys; d=json.load(sys.stdin); assert d["skill"] == "rhythm-planning"' 2>/dev/null; then
    ok "alta-rhythm context parses"
  else fail "alta-rhythm context does not parse (Engine older than the rhythms workflow?)"; fi
fi

if [[ ! -d $SKILLDIR ]]; then
  warn "skills dir $SKILLDIR missing (no OpenClaw agent here yet): the checkpoints cannot run"
else
  for s in $SKILLS; do
    dst=$SKILLDIR/$s
    if [[ ! -f $dst/SKILL.md ]]; then fail "skill $s not installed in $SKILLDIR (scripts/install.sh)"
    elif diff -rq $ROOT/skills/$s $dst >/dev/null 2>&1; then ok "skill $s installed"
    else warn "skill $s in $SKILLDIR differs from this checkout (scripts/install.sh archives it and copies)"; fi
  done
fi

for p in rhythms universe; do
  [[ -f $SITE/$p.html ]] && ok "page $SITE/$p.html" || warn "page $SITE/$p.html missing (scripts/install.sh, or alta-map build)"
done

if (( SELF )) && [[ -f $ROOT/tests/selftest.sh ]]; then
  if out=$(zsh $ROOT/tests/selftest.sh 2>&1); then ok "selftest ($(print -r -- $out | tail -1))"
  else fail "selftest: $(print -r -- $out | grep -m3 FAIL | tr '\n' ' ')"; fi
fi
print "END fail=$fails"
(( fails == 0 ))
