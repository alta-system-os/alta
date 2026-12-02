#!/bin/zsh
# scripts/check.sh [--install-only] [--live]      (tool inngest-spike)
# Read-only, offline. OK / WARN / FAIL lines, then END. Exit 0 = no FAIL.
#   always:         module.toml, scripts executable and syntax clean, worker lock file present
#   unless --install-only: CLI binary at the pinned version, Keychain items present (values never read),
#                   links in ~/.local/bin, LaunchAgents loaded, listening sockets on 127.0.0.1 only,
#                   no socket of the server or worker to a non-loopback peer (no telemetry, no update check)
#   --live:         also GET http://127.0.0.1:8288/health (loopback only)
set -uo pipefail
ROOT=${0:A:h:h}
STATE=${INNGEST_SPIKE_STATE:-$HOME/.local/share/inngest-spike}
VERSION=$(sed -nE 's/^VERSION=([0-9.]+)$/\1/p' $ROOT/scripts/install.sh)
INSTALL_ONLY=0 LIVE=0
for a in "$@"; do
  case $a in --install-only) INSTALL_ONLY=1 ;; --live) LIVE=1 ;; *) print -u2 "usage: check.sh [--install-only] [--live]"; exit 2 ;; esac
done
fails=0
ok() { print "OK $*"; }
warn() { print "WARN $*"; }
fail() { print "FAIL $*"; fails=$((fails+1)); }

[[ -f $ROOT/module.toml ]] && ok "module.toml" || fail "module.toml missing"
for f in scripts/install.sh scripts/check.sh scripts/spike-demo.sh scripts/deploy-mini.sh tests/selftest.sh bin/inngest-spike-server bin/inngest-spike-worker inngest-ram.sh; do
  [[ -x $ROOT/$f ]] && zsh -n $ROOT/$f && ok "$f" || fail "$f not executable or syntax error"
done
[[ -x $ROOT/inngest-bridge.py ]] && /opt/homebrew/bin/python3 -I -c "import sys; compile(open(sys.argv[1]).read(), sys.argv[1], 'exec')" $ROOT/inngest-bridge.py \
  && ok "inngest-bridge.py" || fail "inngest-bridge.py not executable or syntax error"
[[ -f $ROOT/worker/package-lock.json ]] && ok "worker lock file" || fail "worker/package-lock.json missing"
for l in $ROOT/launchagents/*.plist.example; do plutil -lint -s $l && ok "${l:t}" || fail "${l:t} invalid"; done

if (( ! INSTALL_ONLY )); then
  v=$($STATE/bin/inngest version 2>/dev/null)
  [[ $v == $VERSION* ]] && ok "inngest $v" || fail "inngest $VERSION not installed at $STATE/bin/inngest (got: ${v:-none})"
  source $ROOT/bin/inngest-spike-keys.zsh
  if [[ $(spike_keystore) == file ]]; then
    m=$(stat -f %Lp $SPIKE_KEYS_ENV 2>/dev/null); dm=$(stat -f %Lp ${SPIKE_KEYS_ENV:h} 2>/dev/null)
    [[ $m == 600 && $dm == 700 ]] && ok "file key store modes 600/700" || fail "file key store modes $m/$dm (want 600/700)"
  fi
  for acct in event-key signing-key; do
    spike_has_key $acct && ok "key $acct ($(spike_keystore) store)" || fail "key $acct missing ($(spike_keystore) store)"
  done
  for c in inngest-spike-server inngest-spike-worker inngest-bridge.py inngest-ram.sh; do
    [[ -L $HOME/.local/bin/$c && -e $HOME/.local/bin/$c ]] && ok "link $c" || fail "link ~/.local/bin/$c missing"
  done
  [[ -f $STATE/worker/node_modules/inngest/package.json ]] && ok "worker installed" || fail "worker not installed in $STATE/worker"
  for l in ai.altasystem.inngest ai.altasystem.inngest-worker ai.altasystem.inngest-bridge ai.altasystem.inngest-ram; do
    launchctl print gui/$(id -u)/$l >/dev/null 2>&1 && ok "LaunchAgent $l loaded" || warn "LaunchAgent $l not loaded"
  done
  pids=($(pgrep -f 'inngest-spike/bin/inngest start') $(pgrep -f 'node .*src/main\.ts'))
  if (( ${#pids} )); then
    open=$(lsof -nP -a -iTCP -sTCP:LISTEN -p ${(j:,:)pids} 2>/dev/null | awk 'NR>1 {print $9}' | sort -u)
    bad=$(print -r -- $open | grep -vE '^(127\.0\.0\.1|\[::1\]|localhost):' || true)
    [[ -z $bad ]] && ok "listening on loopback only: ${(f)open//$'\n'/ }" || fail "listening beyond loopback: ${bad//$'\n'/ }"
    # Every socket, not only listeners: an outbound connection (telemetry, update check) is a FAIL too.
    peers=$(lsof -nP -a -i -p ${(j:,:)pids} 2>/dev/null | awk 'NR>1 {print $9}' | sort -u)
    out=$(print -r -- $peers | grep -vE '^(127\.0\.0\.1|\[::1\]|localhost):[0-9]+(->(127\.0\.0\.1|\[::1\]|localhost):[0-9]+)?$' || true)
    [[ -z $out ]] && ok "no non-loopback socket (server, worker)" || fail "non-loopback socket: ${out//$'\n'/ }"
  else
    warn "inngest server / worker not running"
  fi
  if (( LIVE )); then
    curl -fsS -m 5 http://127.0.0.1:8288/health >/dev/null 2>&1 && ok "health 127.0.0.1:8288" || fail "no answer on 127.0.0.1:8288/health"
  fi
fi
print END
(( fails == 0 ))
