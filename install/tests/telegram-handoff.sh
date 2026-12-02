#!/bin/bash
# install.sh step 12 with a Telegram setup done in the Alta window: the handoff file (token, group, owner id) is read
# once, deleted, the bot checked again with getMe, then the token goes to OpenClaw on stdin only. A token Telegram
# refuses is dropped (Telegram later). Runs the real step 12 block with stand-ins for curl and openclaw.
set -eu
cd "$(dirname "$0")/../.." || exit 1
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
case "$T" in /*) ;; *) exit 1 ;; esac
fail() { printf 'Test failed: %s\n' "$*" >&2; exit 1; }
GOOD="123456:$(printf 'A%.0s' $(seq 35))"

awk '/^# ---------- 12. Telegram/{p=1} /^# ---------- 13\./{p=0} p' install.sh > "$T/step12.sh"
grep -q 'tg_into_openclaw()' "$T/step12.sh" || fail "step 12 slice"
# the re-check after the window's setup questions (step 13), up to the export alta-bootstrap reads
awk '/# The bot and group finished in the Alta window after the Telegram step/{p=1} p{print} p&&/export ALTA_TELEGRAM=skip/{exit}' install.sh | sed 's/^  //' > "$T/pending.sh"
grep -q 'ALTA_TELEGRAM_GROUP' "$T/pending.sh" || fail "pending slice"

run() {   # run HANDOFF_JSON -> output in $T/out, openclaw calls in $T/oc.log
  mkdir -p "$T/w"; rm -f "$T/oc.log" "$T/w/telegram.json"
  [ -z "$1" ] || { printf '%s' "$1" > "$T/w/telegram.json"; chmod 600 "$T/w/telegram.json"; }
  cat > "$T/run.sh" <<EOF
set -u
step() { echo "STEP \$*"; }; ok() { echo "OK \$*"; }; warn() { echo "WARN \$*"; }; die() { echo "DIE \$*"; exit 1; }
cfg_get() { :; }; answers_get() { [ "\$1" = telegram ] && printf '%s' "\${ANS_TG:-}"; return 0; }
curl() { local c; c="\$(cat)"; case "\$c" in *"bot$GOOD/getMe"*) echo '{"ok":true,"result":{"id":42,"username":"nova_home_bot"}}' ;; *) echo '{"ok":false}' ;; esac; }
openclaw() { local in=""; [ "\$1 \$2" = "secrets store" ] && in="\$(cat)"; echo "argv=\$* stdin=\${in:+got:\$in} env=\${TELEGRAM_BOT_TOKEN:+set}" >> "$T/oc.log"
  case "\$1 \$2" in "config get") return 1 ;; esac; return 0; }
sleep() { :; }
SKIP_OPENCLAW_SETUP=0; WELCOME_STARTED=\${WS:-0}; WELCOME_TMP="$T/w"; TTY_OK=0
$(cat "$T/step12.sh")
[ -z "\${LATE:-}" ] || { printf '%s' "\$LATE" > "$T/w/telegram.json"; chmod 600 "$T/w/telegram.json"; }
$(cat "$T/pending.sh")
echo "TG_SKIP=\$TG_SKIP TG_GROUP=\$TG_GROUP EXPORT=\${ALTA_TELEGRAM:-}\${ALTA_TELEGRAM_GROUP:-}"
EOF
  bash "$T/run.sh" > "$T/out" 2>&1 || { cat "$T/out"; fail "step 12 exited"; }
}

# 1. good handoff
run "{\"token\":\"$GOOD\",\"group\":\"-1001234\",\"owner_id\":\"777\"}"
[ ! -e "$T/w/telegram.json" ] || fail "handoff file not deleted"
grep -q 'OK bot @nova_home_bot and group -1001234, set up in the Alta window' "$T/out" || { cat "$T/out"; fail "handoff not used"; }
grep -q "argv=secrets store set TELEGRAM_BOT_TOKEN --kind secret --value-file - stdin=got:$GOOD" "$T/oc.log" || fail "token not stored through stdin"
grep -q 'argv=channels add --channel telegram --use-env stdin= env=set' "$T/oc.log" || fail "channel not enabled"
grep -q 'argv=config set channels.telegram.groups.-1001234' "$T/oc.log" || fail "group not allowed"
grep -q 'argv=config set channels.telegram.groupAllowFrom \["777"\]' "$T/oc.log" || fail "owner not allowed"
grep 'argv=' "$T/oc.log" | sed 's/ stdin=.*//' | grep -q "$GOOD" && fail "token in an openclaw argv"
grep -q "$GOOD" "$T/out" && fail "token printed"
grep -q 'TG_SKIP=0 TG_GROUP=-1001234' "$T/out" || fail "state after handoff"
echo "PASS handoff: read once and deleted, bot checked, token to OpenClaw on stdin only, group and owner allowed"

