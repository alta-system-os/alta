#!/bin/zsh
# tests/selftest.sh   (tool inngest-spike) temp HOME, no network (a fake Event API on 127.0.0.1 only), fake journal.
# Verifies the bridge: allowlist, cursor (no double send), partial lines, journal ids as Inngest ids, a failed POST
# keeps the cursor, loopback-only API; the RAM probe (sample with fake ps/memory_pressure, summary); install.sh plan
# mode writes nothing; check.sh --install-only passes. Exit 0 = all pass.
set -uo pipefail
ROOT=${0:A:h:h}
PY=/opt/homebrew/bin/python3
T=$(mktemp -d)
trap 'kill $SRV 2>/dev/null; trash $T 2>/dev/null' EXIT
export HOME=$T/home
mkdir -p $HOME
export ALTA_EVENTS_DIR=$T/events INNGEST_SPIKE_STATE=$T/state INNGEST_EVENT_KEY=test-key
mkdir -p $ALTA_EVENTS_DIR
pass=0 failn=0
t() { if eval "$2"; then print "PASS $1"; pass=$((pass+1)); else print "FAIL $1"; failn=$((failn+1)); fi }

# Fake Event API: records each POST body to $T/posts.jsonl; answers 500 while $T/fail-mode exists.
cat > $T/srv.py <<'PY'
import http.server, json, os, sys
T = sys.argv[1]
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if os.path.exists(os.path.join(T, "fail-mode")) or self.path != "/e/test-key":
            self.send_response(500); self.end_headers(); return
        with open(os.path.join(T, "posts.jsonl"), "a") as f:
            f.write(json.dumps(json.loads(body)) + "\n")
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
        self.wfile.write(b'{"ids":[],"status":200}')
s = http.server.HTTPServer(("127.0.0.1", 0), H)
open(os.path.join(T, "port"), "w").write(str(s.server_port))
s.serve_forever()
PY
$PY -I $T/srv.py $T & SRV=$!
for i in {1..50}; do [[ -s $T/port ]] && break; sleep 0.1; done
export INNGEST_EVENT_API=http://127.0.0.1:$(<$T/port)

J=$ALTA_EVENTS_DIR/journal-2026-12.jsonl
ev() { print -r -- "{\"rec\":\"event\",\"event\":{\"v\":1,\"id\":\"ev-$1\",\"type\":\"$2\",\"tv\":1,\"source\":\"test\",\"ts\":\"2026-12-02T08:00:00Z\",\"parent\":null,\"data\":{\"ritual_id\":\"r1\"}}}"; }
{ ev 00000000000000000000000000000001 system.ping
  print -r -- '{"rec":"route","id":"ev-00000000000000000000000000000001","ts":"2026-12-02T08:00:00Z","target":"journal","result":"ok"}'
  ev 00000000000000000000000000000002 other.type
  ev 00000000000000000000000000000003 spike.ritual_started
  print -r -- 'not json'
} > $J
B=$ROOT/inngest-bridge.py
sent() { [[ -f $T/posts.jsonl ]] && $PY -I -c "import json,sys; print(sum(len(json.loads(l)) for l in open(sys.argv[1])))" $T/posts.jsonl || print 0; }
ids() { $PY -I -c "import json,sys; print(' '.join(e['id'] for l in open(sys.argv[1]) for e in json.loads(l)))" $T/posts.jsonl; }

out=$($PY -I $B run 2>&1)
t "first pass forwards only allowlisted types" '[[ $out == "OK forwarded 2 skipped 3" && $(sent) == 2 ]]'
t "Inngest ids are the journal ids" '[[ $(ids) == "ev-00000000000000000000000000000001 ev-00000000000000000000000000000003" ]]'
t "payload keeps name, alta envelope and data" '$PY -I -c "import json,sys; e=json.loads(open(sys.argv[1]).readline())[1]; assert e[\"name\"]==\"spike.ritual_started\" and e[\"data\"][\"alta\"][\"id\"]==e[\"id\"] and e[\"data\"][\"data\"][\"ritual_id\"]==\"r1\" and e[\"ts\"]==1796198400000" $T/posts.jsonl'
out=$($PY -I $B run 2>&1)
t "second pass sends nothing (cursor)" '[[ $out == "OK forwarded 0 skipped 0" && $(sent) == 2 ]]'

print -rn -- "$(ev 00000000000000000000000000000004 spike.owner_answered)" >> $J
out=$($PY -I $B run 2>&1)
t "a partial last line waits" '[[ $(sent) == 2 ]]'
print >> $J
out=$($PY -I $B run 2>&1)
t "the completed line is forwarded once" '[[ $out == "OK forwarded 1 skipped 0" && $(sent) == 3 ]]'

ev 00000000000000000000000000000005 system.ping >> $J
touch $T/fail-mode
out=$($PY -I $B run 2>&1); rc=$?
t "a failed POST is FAIL, exit 1" '[[ $rc == 1 && $out == FAIL* ]]'
trash $T/fail-mode
out=$($PY -I $B run 2>&1)
t "after the failure the event is sent once" '[[ $out == "OK forwarded 1 skipped 0" && $(sent) == 4 ]]'

out=$($PY -I $B run --dry-run 2>&1)
t "dry run sends nothing" '[[ $out == *"(dry run)" && $(sent) == 4 ]]'

cp $INNGEST_SPIKE_STATE/cursor-*.json $T/cursor.bak
trash $INNGEST_SPIKE_STATE/cursor-*.json
$PY -I $B run >/dev/null 2>&1
t "a lost cursor re-sends the same ids (Inngest dedupes on id)" '[[ $(ids | tr " " "\n" | sort | uniq -d | wc -l | tr -d " ") == 4 ]]'

