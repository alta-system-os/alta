#!/bin/bash
# install.sh step 13 with the memory key pasted in the Alta window (cloud embeddings): the handoff file is read once and
# deleted, the key reaches alta-bootstrap through its environment only (S3 sees the provider ready), then it is saved
# in gbrain's own config file (merged, 0600) and dropped from the environment. Never in argv or the output.
# Runs the real install.sh blocks with a stand-in for alta-bootstrap.
set -eu
cd "$(dirname "$0")/../.." || exit 1
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
case "$T" in /*) ;; *) exit 1 ;; esac
fail() { printf 'Test failed: %s\n' "$*" >&2; exit 1; }
KEY="sk-proj-$(printf 'k%.0s' $(seq 40))"
slice() { awk -v a="$1" -v b="$2" 'index($0, a){p=1} p{print} p && index($0, b){exit}' install.sh; }
{ slice "EMBKEY_PYCODE='" "print(p); print(k)"; echo "'"
  slice "GBRAIN_KEY_PYCODE='" 'os.replace(tmp, path)'; echo "'"; } > "$T/defs.sh"
slice '# The memory key pasted in the Alta window: read once' '[ -z "$EMB_KEY" ] || ok' > "$T/read.sh"; echo '  fi' >> "$T/read.sh"
slice '  if [ -n "$EMB_KEY" ]; then' '    EMB_KEY=""' > "$T/save.sh"; echo '  fi' >> "$T/save.sh"
grep -q 'embeddings.json' "$T/read.sh" && grep -q 'GBRAIN_KEY_PYCODE' "$T/save.sh" || fail "install.sh slices"

run() {   # run HANDOFF_JSON [config.json content] -> output in $T/out, bootstrap calls in $T/boot.log
  rm -rf "$T/w" "$T/home" "$T/boot.log"; mkdir -p "$T/w" "$T/home/.gbrain"
  [ -z "$1" ] || { printf '%s' "$1" > "$T/w/embeddings.json"; chmod 600 "$T/w/embeddings.json"; }
  [ -z "${2:-}" ] || { printf '%s' "$2" > "$T/home/.gbrain/config.json"; chmod 600 "$T/home/.gbrain/config.json"; }
  cat > "$T/run.sh" <<EOF
set -eu
ok() { echo "OK \$*"; }; warn() { echo "WARN \$*"; }
answers_python() { echo python3; }
bootstrap_run() { echo "argv=\$* openai=\${OPENAI_API_KEY:+set} voyage=\${VOYAGE_API_KEY:+set} match=\$([ "\${OPENAI_API_KEY:-\${VOYAGE_API_KEY:-}}" = "$KEY" ] && echo yes)" >> "$T/boot.log"; }
unset OPENAI_API_KEY VOYAGE_API_KEY
HOME="$T/home"; WELCOME_TMP="$T/w"
$(cat "$T/defs.sh")
$(cat "$T/read.sh")
bootstrap_run plan --non-interactive
bootstrap_run apply --yes
$(cat "$T/save.sh")
echo "after openai=\${OPENAI_API_KEY:+set} voyage=\${VOYAGE_API_KEY:+set} key=\${EMB_KEY:+set}"
EOF
  bash "$T/run.sh" > "$T/out" 2>&1 || { cat "$T/out"; fail "step 13 blocks exited"; }
}

# 1. an OpenAI key: to plan and apply in their env only, then saved in gbrain's config (merged, 0600), env cleared
run "{\"provider\":\"openai\",\"key\":\"$KEY\"}" '{"engine":"postgres"}'
[ ! -e "$T/w/embeddings.json" ] || fail "handoff file not deleted"
[ "$(grep -c 'openai=set voyage= match=yes' "$T/boot.log")" = 2 ] || { cat "$T/boot.log"; fail "key not in plan and apply env"; }
grep -q "$KEY" "$T/boot.log" && fail "key in an alta-bootstrap argv"
grep -q "$KEY" "$T/out" && fail "key printed"
python3 -c "import json,sys; c=json.load(open(sys.argv[1])); sys.exit(0 if c=={'engine':'postgres','openai_api_key':sys.argv[2]} else 1)" "$T/home/.gbrain/config.json" "$KEY" || fail "gbrain config not merged"
[ "$(stat -f '%Lp' "$T/home/.gbrain/config.json" 2>/dev/null || stat -c '%a' "$T/home/.gbrain/config.json")" = 600 ] || fail "gbrain config not 0600"
grep -q "OK your openai key is saved for your memory" "$T/out" || fail "not reported"
grep -q 'after openai= voyage= key=$' "$T/out" || fail "key left in the environment"
echo "PASS openai: read once and deleted, in alta-bootstrap's env only, saved in gbrain's config (merged, 0600), env cleared"

# 2. a Voyage key
VK="pa-$(printf 'v%.0s' $(seq 30))"
run "{\"provider\":\"voyage\",\"key\":\"$VK\"}" '{}'
grep -q 'openai= voyage=set' "$T/boot.log" || fail "voyage key not in env"
grep -q "\"voyage_api_key\": \"$VK\"" "$T/home/.gbrain/config.json" || fail "voyage key not saved"
echo "PASS voyage: same path, voyage_api_key"

# 3. a malformed handoff: dropped, nothing in env or config
run '{"provider":"openai","key":"sk-short"}' '{}'
[ ! -e "$T/w/embeddings.json" ] || fail "bad handoff not deleted"
grep -q 'WARN the memory key from the Alta window did not check out' "$T/out" || fail "bad key not reported"
grep -q 'openai=set\|voyage=set' "$T/boot.log" && fail "bad key in env"
[ "$(cat "$T/home/.gbrain/config.json")" = '{}' ] || fail "bad key saved"
echo "PASS malformed: dropped, nothing in env or config"

# 4. gbrain never initialised (no config.json): not created here, the Daemon helps later
run "{\"provider\":\"openai\",\"key\":\"$KEY\"}" ''
[ ! -e "$T/home/.gbrain/config.json" ] || fail "config.json created"
grep -q 'WARN your openai key could not be saved for your memory yet' "$T/out" || fail "missing config not reported"
echo "PASS no gbrain config: nothing created, reported"

# 5. no handoff: nothing happens
run '' '{}'
grep -q 'openai=set\|voyage=set' "$T/boot.log" && fail "env set without a key"
grep -q 'WARN\|OK' "$T/out" && { cat "$T/out"; fail "output without a key"; }
echo "PASS no handoff: nothing"
