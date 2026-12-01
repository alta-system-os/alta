#!/bin/zsh
# tests/improve/selftest.sh : offline selftest of module improve (scripts/improve/alta-improve + the daily trigger).
# Temp HOME and state, fixture git repo with an L0 commit and its revert, fixture board JSON, pulse, inventory, ideas.
# Cases: fingerprint stability across days, revert -> demotion (decide --lane 0 refused, --lane 1 accepted), caps
# (3 L0 per night, 5 cards per day), quiet day (0 open signals -> the daily trigger does not fire; open signals -> fires
# once per date), missing source -> WARN. Prints OK/FAIL per case; exit 1 on any FAIL. No network, no live write.
emulate -L zsh
setopt pipefail
# Run from a git hook (alta-os-check in pre-commit), GIT_DIR / GIT_INDEX_FILE / GIT_WORK_TREE point at the repo being
# committed and override `git -C`: drop every GIT_* variable so the fixture repo can never touch the caller's repo.
for v in ${(k)parameters[(I)GIT_*]}; do unset $v; done
export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null
HERE=${0:A:h}
ROOT=${HERE:h:h}
AI=$ROOT/scripts/improve/alta-improve
TRIG=$ROOT/templates/automations/improve/daily.trigger.js
T=$(mktemp -d /tmp/improve-selftest.XXXXXX)
trap 'rm -rf "$T"' EXIT
export HOME=$T/home ALTA_IMPROVE_STATE=$T/state
mkdir -p $HOME
# The owner OS repo is a fixture too: with HOME moved there is no system.toml, and an Engine checkout never falls back
# to itself (lib/alta_owner.py exits 2), so the selftest failed 31 checks in the Engine on the M4 Pro.
export ALTA_OS_REPO=$T/os ALTA_OWNER=owner
mkdir -p $ALTA_OS_REPO
fails=0
ok()   { print -r -- "OK   $1"; }
bad()  { print -r -- "FAIL $1"; fails=$((fails+1)); }
expect() { if print -r -- "$2" | grep -Eq -- "$3"; then ok "$1"; else bad "$1 (got: ${2[1,300]})"; fi; }
epoch() { /usr/bin/python3 -I -c 'import datetime,sys; print(int(datetime.datetime.fromisoformat(sys.argv[1]).timestamp()))' "$1"; }

D1=2026-03-02; D2=2026-03-03; D3=2026-03-04
# --- fixtures
R=$T/repo; mkdir -p $R; git -C $R init -q
# guard: the fixture must be its own repo, never the caller's (incident 2026-11-27: a hook's GIT_DIR leaked in)
if [ "$(git -C $R rev-parse --absolute-git-dir 2>/dev/null)" != "${R:A}/.git" ]; then print "FAIL fixture repo is not $R/.git: abort"; exit 1; fi
git -C $R config user.email t@example.invalid; git -C $R config user.name t
print a > $R/a; git -C $R add a; GIT_AUTHOR_DATE="${D1}T10:00:00" GIT_COMMITTER_DATE="${D1}T10:00:00" git -C $R commit -qm init
print b >> $R/a; git -C $R add a
GIT_AUTHOR_DATE="${D1}T23:30:00" GIT_COMMITTER_DATE="${D1}T23:30:00" git -C $R commit -qm "Dedup rm helper" -m "Improve-Kind: helper-dedup
Improve-Lane: 0"
L0SHA=$(git -C $R rev-parse HEAD)
GIT_AUTHOR_DATE="${D2}T09:00:00" GIT_COMMITTER_DATE="${D2}T09:00:00" git -C $R revert --no-edit $L0SHA > /dev/null
export ALTA_IMPROVE_REPOS=$R
print '{"ts_s": '$(epoch ${D1}T12:00:00)', "anomalies": ["automation-failing(Nightly sync)"], "warnings": ["build-slots(22>2, R-037)"]}
{"ts_s": '$(epoch ${D2}T12:00:00)', "anomalies": ["automation-failing(Nightly sync)"], "warnings": ["build-slots(23>2, R-037)"]}' > $T/pulse.jsonl
export ALTA_IMPROVE_PULSE=$T/pulse.jsonl
MS=$(( $(epoch ${D2}T08:00:00) * 1000 ))
print '{"cards": [{"id": "aaaaaaaa-1111", "title": "Fix thing", "status": "todo", "labels": ["module:demo"], "updatedAt": '$MS',
  "events": [{"kind": "moved", "at": '$MS', "fromStatus": "review", "toStatus": "todo"}]},
 {"id": "bbbbbbbb-2222", "title": "Waiting long", "status": "blocked", "labels": ["module:demo", "wait:owner"], "updatedAt": 1000, "events": []}]}' > $T/board.json
