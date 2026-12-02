#!/bin/bash
# install.sh gbrain_into_gateway: a fresh install connects the Gateway to the shared gbrain serve. The token is minted
# once, written only to ~/.openclaw/.env (0600), never in an argv or the output; openclaw.json gets the ${} reference.
# Runs the real function with stand-ins for gbrain, openclaw and launchctl.
set -eu
cd "$(dirname "$0")/../.." || exit 1
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
case "$T" in /*) ;; *) exit 1 ;; esac
fail() { printf 'Test failed: %s\n' "$*" >&2; exit 1; }
TOK="gbrain_$(printf 'k%.0s' $(seq 40))"
{ sed -n '/^GBRAIN_ENV_PYCODE=/,/^}/p' install.sh; } > "$T/fn.sh"
grep -q '^gbrain_into_gateway()' "$T/fn.sh" || fail "function slice"
mkdir -p "$T/bin"
cat > "$T/bin/gbrain" <<G
#!/bin/bash
echo "gbrain \$*" >> "$T/calls"
[ "\$1 \$2" = "auth create" ] && printf 'Token created for "%s":\n\n  %s\n\nSave this token.\n' "\$3" "$TOK"
exit 0
G
cat > "$T/bin/openclaw" <<G
#!/bin/bash
echo "openclaw \$*" >> "$T/calls"
case "\$1 \$2" in "config get") [ -f "$T/entry" ] && exit 0; exit 1 ;; "config set") printf '%s' "\$4" > "$T/entry" ;; esac
exit 0
G
cat > "$T/bin/launchctl" <<G
#!/bin/bash
[ -f "$T/serve-up" ]
G
chmod +x "$T/bin/"*
run() {
  HOME="$T/home" PATH="$T/bin:$PATH" bash -c "set -u; ok() { echo \"OK \$*\"; }; warn() { echo \"WARN \$*\"; }
answers_python() { command -v python3; }
$(cat "$T/fn.sh")
gbrain_into_gateway" > "$T/out" 2>&1
}
mkdir -p "$T/home"
# 1. serve not loaded: nothing minted
run; grep -q 'WARN your memory.s server is not running yet' "$T/out" || { cat "$T/out"; fail "serve down"; }
grep -q 'auth create' "$T/calls" 2>/dev/null && fail "minted without a serve"
echo "PASS serve not running: nothing minted"
# 2. fresh: minted once, .env 0600, reference only, Gateway restarted
: > "$T/serve-up"; : > "$T/calls"
printf 'OTHER=1\n' > "$T/home/.openclaw.env.seed"; mkdir -p "$T/home/.openclaw"; cp "$T/home/.openclaw.env.seed" "$T/home/.openclaw/.env"
run; grep -q 'OK your agents reach your memory' "$T/out" || { cat "$T/out"; fail "not connected"; }
grep -qx "GBRAIN_MCP_BEARER=$TOK" "$T/home/.openclaw/.env" && grep -qx 'OTHER=1' "$T/home/.openclaw/.env" || fail ".env content"
[ "$(stat -f %Lp "$T/home/.openclaw/.env")" = 600 ] || fail ".env mode"
grep -q 'Bearer ${GBRAIN_MCP_BEARER}' "$T/entry" && ! grep -q "$TOK" "$T/entry" || fail "entry holds the token"
grep -q "$TOK" "$T/calls" "$T/out" && fail "token in an argv or the output"
grep -q '^openclaw gateway restart' "$T/calls" || fail "no restart"
[ "$(grep -c 'auth create openclaw-gateway --scopes read,write' "$T/calls")" = 1 ] || fail "mint count"
echo "PASS fresh: token minted once into .env (0600), reference in openclaw.json, Gateway restarted, token never shown"
# 3. re-run: entry present, nothing changes
: > "$T/calls"; run
grep -q 'auth create\|config set\|restart' "$T/calls" && fail "re-run changed something"
echo "PASS re-run: left as it is"
# 4. entry lost but .env has the token: reuse it, no second token
rm -f "$T/entry"; : > "$T/calls"; run
grep -q 'auth create' "$T/calls" && fail "second token minted"
grep -q '^openclaw config set mcp.servers.gbrain' "$T/calls" || fail "entry not set back"
echo "PASS entry lost: the saved token is reused"
