#!/bin/zsh
# scripts/spike-demo.sh start <ritual_id> [item...] | answer <ritual_id> <text> | ping | runs [N]     (tool inngest-spike)
#
# Drives the spike end to end on the machine where it is installed, without touching the owner's journal or overlay:
#   start / answer  emit spike.ritual_started / spike.owner_answered into a demo journal
#                   (~/.local/share/inngest-spike/demo-journal) with a demo overlay that declares the two spike types
#                   (ALTA_EVENTS_DIR + ALTA_EVENTS_OVERLAY), through alta-event when installed, else a plain envelope;
#                   then one bridge pass on that journal.
#   ping            alta-event emit system.ping into the REAL journal (the owner's go covers this probe), then a bridge
#                   pass on it. Without alta-event: the demo journal.
#   runs [N]        last N runs (default 5) from the local REST API: function, status, output (variant, summary).
#                   The signing key is read from the Keychain into a header only, never printed.
set -euo pipefail
ROOT=${0:A:h:h}
STATE=${INNGEST_SPIKE_STATE:-$HOME/.local/share/inngest-spike}
DJ=$STATE/demo-journal OVL=$STATE/demo-overlay.toml
PY=/opt/homebrew/bin/python3
BRIDGE=$ROOT/inngest-bridge.py
AE=$(command -v alta-event || true)

overlay() {
  mkdir -p -m 700 $DJ
  cat > $OVL <<'EOF'
# Demo overlay of the Inngest spike (never the owner's overlays/events/types.toml).
schema = 1
[types."spike.ritual_started"]
version = 1
description = "Inngest spike: a ritual started (demo journal only)"
required = ["ritual_id"]
[types."spike.owner_answered"]
version = 1
description = "Inngest spike: the owner answered a ritual (demo journal only)"
required = ["ritual_id", "answer"]
EOF
}

emit_demo() {  # type json
  overlay
  if [[ -n $AE ]] && ALTA_EVENTS_DIR=$DJ ALTA_EVENTS_OVERLAY=$OVL $AE emit $1 --data $2 --source events; then return; fi
  print "WARN alta-event unavailable or refused the demo overlay: plain envelope in the demo journal"
  $PY -I - $DJ $1 $2 <<'PY'
import datetime, json, os, sys, uuid
d, t, data = sys.argv[1], sys.argv[2], json.loads(sys.argv[3])
now = datetime.datetime.now(datetime.timezone.utc)
ev = {"v": 1, "id": "ev-" + uuid.uuid4().hex, "type": t, "tv": 1, "source": "events", "ts": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "parent": None, "data": data}
fd = os.open(os.path.join(d, f"journal-{now:%Y-%m}.jsonl"), os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
os.write(fd, (json.dumps({"rec": "event", "event": ev}, separators=(",", ":")) + "\n").encode()); os.close(fd)
print(f"OK {ev['id']} journaled")
PY
}

json() { $PY -I -c 'import json,sys; print(json.dumps(dict(zip(sys.argv[1::2], sys.argv[2::2]))))' "$@"; }

case ${1:-} in
  start)
    rid=${2:?ritual id}; shift 2
    data=$($PY -I -c 'import json,sys; print(json.dumps({"ritual_id": sys.argv[1], "items": sys.argv[2:]}))' $rid "$@")
    emit_demo spike.ritual_started $data
    $PY -I $BRIDGE run --journal-dir $DJ ;;
  answer)
    emit_demo spike.owner_answered "$(json ritual_id ${2:?ritual id} answer ${3:?answer text})"
    $PY -I $BRIDGE run --journal-dir $DJ ;;
  ping)
    if [[ -n $AE ]]; then $AE emit system.ping --data '{"note":"inngest spike probe"}' --source events; $PY -I $BRIDGE run
    else emit_demo system.ping '{"note":"inngest spike probe"}'; $PY -I $BRIDGE run --journal-dir $DJ; fi ;;
  runs)
    n=${2:-5}
    K=$(/usr/bin/security find-generic-password -s alta-inngest -a signing-key -w)
    curl -fsS -m 10 -K - "http://127.0.0.1:8288/v1/events?limit=$n" <<<"header = \"Authorization: Bearer $K\"" > $STATE/.events.json
    for iid in $($PY -I -c 'import json,sys; [print(e["internal_id"]) for e in json.load(open(sys.argv[1]))["data"]]' $STATE/.events.json); do
      curl -fsS -m 10 -K - "http://127.0.0.1:8288/v1/events/$iid/runs" <<<"header = \"Authorization: Bearer $K\""
      print
    done | $PY -I -c '
import json, sys
ev = {e["internal_id"]: e["name"] for e in json.load(open(sys.argv[1]))["data"]}
for line in sys.stdin:
    if not line.strip(): continue
    for r in json.loads(line).get("data") or []:
        out = r.get("output")
        print(r["run_started_at"], ev.get(r["event_id"], "?"), r["run_id"], r["status"], json.dumps(out)[:200] if out is not None else "")
' $STATE/.events.json
    unset K; trash $STATE/.events.json
    print "OK runs" ;;
  *) sed -n '2,15p' $0; exit 2 ;;
esac