export ALTA_IMPROVE_BOARD_JSON=$T/board.json
print '#!/bin/zsh\nprint "NEW brew:newtool"\nprint "GONE app:Oldapp"' > $T/inv.sh; chmod +x $T/inv.sh
export ALTA_IMPROVE_INVENTORY=$T/inv.sh
mkdir -p $T/rev/$D1; print "# Reviewer input\n## 3. alta-os-check --live\nFAIL  demo\n        FAIL check exit 1 boom\n## 4. x\nTIP-MOVED build/x reviewed=abc tip=def" > $T/rev/$D1/input.md
export ALTA_IMPROVE_REVIEWER_DIR=$T/rev
print "# Idea box\n- [ ] 2026-01-01 · architect · old idea · ctx\n- [ ] $D1 · main · fresh idea · ctx" > $T/ideas.md
export ALTA_IMPROVE_IDEAS=$T/ideas.md ALTA_IMPROVE_QUESTIONS=$T/none.md ALTA_IMPROVE_OWNER=owner
unset ALTA_IMPROVE_EXEC_AUDIT ALTA_IMPROVE_POLICY

# --- 1. collect day 1, missing source WARN
export ALTA_IMPROVE_NOW=$(epoch ${D1}T21:30:00)
out=$($AI collect --date $D1 --json); rc=$?
expect "collect exits 0 and prints JSON" "$rc $out" '^0 \{"date": "2026-03-02"'
expect "missing exec audit -> WARN source missing" "$out" 'source missing: exec audit'
expect "idea_new on first run: only the fresh line" "$(cat $T/state/$D1/signals.jsonl)" 'fresh idea'
if grep -q 'old idea' $T/state/$D1/signals.jsonl; then bad "old idea must be baseline"; else ok "old idea is baseline (not new)"; fi
expect "kinds: check_fail, friction TIP-MOVED, install, automation_error, budget" \
  "$(cut -c1-2000 $T/state/$D1/signals.jsonl | tr '\n' ' ')" 'check_fail.*|.*'
for k in check_fail automation_error budget install_new install_gone friction sendback; do
  grep -q "\"kind\": \"$k\"" $T/state/$D1/signals.jsonl && ok "day 1 has $k" || \
    { [ $k = sendback ] && ok "day 1 has no sendback (it happened on day 2)" || bad "day 1 has $k"; }
done
FP1=$(/usr/bin/python3 -I -c 'import json,sys; print([json.loads(l)["id"] for l in open(sys.argv[1]) if "build-slots" in l][0])' $T/state/$D1/signals.jsonl)

# --- 2. fingerprint stability (build-slots 22 -> 23 is one signal, count rises)
export ALTA_IMPROVE_NOW=$(epoch ${D2}T21:30:00)
ALTA_IMPROVE_PULSE=$T/missing.jsonl $AI collect --date $D2 --json > $T/out2-missing
expect "missing pulse -> WARN, still exit 0" "$(cat $T/out2-missing)" 'source missing: pulse.jsonl'
out=$($AI collect --date $D2 --json)
line=$(grep build-slots $T/state/$D2/signals.jsonl)
expect "fingerprint stable across days (same id)" "$line" "\"id\": \"$FP1\""
expect "count_7d rises to 2" "$line" '"count_7d": 2'
expect "sendback on day 2 (review -> todo)" "$(cat $T/state/$D2/signals.jsonl)" '"kind": "sendback"'
expect "revert signal on day 2" "$(cat $T/state/$D2/signals.jsonl)" '"kind": "revert".*Revert'

# --- 3. revert -> demotion
expect "ledger records the demotion of helper-dedup" "$(cat $T/state/ledger.jsonl)" '"action": "demote".*"kind": "helper-dedup"'
SID=$(/usr/bin/python3 -I -c 'import json,sys; print([json.loads(l)["id"] for l in open(sys.argv[1]) if "\"revert\"" in l][0])' $T/state/$D2/signals.jsonl)
out=$($AI decide $SID card --lane 0 --module demo --kind helper-dedup); rc=$?
expect "decide --lane 0 on a demoted kind is refused (exit 3)" "$rc $out" '^3 REFUSE kind helper-dedup is demoted'
out=$($AI decide $SID card --lane 1 --module demo --kind helper-dedup); rc=$?
expect "decide --lane 1 on the demoted kind is accepted" "$rc $out" '^0 ACCEPT .*veto:.*"status": "scheduled"'
expect "refusal ledgered" "$(cat $T/state/ledger.jsonl)" '"action": "refuse"'
$AI collect --date $D2 --json > /dev/null
expect "decided signal leaves the open list" "$(grep "$SID" $T/state/$D2/signals.jsonl)" '"decided": "card'
out=$($AI decide $SID link card-123)
expect "link records the card" "$out" '^OK link'
expect "status shows the demotion" "$($AI status)" 'demoted: helper-dedup until'

