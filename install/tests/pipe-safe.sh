#!/bin/bash
# tests/pipe-safe.sh: install.sh must survive `curl ... | bash` even when a command inside it reads stdin.
# 1. install.sh parses; 2. its body is one { ... } group (first code line `{`, last line `}`), so bash reads the whole
# script before running it; 3. the mechanism itself: a stdin-reading command swallows the rest of an ungrouped piped
# script, and does not in a grouped one.
set -u
cd "$(dirname "$0")/../.." || exit 1
fail=0
ok()  { printf 'OK   %s\n' "$*"; }
bad() { printf 'FAIL %s\n' "$*"; fail=1; }

bash -n install.sh && ok "install.sh parses (bash -n)" || bad "install.sh does not parse"

first="$(grep -v -E '^[[:space:]]*(#|$)' install.sh | head -n1)"
last="$(grep -v -E '^[[:space:]]*$' install.sh | tail -n1)"
[ "$first" = "{" ] && ok "first code line is {" || bad "first code line is '$first', expected {"
[ "$last" = "}" ] && ok "last line is }" || bad "last line is '$last', expected }"

ungrouped=$'cat >/dev/null\necho REACHED\n'
grouped=$'{\ncat >/dev/null\necho REACHED\n}\n'
[ -z "$(printf '%s' "$ungrouped" | bash)" ] && ok "control: an ungrouped piped script loses its tail to a stdin reader" \
  || bad "control did not reproduce the stdin swallow"
[ "$(printf '%s' "$grouped" | bash)" = REACHED ] && ok "a grouped piped script runs to its end" \
  || bad "grouped piped script did not reach its end"

[ "$fail" = 0 ] && echo "OK pipe-safe: all checks passed" || { echo "FAIL pipe-safe"; exit 1; }
