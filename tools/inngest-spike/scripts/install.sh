#!/bin/zsh
# scripts/install.sh [--apply] [--keystore keychain|file] [--uninstall [--purge]] [--link-dir DIR]     (tool inngest-spike, opt-in, removable)
#
# Without --apply: a plan (what would happen), nothing written.
# --apply, install (idempotent):
#   1. Inngest CLI v$VERSION (pinned, sha256 checked) -> ~/.local/share/inngest-spike/bin/inngest   (SOURCE.md),
#      re-signed ad hoc; shim/loopback-bind.c built to bin/loopback-bind.dylib (keeps every listener on 127.0.0.1)
#   2. Keychain service alta-inngest, accounts event-key / signing-key: created with `openssl rand -hex 32` when
#      missing (fed to `security -i` on stdin, so the value is never on a command line), never printed.
#   3. Worker: worker/ copied to ~/.local/share/inngest-spike/worker, `npm ci --omit=dev --ignore-scripts` there.
#   4. Links in ~/.local/bin: inngest-spike-server, inngest-spike-worker, inngest-bridge.py, inngest-ram.sh.
#   5. LaunchAgents ai.altasystem.inngest{,-worker,-bridge,-ram}: rendered from launchagents/*.plist.example into
#      ~/Library/LaunchAgents, then bootstrapped (booted out first when already loaded).
# --keystore file: keys in ~/.config/alta/inngest-spike/keys.env (dir 700, file 600) instead of the Keychain, for a Mac
#   whose login Keychain is locked to SSH sessions. The wrappers then find that file and use it (bin/inngest-spike-keys.zsh).
# --uninstall --apply: boot out and trash the four LaunchAgents, remove the four links. Data stays
#   (~/.local/share/inngest, ~/.local/share/inngest-spike, Keychain items) unless --purge: then both folders go to
#   the Trash and the two Keychain items are deleted.
# Never touches the Engine core, the OpenClaw automations, the pulse or other LaunchAgents.
# Exit 0 = done (or plan printed), 1 = a step failed, 2 = bad usage.
set -euo pipefail
ROOT=${0:A:h:h}
VERSION=1.53.0
typeset -A SHA=(
  arm64  41a8410a936680ebee520ec0a6cc4c98f8a8da9f2410feaba73d75c8b6c78871
  amd64  06cdb4e98fe0e419ea2a8f1aa76d93ebe6090a138f580a1ab142d45a77285224
)
STATE=${INNGEST_SPIKE_STATE:-$HOME/.local/share/inngest-spike}
DATA=$HOME/.local/share/inngest
LINKDIR=$HOME/.local/bin
LADIR=$HOME/Library/LaunchAgents
LABELS=(ai.altasystem.inngest ai.altasystem.inngest-worker ai.altasystem.inngest-bridge ai.altasystem.inngest-ram)
CMDS=(bin/inngest-spike-server bin/inngest-spike-worker inngest-bridge.py inngest-ram.sh)
APPLY=0 UNINSTALL=0 PURGE=0
while (( $# )); do
  case $1 in
    --apply) APPLY=1 ;;
    --uninstall) UNINSTALL=1 ;;
    --purge) PURGE=1 ;;
    --keystore) shift; case ${1:-} in keychain|file) export INNGEST_SPIKE_KEYSTORE=$1 ;; *) print -u2 "install.sh: --keystore keychain|file"; exit 2 ;; esac ;;
    --link-dir) shift; LINKDIR=${1:?--link-dir needs a path} ;;
    -h|--help) sed -n "2,21p" $0; exit 0 ;;
    *) print -u2 "install.sh: unknown argument $1"; exit 2 ;;
  esac
  shift
done
source $ROOT/bin/inngest-spike-keys.zsh
(( PURGE && ! UNINSTALL )) && { print -u2 "install.sh: --purge goes with --uninstall"; exit 2; }
run() { if (( APPLY )); then "$@"; else print "  would run: ${(q-)@}"; fi }
DOM=gui/$(id -u)
loaded() { launchctl print $DOM/$1 >/dev/null 2>&1; }

if (( UNINSTALL )); then
  for l in ${(Oa)LABELS}; do
    if loaded $l; then print "BOOTOUT $l"; run launchctl bootout $DOM/$l || true; fi
    [[ -f $LADIR/$l.plist ]] && { print "TRASH $LADIR/$l.plist"; run trash $LADIR/$l.plist; }
  done
  for c in $CMDS; do
    link=$LINKDIR/${c:t}
    [[ -L $link ]] && { print "UNLINK $link"; run /bin/unlink $link; }
  done
  if (( PURGE )); then
    for d in $STATE $DATA; do [[ -e $d ]] && { print "TRASH $d"; run trash $d; }; done
    [[ -f $SPIKE_KEYS_ENV ]] && { print "TRASH file key store ${SPIKE_KEYS_ENV:h}"; run trash ${SPIKE_KEYS_ENV:h}; }
    for acct in event-key signing-key; do
      if security find-generic-password -s alta-inngest -a $acct >/dev/null 2>&1; then
        print "DELETE Keychain alta-inngest/$acct"; run security delete-generic-password -s alta-inngest -a $acct >/dev/null
      fi
    done
  else
    print "KEEP data $DATA $STATE and Keychain alta-inngest (add --purge to remove)"
  fi
  (( APPLY )) && print "OK uninstalled" || print "OK plan (add --apply)"
  exit 0
fi

