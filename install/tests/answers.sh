#!/bin/bash
# install.sh --answers / ALTA_ANSWERS: decode, validate known keys only, 0600 file, merge, workflow mapping,
# Telegram skip lookup. Runs the real installer blocks against a temp HOME; installs nothing.
set -eu
cd "$(dirname "$0")/../.." || exit 1
ROOT=$PWD
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
case "$T" in /*) ;; *) exit 1 ;; esac
export HOME="$T/home"; mkdir -p "$HOME"
FILE="$HOME/.config/alta/onboarding.json"
fail() { printf 'Test failed: %s\n' "$*" >&2; exit 1; }

# The page's own encoder (index.html b64url) produces the values, so web and installer cannot drift apart.
enc() { node -e '
const src=require("fs").readFileSync(process.argv[1],"utf8");
const m=src.match(/function b64url\(o\)\{[^\n]*\}/); if(!m) process.exit(9);
eval(m[0]); process.stdout.write(b64url(JSON.parse(process.argv[2])));' "$ROOT/install/onboarding/journey/index.html" "$1"; }

# 1. Arguments (the real block at the top of install.sh)
awk '/^# ---------- Arguments: onboarding answers/{p=1} /^COMPUTER_NAME=/{p=0} p' install.sh > "$T/args.sh"
printf 'set -u\n%s\nprintf "%%s" "$ANSWERS_B64"\n' "$(cat "$T/args.sh")" > "$T/args-probe.sh"
[ "$(bash "$T/args-probe.sh" --answers abc_-1)" = abc_-1 ] || fail "--answers value"
[ "$(bash "$T/args-probe.sh" --answers=xyz)" = xyz ] || fail "--answers=value"
[ "$(ALTA_ANSWERS=envv bash "$T/args-probe.sh")" = envv ] || fail "ALTA_ANSWERS"
[ "$(ALTA_ANSWERS=envv bash "$T/args-probe.sh" --answers argv)" = argv ] || fail "argv wins over env"
if bash "$T/args-probe.sh" --answers 2>/dev/null; then fail "empty --answers accepted"; fi
if bash "$T/args-probe.sh" --bogus 2>/dev/null; then fail "unknown argument accepted"; fi
# the real installer stops on a bad argument before any step runs (no log, no sudo, nothing written)
rc=0; bash install.sh --bogus >/dev/null 2>&1 || rc=$?
[ "$rc" = 2 ] && [ ! -e "$HOME/Library" ] || fail "install.sh --bogus must exit 2 before doing anything (rc $rc)"
echo "PASS arguments: --answers X, --answers=X, ALTA_ANSWERS, argv over env, empty/unknown rejected before any step"

# 2. Import (the real functions)
{
  printf '%s\n' 'set -u' 'ok() { echo "OK $*"; }' 'warn() { echo "WARN $*"; }'
  awk '/^# ---------- Onboarding answers \(--answers/{p=1} /^# ---------- 0. Preflight/{p=0} p' "$ROOT/install.sh"
  printf '%s\n' 'ANSWERS_B64="$1"; answers_import; echo "IMPORTED=$ANSWERS_IMPORTED WF=$ANSWERS_WORKFLOWS"'
} > "$T/import.sh"
run() { bash "$T/import.sh" "$1"; }

full='{"daemon_name":"Élodie","telegram":"later","briefing":"yes","briefing_time":"06:30","tablet":"remarkable","import_ai":"no","first_priority":"Help me prepare each day."}'
out="$(run "$(enc "$full")")"
case "$out" in *"IMPORTED=1 WF=briefing,remarkable"*) ;; *) fail "valid answers: $out" ;; esac
[ "$(stat -f '%Lp' "$FILE" 2>/dev/null || stat -c '%a' "$FILE")" = 600 ] || fail "file mode not 0600"
python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1],encoding="utf-8")); assert d["daemon_name"]=="Élodie" and d["briefing_time"]=="06:30" and len(d)==7, d' "$FILE" \
  || fail "saved content"
echo "PASS valid answers (page encoder, UTF-8 name): saved 0600, workflows briefing,remarkable"

# merge: a later command with fewer answers keeps the earlier ones
out="$(run "$(enc '{"tablet":"none","briefing":"no"}')")"
case "$out" in *"IMPORTED=1 WF="*) ;; *) fail "merge import: $out" ;; esac
python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1],encoding="utf-8")); assert d["daemon_name"]=="Élodie" and d["tablet"]=="none" and d["briefing"]=="no", d' "$FILE" \
  || fail "merge"
echo "PASS merge keeps earlier answers, newer ones win"

before="$(shasum "$FILE")"
for bad in '{"token":"secret"}' '{"daemon_name":"Nova","password":"x"}' '{"tablet":"shell"}' \
           '{"daemon_name":""}' '{"briefing_time":"99:99"}' '{"briefing":true}' '[1,2]' '{}' \
           "{\"first_priority\":\"$(printf 'x%.0s' $(seq 141))\"}" '{"daemon_name":"a\u0007b"}'; do
  out="$(run "$(enc "$bad")")"
  case "$out" in *"IMPORTED=2"*WARN*|*WARN*"IMPORTED=2"*) ;; *) fail "accepted bad answers $bad: $out" ;; esac
done
for raw in 'not base64!' '$(touch /tmp/pwn)' "$(printf 'eyJh' )"; do
  out="$(run "$raw")"
  case "$out" in *"IMPORTED=2"*) ;; *) fail "accepted raw $raw: $out" ;; esac
done
[ "$(shasum "$FILE")" = "$before" ] || fail "a rejected command changed the saved answers"
[ ! -e /tmp/pwn ] || fail "shell text executed"
echo "PASS rejects unknown keys, credentials, bad values, long text, control chars, non-base64, non-object; file untouched"

# exactly 140 characters is allowed (the page's maxlength)
out="$(run "$(enc "{\"first_priority\":\"$(printf 'y%.0s' $(seq 140))\"}")")"
case "$out" in *"IMPORTED=1"*) ;; *) fail "140 chars rejected: $out" ;; esac
echo "PASS 140-character priority accepted"

# 3. Consumers: Telegram lookup and workflow selection without the app
{
  printf '%s\n' 'set -u' 'ok() { :; }' 'warn() { echo "WARN $*"; }'
  awk '/^# ---------- Onboarding answers \(--answers/{p=1} /^# ---------- 0. Preflight/{p=0} p' "$ROOT/install.sh"
  awk '/^welcome_selection\(\) \{/{p=1} p{print} p&&/^\}/{exit}' "$ROOT/install.sh"
  printf '%s\n' '[ "$(answers_get telegram)" = later ] || { echo "telegram lookup"; exit 1; }'
  printf '%s\n' '[ -z "$(answers_get nothing)" ] || exit 1'
  printf '%s\n' 'WELCOME_STARTED=0; WORKFLOW_SELECTION=sunrise; PILOT_ARGS=(); ANSWERS_IMPORTED=1; ANSWERS_WORKFLOWS=briefing,ipad'
  printf '%s\n' 'welcome_selection; [ "$WORKFLOW_SELECTION" = sunrise,briefing,ipad ] && [ "${PILOT_ARGS[1]}" = sunrise,briefing,ipad ] || exit 1'
  printf '%s\n' 'WORKFLOW_SELECTION=""; PILOT_ARGS=(); ANSWERS_IMPORTED=0; welcome_selection; [ -z "$WORKFLOW_SELECTION" ] || exit 1'
} > "$T/consumers.sh"
bash "$T/consumers.sh" || fail "consumers"
grep -q 'answers_get telegram)" = later' install.sh || fail "Telegram step must read the journey answer"
echo "PASS Telegram 'later' read back; website answers select workflows without the app; nothing selected otherwise"

# 4. The mind the owner picked drives the Claude Code sign-in and the OpenClaw provider
{
  printf '%s\n' 'set -u' 'ok() { echo "OK $*"; }' 'warn() { :; }' 'TTY_OK=0; WELCOME_TMP=""'
  awk '/^# ---------- Onboarding answers \(--answers/{p=1} /^# ---------- 0. Preflight/{p=0} p' "$ROOT/install.sh"
  printf '%s\n' 'model_choice >/dev/null; echo "$MODEL_CHOICE"'
} > "$T/model.sh"
mkdir -p "$HOME/.config/alta"
printf '{"model":"local"}\n' > "$FILE"; [ "$(bash "$T/model.sh")" = local ] || fail "model from the app answers"
printf '{"model":"codex"}\n' > "$FILE"; [ "$(ALTA_MODEL=claude bash "$T/model.sh")" = claude ] || fail "ALTA_MODEL wins"
printf '{"model":"tee"}\n' > "$FILE"; [ "$(bash "$T/model.sh")" = claude ] || fail "unknown model falls back to claude"
printf '{}\n' > "$FILE"; [ "$(bash "$T/model.sh")" = claude ] || fail "no answer, no app: claude, as before"
grep -qF 'if [ "$MODEL_CHOICE" != claude ]; then' install.sh || fail "Claude Code sign-in must follow the choice"
for f in oc_local_onboard oc_codex_onboard; do grep -q "MODEL_CHOICE\" = ${f#oc_}" install.sh 2>/dev/null || grep -q "&& $f; then" install.sh || fail "$f not wired"; done
echo "PASS model: the app's answer picks local/codex/claude, ALTA_MODEL overrides, claude when unanswered; provider steps wired"
