#!/bin/zsh
# tests/selftest.sh: install.sh, check.sh and a full synthesis against a stub TTS server on 127.0.0.1, in a temp HOME
# (never touches the real home or config). Needs ffmpeg, ffprobe and jq.
set -uo pipefail
ROOT=${0:A:h:h}
export PATH=$PATH:/opt/homebrew/bin
for b in ffmpeg ffprobe jq; do command -v $b >/dev/null || { print "selftest: SKIP ($b missing)"; exit 0; }; done
T=$(mktemp -d "${TMPDIR:-/tmp}/local-tts-selftest.XXXXXX"); T=${T:A}
unset XDG_CONFIG_HOME XDG_DATA_HOME LOCAL_TTS_CONFIG LOCAL_TTS_CONFIG_KEY LOCAL_TTS_BASE_URL LOCAL_TTS_MODEL \
  LOCAL_TTS_REF_AUDIO LOCAL_TTS_REF_TEXT LOCAL_TTS_LANG LOCAL_TTS_LINK_DIR
SRV=""
trap '[[ -n $SRV ]] && kill $SRV 2>/dev/null; rm -rf $T' EXIT
pass=0; failn=0
t() { local name=$1; shift; if "$@" >$T/out 2>&1; then pass=$((pass+1)); print "ok   $name"; else failn=$((failn+1)); print "FAIL $name"; sed 's/^/     /' $T/out; fi }
not() { ! "$@"; }
H=$T/home; mkdir -p $H
inst() { HOME=$H zsh $ROOT/scripts/install.sh "$@"; }
chk() { HOME=$H LOCAL_TTS_CONFIG=$T/cfg.json zsh $ROOT/scripts/check.sh "$@"; }
L=$H/.local/bin/tts-synth.sh

# stub server: GET /v1/models; POST /v1/audio/speech logs the JSON body and returns a 0.3 s WAV.
# The first POST after $T/fail-once appears fails with 500 (retry test).
ffmpeg -hide_banner -loglevel error -f lavfi -i sine=frequency=440:sample_rate=16000 -t 0.3 $T/tone.wav
cat > $T/stub.py <<'EOF'
import http.server, json, os, sys
T = sys.argv[1]
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        if self.path == "/v1/models":
            b = b'{"data":[]}'; self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
        else: self.send_response(404); self.end_headers()
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if os.path.exists(f"{T}/fail-once"):
            os.remove(f"{T}/fail-once"); self.send_response(500); self.end_headers(); return
        with open(f"{T}/requests.jsonl", "ab") as f: f.write(body + b"\n")   # one JSON value per request (pretty-printed)
        w = open(f"{T}/tone.wav", "rb").read()
        self.send_response(200); self.send_header("Content-Type", "audio/wav"); self.send_header("Content-Length", str(len(w))); self.end_headers(); self.wfile.write(w)
s = http.server.HTTPServer(("127.0.0.1", 0), H)
open(f"{T}/port", "w").write(str(s.server_address[1])); s.serve_forever()
EOF
/usr/bin/python3 -I $T/stub.py $T & SRV=$!
for i in {1..50}; do [[ -s $T/port ]] && break; sleep 0.1; done
P=$(<$T/port)
print -r -- "{\"baseUrl\":\"http://127.0.0.1:$P/v1\",\"model\":\"stub-model\",\"extraBody\":{\"ref_audio\":\"/x/ref.wav\",\"ref_text\":\"hello\",\"lang_code\":\"xx\"}}" > $T/cfg.json
print -r -- "{\"tts\":{\"providers\":{\"openai\":{\"baseUrl\":\"http://127.0.0.1:$P/v1\",\"model\":\"stub-model\"}}}}" > $T/cfg-bare.json
print -r -- "{\"baseUrl\":\"http://127.0.0.1:9/v1\",\"model\":\"m\"}" > $T/cfg-down.json
synth() { HOME=$H LOCAL_TTS_CONFIG=${CFG:-$T/cfg.json} LOCAL_TTS_CONFIG_KEY=${KEY:-} bash $L "$@"; }

