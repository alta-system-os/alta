#!/bin/zsh
# tests/selftest.sh: alta-google (the Alta layer over gog) against a fake gog (tests/fake-gog), in a temp HOME:
# never touches the real gog config, Keychain or network.
set -uo pipefail
ROOT=${0:A:h:h}
T=$(mktemp -d "${TMPDIR:-/tmp}/alta-google-selftest.XXXXXX"); T=${T:A}
trap 'rm -rf $T' EXIT
pass=0; failn=0
t() { local name=$1; shift; if "$@" >$T/out 2>&1; then pass=$((pass+1)); print "ok   $name"; else failn=$((failn+1)); print "FAIL $name"; sed 's/^/     /' $T/out; fi }
not() { ! "$@"; }
export HOME=$T/home XDG_CONFIG_HOME=$T/home/.config FAKE_GOG=$T/gog ALTA_GOG=$ROOT/tests/fake-gog
unset ALTA_GOOGLE_CLIENT
export ALTA_GOOGLE_CLIENT_URL=file:$T/none.json   # no network: the fetch is tested from a local file
mkdir -p $HOME $FAKE_GOG
AG=$ROOT/alta-google
print '{"installed":{"client_id":"123-abc.apps.googleusercontent.com","client_secret":"GOCSPX-test","_source":"own"}}' > $T/client.json
log() { cat $FAKE_GOG/log.jsonl; }

t "status without gog: no_gog, exit 3" zsh -c "ALTA_GOG=/nonexistent PATH=/usr/bin:/bin $AG status --json | grep -q '\"state\": \"no_gog\"'; [[ \${pipestatus[1]} == 3 ]]"
t "status before connect: missing, exit 3" zsh -c "$AG status --json | grep -q '\"state\": \"missing\"'; [[ \${pipestatus[1]} == 3 ]]"
t "connect needs an address" zsh -c "$AG connect --client $T/client.json; [[ \$? == 2 ]]"
t "connect without any client: clear error" zsh -c "$AG connect --email owner@example.com 2>&1 | grep -q 'no Google OAuth client'"
t "client URL must be https" zsh -c "ALTA_GOOGLE_CLIENT_URL=http://example.com/c $AG connect --email x@example.com 2>&1 | grep -q 'no Google OAuth client'"
t "fresh Mac: client fetched once into config, mode 600, handed to gog" zsh -c "ALTA_GOOGLE_CLIENT_URL=file:$T/client.json $AG connect --email owner@example.com --json >/dev/null && [[ \$(stat -f %Lp $HOME/.config/alta/google/client.json) == 600 ]] && grep -q '\"credentials\", \"set\", \"-\"' $FAKE_GOG/log.jsonl"
t "connect: opens Google, reports the address" zsh -c "$AG connect --email owner@example.com --client $T/client.json --json > $T/c.out && head -1 $T/c.out | grep -q '\"open\".*accounts.google.com' && tail -1 $T/c.out | grep -q '\"email\": \"owner@example.com\"'"
t "client handed to gog through stdin, not argv" zsh -c "grep -q '\"credentials\", \"set\", \"-\"' $FAKE_GOG/log.jsonl && ! grep -q GOCSPX $FAKE_GOG/log.jsonl"
t "connect asks read-only scopes by default" zsh -c "grep '\"add\"' $FAKE_GOG/log.jsonl | grep -q '\"--readonly\"' && grep '\"add\"' $FAKE_GOG/log.jsonl | grep -q '\"gmail,calendar\"'"
t "account.json mode 600, no secret in it" zsh -c "[[ \$(stat -f %Lp $HOME/.config/alta/google/account.json) == 600 ]] && ! grep -q GOCSPX $HOME/.config/alta/google/account.json"
t "status: ok, read services only" zsh -c "$AG status --json > $T/st.json && grep -q '\"state\": \"ok\"' $T/st.json && grep -q '\"gmail\": true' $T/st.json && grep -q '\"gmail_drafts\": false' $T/st.json"
t "status --live: ok" zsh -c "$AG status --live --json | grep -q '\"state\": \"ok\"'"
t "status --live: Gmail API disabled shows gmail false with a hint" zsh -c "touch $FAKE_GOG/gmail_off; $AG status --live --json > $T/st.json; rm -f $FAKE_GOG/gmail_off; grep -q '\"gmail\": false' $T/st.json && grep -q 'enable this API' $T/st.json && grep -q '\"calendar\": true' $T/st.json"
t "mail: unread, snippet from the body" zsh -c "$AG mail | grep -q 'Alice.*Lunch.*Lunch & plans tomorrow'"
t "mail: read-only, on the connected account" zsh -c "grep '\"search\"' $FAKE_GOG/log.jsonl | grep -q '\"--readonly\".*\"owner@example.com\"\\|\"owner@example.com\".*\"--readonly\"'"
t "events: every calendar, cancelled skipped, calendar named" zsh -c "$AG events > $T/ev && head -1 $T/ev | grep -q 'School run.*family@' && grep -q Standup $T/ev && ! grep -q Gone $T/ev && grep '\"events\"' $FAKE_GOG/log.jsonl | grep -q '\"--all\"'"
t "events --days 3 asks a 3-day window" zsh -c "$AG events --days 3 >/dev/null && grep '\"events\"' $FAKE_GOG/log.jsonl | tail -1 | grep -q '\"--days\", \"3\"'"
t "mcp: gog read-only, no send, untrusted marked, Gmail and Calendar only" zsh -c "$AG mcp > $T/m && for f in --readonly --gmail-no-send --wrap-untrusted 'gmail.\\*,calendar.\\*'; do grep -q -- \"\$f\" $T/m || exit 1; done; ! grep -q allow-write $T/m"
t "gog-args: same command line as JSON" zsh -c "$AG gog-args | /usr/bin/python3 -I -c 'import json,sys; a=json.load(sys.stdin); assert a[0].endswith(\"fake-gog\") and \"mcp\" in a and \"--readonly\" in a'"
touch $FAKE_GOG/revoked
t "revoked token: status --live says revoked, exit 3" zsh -c "$AG status --live --json | grep -q '\"state\": \"revoked\"'; [[ \${pipestatus[1]} == 3 ]]"
t "revoked token: mail fails with exit 3" zsh -c "$AG mail >/dev/null 2>&1; [[ \$? == 3 ]]"
rm $FAKE_GOG/revoked
touch $FAKE_GOG/mismatch
t "another account allowed: says so" zsh -c "$AG connect --email owner@example.com 2>&1 | grep -q 'another Google account'"
rm $FAKE_GOG/mismatch
t "disconnect: gog forgets the account" zsh -c "$AG disconnect --json | grep -q '\"email\": \"owner@example.com\"' && [[ ! -e $FAKE_GOG/account.json && ! -e $HOME/.config/alta/google/account.json ]]"
t "status after disconnect: missing" zsh -c "$AG status --json | grep -q '\"state\": \"missing\"'"
# install.sh: Claude Code registration survives a ~/.claude.json written by another session at the same moment
mkdir -p $T/bin $T/reg
cat > $T/bin/claude <<'SH'
#!/bin/zsh
# fake claude: `mcp add` fails $FAIL_ADDS times (a concurrent config write), then records the entry
c=$FAKE_REG/count; n=$(cat $c 2>/dev/null || print 0)
case "$1 $2" in
  "mcp get") [[ -e $FAKE_REG/added ]] ;;
  "mcp add") if (( n < FAIL_ADDS )); then print $((n+1)) > $c; print -u2 "Error: config file changed while saving"; exit 1; fi
             touch $FAKE_REG/added ;;
  *) exit 0 ;;