# 2. a token Telegram refuses now: dropped, Telegram later
run "{\"token\":\"999:$(printf 'B%.0s' $(seq 35))\",\"group\":\"-1001234\",\"owner_id\":\"777\"}"
[ ! -e "$T/w/telegram.json" ] || fail "refused handoff not deleted"
grep -q 'WARN the Telegram setup from the Alta window did not check out' "$T/out" || fail "refused token not reported"
[ ! -e "$T/oc.log" ] || fail "openclaw called with a refused token"
grep -q 'TG_SKIP=1 TG_GROUP= EXPORT=skip' "$T/out" || fail "state after refusal"
echo "PASS refused: dropped, nothing stored, Telegram later"

# 3. a group id that is not a supergroup: not even checked
run "{\"token\":\"$GOOD\",\"group\":\"12345\",\"owner_id\":\"777\"}"
grep -q 'WARN the Telegram setup from the Alta window did not check out' "$T/out" || fail "bad group accepted"
[ ! -e "$T/oc.log" ] || fail "openclaw called with a bad group"
echo "PASS bad group: dropped"

# 4. no handoff: the default (later)
run ""
grep -q 'OK later: your agent sets Telegram up with you after the install' "$T/out" || { cat "$T/out"; fail "default without handoff"; }
echo "PASS no handoff: later, as before"

# 5. said yes in the Alta window, the handoff written a few seconds after step 12 (clean run on a Mac mini, 2026-12-02):
#    step 12 waits, the re-check after the setup questions reads it, before alta-bootstrap gets the group
WS=1 ANS_TG=yes LATE="{\"token\":\"$GOOD\",\"group\":\"-1009876\",\"owner_id\":\"777\"}" run ""
grep -q "OK you're setting Telegram up in the Alta window: picked up after your setup answers" "$T/out" || { cat "$T/out"; fail "pending not noted"; }
grep -q 'OK bot @nova_home_bot and group -1009876, set up in the Alta window' "$T/out" || { cat "$T/out"; fail "late handoff not read"; }
[ ! -e "$T/w/telegram.json" ] || fail "late handoff not deleted"
grep -q 'argv=channels add --channel telegram --use-env stdin= env=set' "$T/oc.log" || fail "late channel not enabled"
grep -q "$GOOD" "$T/out" && fail "token printed"
grep -q 'TG_SKIP=0 TG_GROUP=-1009876 EXPORT=-1009876' "$T/out" || { cat "$T/out"; fail "state after late handoff"; }
echo "PASS late handoff: picked up after the setup questions, group exported for the topics"

# 6. said yes, never finished in the window: later, Telegram skipped for alta-bootstrap
WS=1 ANS_TG=yes run ""
grep -q 'OK Telegram not finished in the Alta window' "$T/out" || { cat "$T/out"; fail "unfinished not noted"; }
[ ! -e "$T/oc.log" ] || fail "openclaw called without a handoff"
grep -q 'TG_SKIP=1 TG_GROUP= EXPORT=skip' "$T/out" || { cat "$T/out"; fail "state when unfinished"; }
echo "PASS yes but unfinished: later"
