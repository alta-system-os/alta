#!/bin/zsh
# reviewer-fresh.sh [selftest] : start the Reviewer (core) from a fresh context before a review hand-off, when it is idle.
#
# Called by main in the same turn as moving a card to `review` (templates/main-workspace/task-board.md, "Review
# hand-off"), right before sessions_send to agentId reviewer. Each review then starts with only the charter and the
# card, which keeps token use down and stops one review from leaking into the next.
#   - every session of agent reviewer in a terminal status (task-dispatch.py IDLE_SESSION_STATUS plus `killed`), or with
#     no status when the Gateway confirms no active run (sessions.describe: hasActiveRun false, activeRunIds empty) ->
#     archived through the Gateway (`openclaw sessions archive`): recoverable, transcripts stay searchable. Never deleted.
#     The main session (agent:reviewer:main) cannot be archived: it is reset (`gateway call sessions.reset`), only idle.
#   - a session still working (any other status) -> nothing touched: a review in progress is never cut.
# Output: one line. OK fresh | OK reset <n> | SKIP busy <key> <status> | FAIL <reason>. Exit 0, except FAIL = 1.
# A FAIL never blocks the hand-off: main sends the card to the Reviewer anyway and notes it.
# Env: OPENCLAW_BIN (default: openclaw on PATH). No secret read, no network beyond the local Gateway.
set -euo pipefail
PY=/usr/bin/python3

