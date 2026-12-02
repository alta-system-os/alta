#!/bin/zsh
# tests/selftest.sh: alta-google end to end against a stub of Google (tests/stub.py) on 127.0.0.1, in a temp HOME with a
# file token store (ALTA_GOOGLE_STORE): never touches the real Keychain, config or network. Needs curl.
set -uo pipefail
ROOT=${0:A:h:h}
T=$(mktemp -d "${TMPDIR:-/tmp}/alta-google-selftest.XXXXXX"); T=${T:A}
SRV=""
trap '[[ -n $SRV ]] && kill $SRV 2>/dev/null; rm -rf $T' EXIT
pass=0; failn=0
t() { local name=$1; shift; if "$@" >$T/out 2>&1; then pass=$((pass+1)); print "ok   $name"; else failn=$((failn+1)); print "FAIL $name"; sed 's/^/     /' $T/out; fi }
not() { ! "$@"; }
/usr/bin/python3 -I $ROOT/tests/stub.py $T & SRV=$!
for i in {1..50}; do [[ -s $T/port ]] && break; sleep 0.1; done
P=$(<$T/port); U=http://127.0.0.1:$P
export HOME=$T/home XDG_CONFIG_HOME=$T/home/.config ALTA_GOOGLE_STORE=$T/store ALTA_GOOGLE_AUTH_URL=$U/auth \
  ALTA_GOOGLE_TOKEN_URL=$U/token ALTA_GOOGLE_REVOKE_URL=$U/revoke ALTA_GOOGLE_API=$U
unset ALTA_GOOGLE_CLIENT
mkdir -p $HOME
AG=$ROOT/alta-google
print '{"installed":{"client_id":"123-abc.apps.googleusercontent.com","client_secret":"GOCSPX-test"}}' > $T/client.json

t "status before connect: no client, exit 3" zsh -c "$AG status --json | grep -q '\"state\": \"no_client\"'; [[ \${pipestatus[1]} == 3 ]]"
t "connect refuses a non-Google client file" not $AG connect --client /etc/hosts --no-browser
connect() {
  $AG connect --client $T/client.json --no-browser --json --timeout 20 > $T/connect.out 2>&1 &
  local pid=$!
  for i in {1..50}; do grep -q '"open"' $T/connect.out 2>/dev/null && break; sleep 0.1; done
  local url=$(/usr/bin/python3 -I -c 'import json,sys; print(json.loads(open(sys.argv[1]).readline())["url"])' $T/connect.out)
  curl -fsSL "$url" >/dev/null
  wait $pid
}
t "connect: PKCE loopback flow, code exchanged" connect
t "connect: reports the address" grep -q '"email": "owner@example.com"' $T/connect.out
t "client copied with mode 600" zsh -c "[[ \$(stat -f %Lp $HOME/.config/alta/google/client.json) == 600 ]]"
t "account.json mode 600, no token in it" zsh -c "[[ \$(stat -f %Lp $HOME/.config/alta/google/account.json) == 600 ]] && ! grep -q RT-stub $HOME/.config/alta/google/account.json"
t "refresh token in the store" grep -q RT-stub $T/store/owner@example.com.json
t "status --live: ok" zsh -c "$AG status --live --json | grep -q '\"state\": \"ok\"'"
t "status --live: Gmail API disabled shows gmail false with a hint" zsh -c "touch $T/gmail_off; $AG status --live --json > $T/st.json; rm -f $T/gmail_off; grep -q '\"gmail\": false' $T/st.json && grep -q 'enable this API' $T/st.json && grep -q '\"calendar\": true' $T/st.json"
t "mail: lists unread" zsh -c "$AG mail | grep -q 'Alice.*Lunch.*Lunch & plans'"
t "events: every shown calendar, sorted, hidden ones skipped" zsh -c "$AG events > $T/ev && head -1 $T/ev | grep -q 'School run.*Family' && grep -q Standup $T/ev"
mcp_in() {
  print '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18"}}'
  print '{"jsonrpc":"2.0","method":"notifications/initialized"}'
  print '{"jsonrpc":"2.0","id":2,"method":"tools/list"}'
  print '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"gmail_read","arguments":{"id":"m1abcdef"}}}'
  print '{"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"gmail_draft","arguments":{"to":"alice@example.com","subject":"Re: Lunch","body":"Yes","reply_to_id":"m1abcdef"}}}'
  print '{"jsonrpc":"2.0","id":5,"method":"tools/call","params":{"name":"calendar_create","arguments":{"title":"Focus","start":"2026-12-03T10:00","end":"2026-12-03T11:00"}}}'
  print '{"jsonrpc":"2.0","id":6,"method":"tools/call","params":{"name":"gmail_read","arguments":{"id":"../x"}}}'
  print '{"jsonrpc":"2.0","id":7,"method":"nope"}'
}
mcp_in | $AG mcp > $T/mcp.out
mcpq() { /usr/bin/python3 -I -c "import json,sys; r={m['id']:m for m in map(json.loads, open(sys.argv[1]))}; sys.exit(0 if ($1) else 1)" $T/mcp.out; }
t "mcp: initialize names the server" mcpq 'r[1]["result"]["serverInfo"]["name"]=="alta-google"'
t "mcp: six tools, no send tool" mcpq 'len(r[2]["result"]["tools"])==6 and not any("send" in x["name"] for x in r[2]["result"]["tools"])'
t "mcp: gmail_read returns the body" mcpq '"Hello owner" in r[3]["result"]["content"][0]["text"]'
t "mcp: draft is not sent, threaded" mcpq '"\"sent\": false" in r[4]["result"]["content"][0]["text"]'
t "draft carries In-Reply-To" zsh -c "grep '/drafts' $T/log.jsonl | grep -q threadId"
t "calendar_create invites nobody" grep -q 'sendUpdates=none' $T/log.jsonl
t "mcp: bad id is an error result" mcpq 'r[6]["result"]["isError"] is True'
t "mcp: unknown method" mcpq 'r[7]["error"]["code"]==-32601'
t "no access token logged in account files" not grep -rq AT1 $HOME/.config/alta/google
touch $T/revoked
t "revoked token: status --live says revoked, exit 3" zsh -c "$AG status --live --json | grep -q '\"state\": \"revoked\"'; [[ \${pipestatus[1]} == 3 ]]"
t "revoked state persists offline" zsh -c "$AG status --json | grep -q '\"state\": \"revoked\"'"
t "mcp tool call when revoked: isError, says reconnect" zsh -c "print '{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"tools/call\",\"params\":{\"name\":\"gmail_search\",\"arguments\":{}}}' | $AG mcp | grep -q 'alta-google connect'"
rm $T/revoked
t "disconnect: revokes and forgets" zsh -c "$AG disconnect --json | grep -q '\"revoked\": true' && [[ ! -e $T/store/owner@example.com.json && ! -e $HOME/.config/alta/google/account.json ]]"
t "status after disconnect: missing" zsh -c "$AG status --json | grep -q '\"state\": \"missing\"'"
print "selftest: $pass passed, $failn failed"
(( failn == 0 ))