# 1. CLI
case $(uname -m) in arm64) ARCH=arm64 ;; x86_64) ARCH=amd64 ;; *) print "FAIL unsupported arch $(uname -m)"; exit 1 ;; esac
BIN=$STATE/bin/inngest
if [[ -x $BIN ]] && [[ $($BIN version 2>/dev/null) == $VERSION* ]]; then
  print "KEEP inngest $VERSION at $BIN"
else
  print "FETCH inngest $VERSION darwin_$ARCH (sha256 ${SHA[$ARCH]:0:12}...) -> $BIN"
  if (( APPLY )); then
    tmp=$(mktemp -d)
    tgz=$tmp/inngest.tar.gz
    curl -fsSL --proto '=https' -o $tgz https://github.com/inngest/inngest/releases/download/v$VERSION/inngest_${VERSION}_darwin_$ARCH.tar.gz
    got=$(shasum -a 256 $tgz | cut -d' ' -f1)
    [[ $got == ${SHA[$ARCH]} ]] || { print "FAIL sha256 mismatch for the inngest tarball ($got)"; trash $tmp; exit 1; }
    mkdir -p $tmp/x && tar -xzf $tgz -C $tmp/x inngest LICENSE.md
    mkdir -p -m 700 $STATE/bin
    install -m 755 $tmp/x/inngest $BIN
    codesign -s - -f $BIN 2>/dev/null   # ad hoc, drops the hardened runtime so the loopback shim can load (SOURCE.md)
    cp $tmp/x/LICENSE.md $STATE/bin/LICENSE-inngest.md
    trash $tmp
    print "OK inngest $($BIN version)"
  fi
fi

# 1b. Loopback shim (the connect gateway and gRPC servers ignore --host; see shim/loopback-bind.c)
SHIM=$STATE/bin/loopback-bind.dylib
if [[ -f $SHIM && $SHIM -nt $ROOT/shim/loopback-bind.c ]]; then print "KEEP $SHIM"
else
  print "BUILD $SHIM (clang)"
  if (( APPLY )); then mkdir -p -m 700 $STATE/bin && clang -dynamiclib -O2 -o $SHIM $ROOT/shim/loopback-bind.c; fi
fi
if [[ -x $BIN && $(codesign -dv $BIN 2>&1) == *"(runtime)"* ]]; then
  print "RESIGN $BIN ad hoc (drop hardened runtime for the shim)"; run codesign -s - -f $BIN
fi

# 2. Keys
if [[ $(spike_keystore) == file ]]; then
  for acct in event-key signing-key; do
    if spike_has_key $acct; then print "KEEP file key store $acct"; continue; fi
    print "CREATE file key store $acct in $SPIKE_KEYS_ENV (openssl rand -hex 32; dir 700, file 600)"
    if (( APPLY )); then
      mkdir -p ${SPIKE_KEYS_ENV:h} && chmod 700 ${SPIKE_KEYS_ENV:h}
      ( umask 077; print -r -- "$acct=$(openssl rand -hex 32)" >> $SPIKE_KEYS_ENV )
      chmod 600 $SPIKE_KEYS_ENV
      spike_has_key $acct || { print "FAIL file key store write $acct"; exit 1; }
    fi
  done
else
for acct in event-key signing-key; do
  if security find-generic-password -s alta-inngest -a $acct >/dev/null 2>&1; then
    print "KEEP Keychain alta-inngest/$acct"
  else
    print "CREATE Keychain alta-inngest/$acct (openssl rand -hex 32)"
    if (( APPLY )); then
      print -r -- "add-generic-password -s alta-inngest -a $acct -l alta-inngest-$acct -w $(openssl rand -hex 32)" | security -i >/dev/null
      security find-generic-password -s alta-inngest -a $acct >/dev/null 2>&1 || { print "FAIL Keychain write $acct"; exit 1; }
    fi
  fi
done
fi

# 3. Worker
print "SYNC worker -> $STATE/worker (npm ci --omit=dev --ignore-scripts)"
if (( APPLY )); then
  mkdir -p -m 700 $STATE/worker/src $STATE/logs $STATE/runs
  cp $ROOT/worker/package.json $ROOT/worker/package-lock.json $STATE/worker/
  cp $ROOT/worker/src/*.ts $STATE/worker/src/
  (cd $STATE/worker && npm ci --omit=dev --ignore-scripts --no-audit --no-fund --loglevel=error)
fi

# 4. Links
for c in $CMDS; do
  src=$ROOT/$c link=$LINKDIR/${c:t}
  if [[ -L $link && ${link:A} == ${src:A} ]]; then print "KEEP $link"
  elif [[ -e $link && ! -L $link ]]; then print "FAIL $link exists and is not a link (left alone)"; exit 1
  else print "LINK $link -> $src"; run mkdir -p $LINKDIR; run ln -sfn $src $link
  fi
done

# 5. LaunchAgents
for l in $LABELS; do
  dst=$LADIR/$l.plist
  rendered=$(sed "s#{{OWNER_HOME}}#$HOME#g" $ROOT/launchagents/$l.plist.example)
  if [[ -f $dst ]] && [[ $(<$dst) == $rendered ]] && loaded $l; then print "KEEP $l (loaded)"; continue; fi
  print "LOAD $l -> $dst"
  if (( APPLY )); then
    loaded $l && launchctl bootout $DOM/$l 2>/dev/null || true
    print -r -- $rendered > $dst
    plutil -lint -s $dst
    launchctl bootstrap $DOM $dst
  fi
done
(( APPLY )) && print "OK installed (dashboard http://127.0.0.1:8288)" || print "OK plan (add --apply)"