fresh() {
  local js OC=${OPENCLAW_BIN:-openclaw}
  js=$("$OC" sessions --agent reviewer --json --limit all 2>/dev/null) || { print "FAIL sessions: openclaw sessions --agent reviewer failed"; return 1; }
  local plan
  plan=$(print -r -- "$js" | OC="$OC" "$PY" -I -c '
import json, os, subprocess, sys
IDLE = {"done", "idle", "completed", "complete", "failed", "error", "aborted", "cancelled", "canceled", "timeout",
        "timed_out", "ended", "closed", "killed"}

def no_active_run(key):
    """No status (most sessions, and one just reset): idle only when the Gateway says no run is active."""
    try:
        out = subprocess.run([os.environ["OC"], "gateway", "call", "sessions.describe", "--json", "--params",
                              json.dumps({"key": key})], capture_output=True, text=True, timeout=30).stdout
        x = json.loads(out)
        x = x.get("session", x)
    except Exception:
        return False
    return x.get("hasActiveRun") is False and not (x.get("activeRunIds") or [])

def idle(x):
    st = str(x.get("status") or "").lower()
    return st in IDLE or (st == "" and bool(x.get("key")) and no_active_run(str(x["key"])))
try:
    d = json.loads(sys.stdin.read() or "{}")
except ValueError:
    print("FAIL sessions: unreadable JSON"); sys.exit(0)
s = d.get("sessions") if isinstance(d, dict) else None
if not isinstance(s, list):
    print("FAIL sessions: no sessions array"); sys.exit(0)
busy = [x for x in s if isinstance(x, dict) and not idle(x)]
if busy:
    print("BUSY %s %s" % (busy[0].get("key"), busy[0].get("status") or "unknown")); sys.exit(0)
keys = [str(x["key"]) for x in s if isinstance(x, dict) and x.get("key")]
print("KEYS " + " ".join(keys))
') || { print "FAIL sessions: parse error"; return 1; }
  case $plan in
    FAIL*) print -r -- "$plan"; return 1 ;;
    BUSY*) print -r -- "SKIP busy ${plan#BUSY }"; return 0 ;;
  esac
  local -a keys mains others
  keys=(${=plan#KEYS})
  if (( ${#keys} == 0 )); then print "OK fresh"; return 0; fi
  mains=(${(M)keys:#agent:reviewer:main})       # an agent's main session cannot be archived: it is reset instead
  others=(${keys:#agent:reviewer:main})
  if (( ${#others} )) && ! "$OC" sessions archive --agent reviewer "${others[@]}" >/dev/null 2>&1; then
    print "FAIL archive: openclaw sessions archive refused ${#others} session(s)"; return 1
  fi
  local k
  for k in "${mains[@]}"; do
    if ! "$OC" gateway call sessions.reset --params "{\"key\":\"$k\"}" >/dev/null 2>&1; then
      print "FAIL reset: sessions.reset refused $k"; return 1
    fi
  done
  print "OK reset ${#keys}"
}

selftest() {
  local td=$(mktemp -d) n=0 bad=0 out rc
  trap "rm -rf '$td'" EXIT
  cat > $td/openclaw <<'FAKE'
#!/bin/zsh
print -r -- "$*" >> "$FAKE_DIR/log"
if [[ "$1 $2" == "sessions --agent" ]]; then
  [[ -f "$FAKE_DIR/fail" ]] && exit 1
  cat "$FAKE_DIR/sessions.json"; exit 0
fi
[[ "$1 $2" == "sessions archive" ]] && { [[ " $* " == *" agent:reviewer:main "* ]] && exit 1; exit 0; }
[[ "$1 $2 $3" == "gateway call sessions.reset" ]] && exit 0
if [[ "$1 $2 $3" == "gateway call sessions.describe" ]]; then
  /usr/bin/python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1])); k=json.loads(sys.argv[2])["key"]; print(json.dumps({"session": d[k]})) if k in d else sys.exit(1)' "$FAKE_DIR/describe.json" "$6"
  exit $?
fi
exit 2
FAKE
  chmod +x $td/openclaw
  export FAKE_DIR=$td OPENCLAW_BIN=$td/openclaw
  t() { n=$((n + 1)); if [[ $2 == $3 ]]; then print "PASS $1"; else bad=$((bad + 1)); print "FAIL $1: got '$2', want '$3'"; fi }
  print '{"sessions":[]}' > $td/sessions.json; : > $td/log
  t "no session: nothing to do" "$(fresh)" "OK fresh"
  print '{"sessions":[{"key":"agent:reviewer:main","status":"done"},{"key":"agent:reviewer:x","status":"failed"}]}' > $td/sessions.json; : > $td/log
  t "idle sessions archived" "$(fresh)" "OK reset 2"
  t "subagent session archived" "$(grep -c '^sessions archive --agent reviewer agent:reviewer:x$' $td/log || true)" "1"
  t "main session reset, not archived" "$(grep -c 'sessions.reset --params {\"key\":\"agent:reviewer:main\"}' $td/log || true)" "1"
  print '{"sessions":[{"key":"agent:reviewer:main","status":"done"},{"key":"agent:reviewer:y","status":"running"}]}' > $td/sessions.json; : > $td/log
  t "a review in progress is never cut" "$(fresh)" "SKIP busy agent:reviewer:y running"
  t "nothing archived while busy" "$(grep -c archive $td/log || true)" "0"
  print '{"sessions":[{"key":"agent:reviewer:main"}]}' > $td/sessions.json; : > $td/log
  print '{"agent:reviewer:main":{"hasActiveRun":false,"activeRunIds":[]}}' > $td/describe.json
  t "a session just reset (no status, no active run) is idle" "$(fresh)" "OK reset 1"
  print '{"agent:reviewer:main":{"hasActiveRun":true,"activeRunIds":["r1"]}}' > $td/describe.json; : > $td/log
  t "no status but an active run: never cut" "$(fresh)" "SKIP busy agent:reviewer:main unknown"
  print '{}' > $td/describe.json; : > $td/log
  t "no status, state unreadable: treated as busy" "$(fresh)" "SKIP busy agent:reviewer:main unknown"
  t "nothing touched when unsure" "$(grep -c -E 'archive|reset' $td/log || true)" "0"
  print '{"sessions":[{"key":"agent:reviewer:main","status":"killed"}]}' > $td/sessions.json; : > $td/log
  t "a killed main session is idle (reset)" "$(fresh)" "OK reset 1"
  print '{"nope":1}' > $td/sessions.json
  out=$(fresh) && rc=0 || rc=$?; t "unreadable list: FAIL, exit 1" "$out $rc" "FAIL sessions: no sessions array 1"
  touch $td/fail
  out=$(fresh) && rc=0 || rc=$?; t "openclaw down: FAIL, exit 1" "$out $rc" "FAIL sessions: openclaw sessions --agent reviewer failed 1"
  print "$( (( bad )) && print FAIL || print OK ) reviewer-fresh selftest: $((n - bad))/$n passed"
  (( bad == 0 ))
}

case ${1:-} in
  selftest) selftest ;;
  "") fresh ;;
  *) print "usage: reviewer-fresh.sh [selftest]" >&2; exit 2 ;;
esac