esac
SH
chmod +x $T/bin/claude
print '#!/bin/sh\nexit 0' > $T/bin/openclaw; chmod +x $T/bin/openclaw   # never the real Gateway config
inst() { FAKE_REG=$T/reg CODEX_HOME=$T/codex PATH=$T/bin:$PATH zsh $ROOT/scripts/install.sh --link-dir $T/lnk; }
t "install: Claude Code add retried after a concurrent write" zsh -c "$(typeset -f inst); T=$T ROOT=$ROOT; rm -rf $T/reg; mkdir -p $T/reg; FAIL_ADDS=2 inst > $T/i && grep -q 'REGISTER Claude Code' $T/i && [[ -e $T/reg/added ]]"
t "install: claude keeps crashing (kqueue): entry merged into ~/.claude.json, other keys kept" zsh -c "$(typeset -f inst); T=$T ROOT=$ROOT; rm -rf $T/reg; mkdir -p $T/reg; print '{\"keep\":1,\"mcpServers\":{\"x\":{}}}' > $HOME/.claude.json; chmod 600 $HOME/.claude.json; FAIL_ADDS=99 inst > $T/i && grep -q 'written to' $T/i && /usr/bin/python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1])); s=d[\"mcpServers\"]; assert d[\"keep\"]==1 and \"x\" in s and s[\"alta-google\"][\"command\"].endswith(\"/alta-google\") and s[\"alta-google\"][\"args\"]==[\"mcp\"]' $HOME/.claude.json && [[ \$(stat -f %Lp $HOME/.claude.json) == 600 ]]"
t "install: entry in ~/.claude.json is kept on the next run" zsh -c "$(typeset -f inst); T=$T ROOT=$ROOT; rm -rf $T/reg; mkdir -p $T/reg; FAIL_ADDS=99 inst > $T/i && grep -q 'KEEP Claude Code mcp alta-google' $T/i"
t "install: claude and the file both fail: says what went wrong, exit 1" zsh -c "$(typeset -f inst); T=$T ROOT=$ROOT; rm -rf $T/reg; mkdir -p $T/reg; print '[]' > $HOME/.claude.json; FAIL_ADDS=99 inst > $T/i; [[ \$? == 1 ]] && grep -q 'FAIL Claude Code registration: Error: config file changed while saving.*not a JSON object' $T/i; rm -f $HOME/.claude.json"
t "install: claude gets stdin from /dev/null" zsh -c "grep -q 'mcp add -s user alta-google -- \$link mcp </dev/null' $ROOT/scripts/install.sh"
t "install: entry already there is kept" zsh -c "$(typeset -f inst); T=$T ROOT=$ROOT; touch $T/reg/added; FAIL_ADDS=0 inst > $T/i && grep -q 'KEEP Claude Code mcp alta-google' $T/i"
print "selftest: $pass passed, $failn failed"
(( failn == 0 ))