# --- 4. caps: 3 L0 per night, 5 cards per day (one card already today)
ids=( $(/usr/bin/python3 -I -c 'import json,sys; print(" ".join(json.loads(l)["id"] for l in open(sys.argv[1]) if not json.loads(l)["decided"]))' $T/state/$D2/signals.jsonl) )
r=()
for n in 1 2 3 4; do r+=( "$($AI decide ${ids[$n]} card --lane 0 --module demo --kind doc-fix | head -1 | cut -c1-40)" ); done
expect "3 L0 accepted" "${r[1]}|${r[2]}|${r[3]}" '^ACCEPT.*\|ACCEPT.*\|ACCEPT'
expect "4th L0 refused by the night cap" "${r[4]}" '^REFUSE cap: 3 lane-0'
out=$($AI decide ${ids[5]} card --lane 2 --module demo --kind new-module | head -1)
expect "5th card of the day (lane 2) accepted, blocked + wait:owner" "$out" 'wait:owner.*"status": "blocked"'
out=$($AI decide ${ids[6]} card --lane 1 --module demo --kind schedule-change | head -1)
expect "6th card refused by the day cap" "$out" '^REFUSE cap: 5 new cards'
expect "capped signal stays open" "$($AI collect --date $D2 --json)" '"signals": [1-9]'

# --- 5. policy lane: strictest wins
print '[[path]]\nglob = "agents/architect/*.md"\nlevel = "A2"' > $T/policy.toml
export ALTA_IMPROVE_NOW=$(epoch ${D3}T21:30:00)
$AI collect --date $D3 --json > /dev/null
pid=$(/usr/bin/python3 -I -c 'import json,sys; print([json.loads(l)["id"] for l in open(sys.argv[1]) if not json.loads(l)["decided"]][0])' $T/state/$D3/signals.jsonl)
out=$(ALTA_IMPROVE_POLICY=$T/policy.toml $AI decide $pid card --lane 0 --module demo --kind doc-fix --paths agents/architect/ARCHITECT.md)
expect "policy rates the path A2 -> lane 0 refused" "$out" '^REFUSE policy rates agents/architect/ARCHITECT.md is A2'

# --- 6. daily trigger: quiet day does not fire, open signals fire once per date
cat > $T/run-trigger.mjs <<'EOF'
import fs from 'node:fs';
const [,, file, out, stateJson] = process.argv;
const body = fs.readFileSync(file, 'utf8').replaceAll('{{home}}', '/nonexistent');
const fn = new (Object.getPrototypeOf(async function(){}).constructor)('trigger', 'exec', body);
const res = await fn({state: JSON.parse(stateJson)}, async () => ({aggregated: out}));
console.log(JSON.stringify(res));
EOF
if command -v node >/dev/null; then
  q=$(node $T/run-trigger.mjs $TRIG '{"date": "2026-03-05", "signals": 0, "new": 0, "total": 3, "warns": []}' '{}')
  expect "quiet day (0 open signals) -> no fire" "$q" '"fire":false'
  f=$(node $T/run-trigger.mjs $TRIG 'noise {"date": "2026-03-05", "signals": 2, "new": 1, "total": 4, "warns": ["source missing: x"]}' '{}')
  expect "open signals -> fire with the count and WARN lines" "$f" '"fire":true.*IMPROVE 2026-03-05: 2 open signals.*WARN source missing'
  g=$(node $T/run-trigger.mjs $TRIG '{"date": "2026-03-05", "signals": 2, "new": 1, "total": 4, "warns": []}' '{"firedDate": "2026-03-05"}')
  expect "same date already fired -> no second fire" "$g" '"fire":false'
  # a quiet day from the real collector: decide everything, then collect again
  for i in $(/usr/bin/python3 -I -c 'import json,sys; print(" ".join(json.loads(l)["id"] for l in open(sys.argv[1]) if not json.loads(l)["decided"]))' $T/state/$D3/signals.jsonl); do
    $AI decide $i drop --why "selftest" > /dev/null; done
  real=$($AI collect --date $D3 --json)
  expect "collector reports 0 open after every signal is decided" "$real" '"signals": 0'
  h=$(node $T/run-trigger.mjs $TRIG "$real" '{}')
  expect "real quiet-day collect -> trigger does not fire" "$h" '"fire":false'
else
  bad "node not found: trigger cases not run"
fi

# --- 7. check
out=$($AI check); rc=$?
expect "check passes on a healthy state" "$rc $out" '^0 .*OK alta-improve check'
print 'not json' >> $T/state/ledger.jsonl
out=$($AI check); rc=$?
expect "check FAILs when ledger.jsonl does not parse" "$rc $out" '^1 .*FAIL ledger.jsonl line'

print -r -- "== improve selftest: $fails FAIL"
[ $fails -eq 0 ]
