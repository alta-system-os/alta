#!/bin/zsh
# scripts/deploy-mini.sh [--host H] [--apply] [--keystore keychain|file] [--uninstall [--purge]]      (tool inngest-spike; run from the main Mac)
#
# Deploys the spike to the test Mac (default host: cedric-mac-mini, an ~/.ssh/config alias) and installs it THERE.
# Never installs anything on the machine it runs from; never touches Tailscale or SSH settings.
# Without --apply: checks SSH (BatchMode, no prompt) and prints the plan, nothing copied or run remotely beyond `true`.
# --apply:
#   1. rsync tools/inngest-spike/ (no node_modules) to <host>:~/alta_system/inngest-spike/, plus REVISION (commit)
#   2. remote prerequisites: /opt/homebrew/bin/python3, node, npm, clang, trash, curl, openssl (reported; stop if one is missing)
#   3. remote tests/selftest.sh (temp HOME there)
#   4. remote login Keychain must be unlocked (an SSH session cannot unlock it; if locked: stop and say so)
#   5. remote scripts/install.sh --apply (CLI, keys generated there into its own Keychain, worker, LaunchAgents),
#      then scripts/check.sh --live
# --uninstall [--purge] --apply: remote scripts/install.sh --uninstall [--purge] --apply.
# Then, on the host: ~/alta_system/inngest-spike/scripts/spike-demo.sh start|answer|ping|runs, inngest-ram.sh summary.
set -euo pipefail
ROOT=${0:A:h:h}
HOST=cedric-mac-mini APPLY=0 UNINSTALL=0 PURGE=0 KEYSTORE=keychain
while (( $# )); do
  case $1 in
    --host) shift; HOST=${1:?--host needs a name} ;;
    --apply) APPLY=1 ;;
    --keystore) shift; KEYSTORE=${1:?--keystore keychain|file} ;;
    --uninstall) UNINSTALL=1 ;;
    --purge) PURGE=1 ;;
    -h|--help) sed -n '2,16p' $0; exit 0 ;;
    *) print -u2 "deploy-mini.sh: unknown argument $1"; exit 2 ;;
  esac
  shift
done
REMOTE='~/alta_system/inngest-spike'
SSH=(ssh -o BatchMode=yes -o ConnectTimeout=10 $HOST)
rz() { $SSH "zsh -lc ${(q)1}"; }

$SSH true 2>/dev/null || { print "FAIL ssh $HOST (BatchMode): unreachable or needs a password/key; nothing done"; exit 1; }
print "OK ssh $HOST"
if (( ! APPLY )); then
  p=""; (( PURGE )) && p=" --purge"
  (( UNINSTALL )) && print "would run on $HOST: $REMOTE/scripts/install.sh --uninstall$p --apply" \
                  || print "would rsync $ROOT/ -> $HOST:$REMOTE/, run selftest, check the Keychain, install.sh --apply, check.sh --live"
  print "OK plan (add --apply)"; exit 0
fi

if (( UNINSTALL )); then
  args=(--uninstall --apply); (( PURGE )) && args+=(--purge)
  rz "cd $REMOTE && zsh scripts/install.sh ${args[*]}"
  exit
fi

rev=$(git -C $ROOT rev-parse --short HEAD 2>/dev/null || print unknown)
$SSH "mkdir -p $REMOTE"
rsync -a --delete --exclude worker/node_modules --exclude .DS_Store $ROOT/ $HOST:${REMOTE#\~/}/
print -r -- "$rev $(git -C $ROOT rev-parse --abbrev-ref HEAD 2>/dev/null)" | $SSH "cat > $REMOTE/REVISION"
print "OK synced $rev to $HOST:$REMOTE"

missing=$(rz 'for b in /opt/homebrew/bin/python3 node npm clang trash curl openssl; do command -v $b >/dev/null 2>&1 || print -n "$b "; done')
[[ -z $missing ]] || { print "FAIL missing on $HOST: $missing(install them there, then rerun)"; exit 1; }
print "OK prerequisites on $HOST"

rz "cd $REMOTE && zsh tests/selftest.sh" | tail -3

if [[ $KEYSTORE == file ]]; then
  print "OK file key store on $HOST (~/.config/alta/inngest-spike/keys.env, 700/600)"
elif ! rz 'security show-keychain-info ~/Library/Keychains/login.keychain-db' >/dev/null 2>&1; then
  print "FAIL the login Keychain on $HOST is locked for this SSH session: unlock it there (log in, or security unlock-keychain), then rerun"
  exit 1
else
  print "OK Keychain unlocked on $HOST"
fi

rz "cd $REMOTE && zsh scripts/install.sh --keystore $KEYSTORE --apply"
sleep 15
rz "cd $REMOTE && zsh scripts/check.sh --live"
print "OK deployed on $HOST (dashboard on the host: http://127.0.0.1:8288; from here: ssh -L 8288:127.0.0.1:8288 $HOST)"