ev 00000000000000000000000000000006 system.ping >> $J
out=$(INNGEST_EVENT_API=http://example.com:8288 $PY -I $B run 2>&1)
t "a non-loopback Event API is refused" '[[ $out == *"must be http on loopback"* ]]'

print "# test\nsystem.ping" > $T/allow
ev 00000000000000000000000000000007 spike.ritual_started >> $J
out=$(INNGEST_BRIDGE_ALLOWLIST=$T/allow $PY -I $B run 2>&1)
t "allowlist override (spike type now skipped, pending ping sent)" '[[ $out == "OK forwarded 1 skipped 1" ]]'
t "status is read-only and lists the cursor" '$PY -I $B status | grep -q "^OK status"'

# spike-demo: demo overlay + demo journal (alta-event when on PATH, else a plain envelope), then a bridge pass
before=$(sent)
out=$(zsh $ROOT/scripts/spike-demo.sh start r9 mail calendar 2>&1)
t "spike-demo start forwards spike.ritual_started from the demo journal" '[[ $out == *"OK forwarded 1"* && $(sent) == $((before+1)) ]] && tail -1 $T/posts.jsonl | grep -q "\"ritual_id\": \"r9\""'
out=$(zsh $ROOT/scripts/spike-demo.sh answer r9 "ok go" 2>&1)
t "spike-demo answer forwards spike.owner_answered" '[[ $out == *"OK forwarded 1"* ]] && tail -1 $T/posts.jsonl | grep -q "spike.owner_answered"'
out=$(PATH=/usr/bin:/bin zsh $ROOT/scripts/spike-demo.sh start r10 2>&1)
t "spike-demo without alta-event falls back to a plain envelope" '[[ $out == *"plain envelope"* && $out == *"OK forwarded 1"* ]]'
t "the real journal dir is untouched by the demo" '[[ ! -e $INNGEST_SPIKE_STATE/../events-real ]] && [[ $(ls $ALTA_EVENTS_DIR) == "journal-2026-12.jsonl" ]]'

# RAM probe
print -r -- '#!/bin/zsh
print " 102400 /x/inngest-spike/bin/inngest start --host 127.0.0.1"
print "  51200 /opt/homebrew/bin/node --disable-warning=ExperimentalWarning src/main.ts"
print "   9999 /usr/bin/something"' > $T/ps; chmod +x $T/ps
print -r -- '#!/bin/zsh
print "System-wide memory free percentage: 42%"' > $T/mp; chmod +x $T/mp
out=$(INNGEST_RAM_PS=$T/ps INNGEST_RAM_MP=$T/mp zsh $ROOT/inngest-ram.sh sample)
t "ram sample" '[[ $out == "OK sample inngest=100.0MB worker=50.0MB free=42%" ]] && tail -1 $INNGEST_SPIKE_STATE/ram.csv | grep -q ",100.0,50.0,42$"'
out=$(zsh $ROOT/inngest-ram.sh summary)
t "ram summary" '[[ $out == *"inngest_rss_mb: median 100.0 p95 100.0 max 100.0"* && $out == *"OK summary" ]]'

# file key store (fallback when the login Keychain is locked to SSH)
mkdir -p -m 700 $HOME/.config/alta/inngest-spike
( umask 077; print "event-key=test-key\nsigning-key=abc" > $HOME/.config/alta/inngest-spike/keys.env )
ev 00000000000000000000000000000008 system.ping >> $J
out=$(env -u INNGEST_EVENT_KEY $PY -I $B run 2>&1)
t "bridge reads the event key from the file store" '[[ $out == "OK forwarded 1 skipped 0" ]]'
t "the file store is found by default when keys.env exists" 'source $ROOT/bin/inngest-spike-keys.zsh; [[ $(spike_keystore) == file && $(spike_key signing-key) == abc ]]'
t "INNGEST_SPIKE_KEYSTORE=keychain overrides the file" 'source $ROOT/bin/inngest-spike-keys.zsh; [[ $(INNGEST_SPIKE_KEYSTORE=keychain spike_keystore) == keychain ]]'
out=$(zsh $ROOT/scripts/install.sh --keystore file --link-dir $T/bin 2>&1)
t "install plan with --keystore file keeps the existing file keys" '[[ $out == *"KEEP file key store event-key"* && $out != *Keychain* ]]'
trash $HOME/.config/alta/inngest-spike
out=$(zsh $ROOT/scripts/install.sh --keystore file --link-dir $T/bin 2>&1)
t "install plan with --keystore file would create, writes nothing" '[[ $out == *"CREATE file key store signing-key"* && ! -e $HOME/.config/alta/inngest-spike ]]'

# install.sh plan: nothing written; check.sh structural
out=$(zsh $ROOT/scripts/install.sh --link-dir $T/bin 2>&1); rc=$?
t "install.sh plan writes nothing" '[[ $rc == 0 && $out == *"OK plan"* && ! -e $T/bin && ! -e $INNGEST_SPIKE_STATE/bin && ! -d $HOME/Library/LaunchAgents ]]'
out=$(zsh $ROOT/scripts/install.sh --uninstall --purge 2>&1); rc=$?
t "uninstall plan writes nothing" '[[ $rc == 0 && $out == *"OK plan"* && -d $INNGEST_SPIKE_STATE ]]'
out=$(zsh $ROOT/scripts/check.sh --install-only 2>&1)
t "check.sh --install-only passes" '[[ $? == 0 && $out != *FAIL* && $out == *END ]]'

print "selftest: $pass passed, $failn failed"
(( failn == 0 ))
