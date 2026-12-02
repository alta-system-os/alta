#!/bin/zsh
# scripts/check.sh [--link-dir DIR]   (package google). Read-only, offline. OK / WARN / FAIL lines, then END.
# Exit 0 = no FAIL. Not being connected to Google is a WARN: the owner connects from the onboarding or the Daemon.
set -uo pipefail
ROOT=${0:A:h:h}
LINKDIR=${ALTA_GOOGLE_LINK_DIR:-$HOME/.local/bin}
[[ ${1:-} == --link-dir ]] && LINKDIR=${2:?--link-dir needs a path}
fails=0
ok() { print "OK $*"; }; warn() { print "WARN $*"; }; fail() { print "FAIL $*"; fails=$((fails+1)); }
src=$ROOT/alta-google; link=$LINKDIR/alta-google
[[ -f $ROOT/module.toml ]] && ok "module.toml" || fail "module.toml missing"
if [[ -x $src ]] && /usr/bin/python3 -I -c 'import sys; compile(open(sys.argv[1]).read(), sys.argv[1], "exec")' $src 2>/dev/null
then ok "alta-google executable, syntax clean"; else fail "alta-google missing or does not compile"; fi
if [[ -L $link && ${link:A} == ${src:A} ]]; then ok "$link -> $src"
elif [[ -e $link ]]; then warn "$link points elsewhere (run scripts/install.sh)"
else fail "$link missing (run scripts/install.sh)"; fi
gog=$(command -v gog || true); for g in /opt/homebrew/bin/gog /usr/local/bin/gog; do [[ -z $gog && -x $g ]] && gog=$g; done
[[ -n $gog ]] && ok "gog at $gog" || fail "gog missing (brew install openclaw/tap/gogcli)"
oc=$(command -v openclaw || true); [[ -z $oc && -x $HOME/.openclaw/bin/openclaw ]] && oc=$HOME/.openclaw/bin/openclaw
if [[ -n $oc ]]; then
  [[ $($oc config get mcp.servers.alta-google 2>/dev/null) == *alta-google* ]] && ok "OpenClaw mcp.servers.alta-google" \
    || warn "OpenClaw has no alta-google MCP entry (run scripts/install.sh)"
fi
st=$($src status --json 2>/dev/null); s=$(print -r -- $st | /usr/bin/python3 -I -c 'import json,sys; d=json.load(sys.stdin); print(d["state"], d.get("email") or "")' 2>/dev/null)
case ${s%% *} in
  ok) ok "Google connected: ${s#* }" ;;
  revoked) warn "Google access revoked for ${s#* }: reconnect with alta-google connect --email <address>" ;;
  no_gog) warn "gog missing: Google cannot connect" ;;
  *) warn "Google not connected (${s:-unknown}): alta-google connect --email <address>" ;;
esac
print END
(( fails == 0 ))
