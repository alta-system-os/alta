#!/bin/bash
# Selftest of the G1 tool-side engine guards (ruling 2026-11-26: gbrain on Postgres only):
# gbrain-local-check.sh FAILs and gbrain-obsidian-sync.sh exits early unless `gbrain engine status --json`
# reports effective_engine "postgres". Feeds a fake gbrain (temp HOME) with pglite, postgres, a missing value
# and no JSON at all. No live brain, no network write; the vault and HOME are temp dirs.
# (alta-bootstrap S3's guard is covered by `alta-bootstrap selftest`.)
# usage: tests/test-gbrain-engine-guard.sh   -> exit 0 when every case passes
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd -P)"
CHECK="$ROOT/scripts/brain/gbrain-local-check.sh"
SYNC="$ROOT/scripts/brain/gbrain-obsidian-sync.sh"
TMP="$(cd "$(mktemp -d "${TMPDIR:-/tmp}/gbrain-engine-guard.XXXXXX")" && pwd -P)"
trap 'rm -rf "$TMP"' EXIT
pass=0; failn=0
t() { if [ "$2" = 0 ]; then echo "OK   $1"; pass=$((pass+1)); else echo "FAIL $1${3:+ :: $3}"; failn=$((failn+1)); fi; }

# fake gbrain: engine status prints $FAKE_STATUS; export/recall/config succeed and are logged
mk_home() {   # $1 case name, $2 engine-status output
  local h="$TMP/$1"
  mkdir -p "$h/.bun/bin"
  printf '%s\n' "$2" > "$h/status.json"
  cat > "$h/.bun/bin/gbrain" <<EOF
#!/bin/sh
echo "\$*" >> "$h/calls.log"
case "\$1 \$2 \$3" in
  "engine status --json") [ -s "$h/status.json" ] && cat "$h/status.json"; exit 0 ;;
esac
case "\$1" in
  export) mkdir -p "\$3" && echo "# page" > "\$3/p.md" ;;
  recall) echo "fact id=1" ;;
  config) echo "ollama:test" ;;
esac
exit 0
EOF
  chmod 755 "$h/.bun/bin/gbrain"
  echo "$h"
}

status() {   # $1 engine or "" for a missing value
  if [ -n "$1" ]; then
    printf '{"schema_version":1,"brain_id":"host","effective_engine":"%s","config_file_engine":"%s","thin_client":false}' "$1" "$1"
  else
    printf '{"schema_version":1,"brain_id":"host","thin_client":false}'
  fi
}

run_check() { HOME="$1" OPENCLAW_CONFIG="$1/none.json" OLLAMA_HOST=127.0.0.1:9 PATH="/usr/bin:/bin" zsh "$CHECK" 2>&1; }
run_sync()  { HOME="$1" PATH="/usr/bin:/bin" zsh "$SYNC" "$1/vault" 2>&1; }

for c in pglite postgres missing nojson; do
  case "$c" in
    missing) st="$(status "")" ;;
    nojson)  st="" ;;
    *)       st="$(status "$c")" ;;
  esac
  h="$(mk_home "$c" "$st")"

  out="$(run_check "$h")"
  if [ "$c" = postgres ]; then
    echo "$out" | grep -q '^OK   gbrain engine postgres$'; t "local-check: $c -> OK engine line" $? "$out"
    ! echo "$out" | grep -q '^FAIL gbrain engine'; t "local-check: $c -> no engine FAIL" $? "$out"
  else
    want="${c/missing/unknown}"; want="${want/nojson/unknown}"
    echo "$out" | grep -q "^FAIL gbrain engine $want (expected postgres"; t "local-check: $c -> FAIL engine $want (G1)" $? "$out"
    run_check "$h" >/dev/null; [ $? -eq 1 ]; t "local-check: $c -> exit 1" $?
  fi

  : > "$h/calls.log"
  out="$(run_sync "$h")"; rc=$?
  if [ "$c" = postgres ]; then
    [ $rc -eq 0 ] && [ -f "$h/vault/pages/p.md" ] && [ -f "$h/vault/facts.md" ]
    t "obsidian-sync: $c -> vault refreshed (exit 0)" $? "rc=$rc $out"
  else
    [ $rc -eq 1 ] && echo "$out" | grep -q '^G1: gbrain engine .*not postgres'; t "obsidian-sync: $c -> early exit 1 with a G1 message" $? "rc=$rc $out"
    [ ! -e "$h/vault" ] && ! grep -qE '^(export|recall)' "$h/calls.log"
    t "obsidian-sync: $c -> no vault written, no export/recall (brain never opened)" $? "$(cat "$h/calls.log")"
  fi
done

echo "$([ $failn -eq 0 ] && echo OK || echo FAIL) gbrain engine guard selftest: $pass passed, $failn failed"
[ $failn -eq 0 ]
