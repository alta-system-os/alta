#!/bin/zsh
# test-transient-automations.sh : offline self-test of MANIFEST transient_automations in alta-os-check.
# Runs alta-os-check on a temp copy of this checkout (ALTA_OS_REPO) and reads the repo-wide row only (module rows
# FAIL in a copy outside git, whose ~/.local/bin links point elsewhere). Checks:
#   1. a transient id whose export has disappeared (it deleted itself) is no FAIL and no WARN,
#   2. a transient id that still exists is not reported as "not listed",
#   3. an unlisted export with deleteAfterRun (a new one-shot) is not reported as "not listed",
#   4. control: the same disappeared id listed under external_automations IS a FAIL (the test bites),
#   5. run_check timeout (Architect ruling 2026-11-27): ALTA_CHECK_TIMEOUT_S=1 on a module whose check sleeps 3 s gives
#      "timeout after 1 s"; an invalid value (abc) is a WARN and falls back to the 300 s default (the check passes).
# Read-only on the real checkout, the Gateway and ~/.local/bin; writes only under a mktemp dir it removes.
set -u
SRC=${0:A:h:h}
# Owner OS repo content under test: an Engine checkout (marker .alta-engine) ships this file but not that content.
if [[ -e "$SRC/.alta-engine" && ! -e "$SRC/MANIFEST.yaml" ]]; then print "SKIP test-transient-automations: needs MANIFEST.yaml of the owner OS repo, not part of an Engine checkout"; exit 0; fi
T=$(mktemp -d -t transient-autos); trap 'rm -rf "$T"' EXIT
pass=0; failn=0
ok() { print "ok   $1"; pass=$((pass+1)); }
ko() { print "FAIL $1"; failn=$((failn+1)); }

rsync -a --exclude .git "$SRC/" "$T/repo/"
R=$T/repo
GONE=99999999-0000-4000-8000-000000000001          # never exported: stands for a one-shot that deleted itself
KEEP=$(/usr/bin/ruby -ryaml -e 'm=YAML.load_file(ARGV[0]); a=(m["transient_automations"]||[]).map{|x| x["id"]}.find{|i| File.exist?(File.join(ARGV[1],"automations",i+".json"))}; puts a.to_s' "$R/MANIFEST.yaml" "$R")
[[ -n $KEEP ]] || { ko "no transient automation with an export to test with"; exit 1; }

ONESHOT=99999999-0000-4000-8000-000000000002       # exported one-shot (deleteAfterRun), in no MANIFEST list
print "{\"id\": \"$ONESHOT\", \"name\": \"selftest one-shot\", \"enabled\": true, \"deleteAfterRun\": true, \"schedule\": {\"kind\": \"at\", \"at\": \"2099-01-01T00:00:00.000Z\"}, \"payload\": {\"kind\": \"agentTurn\", \"message\": \"noop\"}}" > "$R/automations/$ONESHOT.json"
print "  - {id: $GONE, name: \"selftest one-shot (gone)\", owner: \"selftest\"}" >> "$R/MANIFEST.yaml"
out=$(cd /tmp && ALTA_OS_REPO="$R" "$R/scripts/checks/alta-os-check" 2>&1); rc=$?
grep -q '^FAIL  repo' <<< "$out" && ko "disappeared transient id: repo row FAILs: $(grep -A3 '^FAIL  repo' <<< "$out" | tail -3)" || ok "disappeared transient id: repo row is not FAIL"
grep -q "$GONE" <<< "$out" && ko "disappeared transient id is reported: $(grep "$GONE" <<< "$out" | head -1)" || ok "disappeared transient id: no FAIL, no WARN"
grep -q "automation $KEEP .* is not listed" <<< "$out" && ko "existing transient $KEEP reported as not listed" || ok "existing transient $KEEP: not reported as not listed"

grep -q "automation $ONESHOT .* is not listed" <<< "$out" && ko "unlisted deleteAfterRun export reported as not listed" || ok "unlisted deleteAfterRun export: not reported as not listed"

# control: as an external automation the same missing id must FAIL
/usr/bin/python3 -I - "$R/MANIFEST.yaml" "$GONE" <<'PY'
import sys
p, gone = sys.argv[1], sys.argv[2]
s = open(p).read()
line = f'  - {{id: {gone}, name: "selftest one-shot (gone)", owner: "selftest"}}\n'
s = s.replace(line, "").replace("external_automations:\n", "external_automations:\n" + line, 1)
open(p, "w").write(s)
PY
out=$(cd /tmp && ALTA_OS_REPO="$R" "$R/scripts/checks/alta-os-check" 2>&1); rc=$?
grep -q '^FAIL  repo' <<< "$out" && grep -q "automation $GONE listed in MANIFEST.yaml but missing" <<< "$out" \
  && ok "control: same id under external_automations FAILs" || ko "control: expected a FAIL for the external id "

# run_check timeout: a selftest module whose only check sleeps 3 s, checked alone with --module
/usr/bin/python3 -I - "$R/MANIFEST.yaml" <<'PY'
import sys
p = sys.argv[1]
s = open(p).read()
mod = ('modules:\n\n  selftest-timeout:\n    layer: catalogue\n    owner: selftest\n'
       '    description: run_check timeout selftest\n    files: []\n    check:\n      - "sleep 3"\n')
assert "\nmodules:\n" in s
open(p, "w").write(s.replace("\nmodules:\n", "\n" + mod, 1))
PY
out=$(cd /tmp && ALTA_CHECK_TIMEOUT_S=1 ALTA_OS_REPO="$R" "$R/scripts/checks/alta-os-check" --module selftest-timeout 2>&1)
grep -q 'check `sleep 3`: timeout after 1 s' <<< "$out" && ok "ALTA_CHECK_TIMEOUT_S=1: sleep 3 check gives 'timeout after 1 s'" \
  || ko "ALTA_CHECK_TIMEOUT_S=1: expected 'timeout after 1 s': $(grep -i timeout <<< "$out" | head -2)"
out=$(cd /tmp && ALTA_CHECK_TIMEOUT_S=abc ALTA_OS_REPO="$R" "$R/scripts/checks/alta-os-check" --module selftest-timeout 2>&1)
grep -q "WARN  ALTA_CHECK_TIMEOUT_S='abc' is not a positive integer, using 300 s" <<< "$out" \
  && ! grep -q 'check `sleep 3`' <<< "$out" \
  && ok "ALTA_CHECK_TIMEOUT_S=abc: WARN, falls back to 300 s, sleep 3 check passes" \
  || ko "ALTA_CHECK_TIMEOUT_S=abc: expected WARN and fallback: $(grep -iE 'timeout|ALTA_CHECK' <<< "$out" | head -2)"

print "\n$pass passed, $failn failed"
[[ $failn -eq 0 ]]