t "check fails on an empty HOME" not chk
t "install links the command and exits 0" eval 'inst && [[ -L $L && ${L:A} == $ROOT/tts-synth.sh ]]'
t "install again: KEEP (idempotent)" eval 'out=$(inst) && [[ $out == *"KEEP $L"* ]]'
t "check passes once installed (stub server up)" chk
t "check FAILs when the server is down" eval 'out=$(HOME=$H LOCAL_TTS_CONFIG=$T/cfg-down.json zsh $ROOT/scripts/check.sh); [[ $? -ne 0 && $out == *"unreachable"* ]]'
mkdir -p $T/old && cp $ROOT/tts-synth.sh $T/old/ && ln -sfn $T/old/tts-synth.sh $L
t "check WARNs (exit 0) on a link to another copy" eval 'out=$(chk) && [[ $out == *"WARN"*"another copy"* ]]'
t "install re-points it" eval 'out=$(inst) && [[ $out == *RELINK* && ${L:A} == $ROOT/tts-synth.sh ]]'
rm $T/old/tts-synth.sh; ln -sfn $T/old/tts-synth.sh $L
t "check FAILs on a dangling link" not chk
inst >/dev/null

printf 'First paragraph.\n\n[pause]\n\nSecond one. It has two sentences that are long enough to split here.\n' > $T/in.txt
t "usage error without arguments (exit 2)" eval 'synth >/dev/null 2>&1; [[ $? -eq 2 ]]'
t "synthesis to ogg: 3 chunks (long paragraph split at --max-chars 40)" eval 'out=$(synth $T/in.txt $T/o/out.ogg --max-chars 40) && [[ $out == *"chunks=3"* && -s $T/o/out.ogg ]]'
t "request body carries model, ref voice and lang_code from the config" eval 'jq -s -e ".[0] | .model==\"stub-model\" and .ref_audio==\"/x/ref.wav\" and .ref_text==\"hello\" and .lang_code==\"xx\" and .response_format==\"wav\"" $T/requests.jsonl >/dev/null'
: > $T/requests.jsonl
t "block read at LOCAL_TTS_CONFIG_KEY; no lang_code, no ref voice: neither is sent" eval 'CFG=$T/cfg-bare.json KEY=tts.providers.openai synth $T/in.txt $T/o/out.mp3 >/dev/null && jq -e "has(\"lang_code\")|not" $T/requests.jsonl >/dev/null && jq -e "has(\"ref_audio\")|not" $T/requests.jsonl >/dev/null && [[ -s $T/o/out.mp3 ]]'
: > $T/requests.jsonl
t "--lang and --model flags override the config" eval 'synth $T/in.txt $T/o/out.wav --lang yy --model other >/dev/null && jq -s -e ".[0] | .lang_code==\"yy\" and .model==\"other\"" $T/requests.jsonl >/dev/null'
: > $T/requests.jsonl
t "environment overrides the config file" eval 'LOCAL_TTS_MODEL=envm LOCAL_TTS_LANG=zz synth $T/in.txt $T/o/env.wav >/dev/null && jq -s -e ".[0] | .model==\"envm\" and .lang_code==\"zz\"" $T/requests.jsonl >/dev/null'
: > $T/requests.jsonl
t "no config file at all and no model: exit 2" eval 'CFG=$T/none.json synth $T/in.txt $T/o/x.wav >/dev/null 2>&1; [[ $? -eq 2 ]]'
t "LOCAL_TTS_BASE_URL alone with --model works without a config file" eval 'CFG=$T/none.json LOCAL_TTS_BASE_URL=http://127.0.0.1:$P/v1 synth $T/in.txt $T/o/nocfg.wav --model m2 >/dev/null && jq -s -e ".[0].model==\"m2\"" $T/requests.jsonl >/dev/null'
: > $T/requests.jsonl
t "a bad LOCAL_TTS_CONFIG_KEY is refused (exit 2)" eval 'KEY="a;b" synth $T/in.txt $T/o/x.wav >/dev/null 2>&1; [[ $? -eq 2 ]]'
touch $T/fail-once
t "a failed chunk is retried" eval 'out=$(synth $T/in.txt $T/o/retry.wav) && [[ $out == *"chunks=2"* && ! -e $T/fail-once ]]'
t "server down: exit 1 with the chunk error" eval 'CFG=$T/cfg-down.json synth $T/in.txt $T/o/down.wav >/dev/null 2>$T/err; [[ $? -eq 1 ]] && grep -q "synthesis failed on chunk 0" $T/err'
print "selftest: $pass passed, $failn failed"
(( failn == 0 ))
