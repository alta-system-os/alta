#!/bin/zsh
# test-automation-path-at-merge.sh : offline self-test of the "lands at merge" case of alta-os-check's automation
# path refs. A build worktree that moves a file the live automations read changes their export to the new path;
# that path exists in the worktree but not yet in the runtime checkout (still on main), so the check must not FAIL
# the commit. Checks, on a temp git repo (copy of this checkout) and a linked worktree of it:
#   1. an enabled automation export that points at <runtime checkout>/<path> which only the worktree has: WARN
#      "resolves at merge", no FAIL for it;
#   2. control: the same ref with the file in neither checkout is still a FAIL (the test bites).
# Read-only on the real checkout, the Gateway and ~/.local/bin; writes only under a mktemp dir it removes.
set -u
SRC=${0:A:h:h}
if [[ -e "$SRC/.alta-engine" && ! -e "$SRC/MANIFEST.yaml" ]]; then print "SKIP test-automation-path-at-merge: needs MANIFEST.yaml of the owner OS repo, not part of an Engine checkout"; exit 0; fi
T=$(mktemp -d -t autopath-merge); T=${T:A}; trap 'rm -rf "$T"' EXIT
pass=0; failn=0
ok() { print "ok   $1"; pass=$((pass+1)); }
ko() { print "FAIL $1"; failn=$((failn+1)); }
unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_COMMON_DIR
G=(git -c user.name=selftest -c user.email=selftest@invalid -c core.hooksPath=/dev/null -c commit.gpgsign=false)

rsync -a --exclude .git "$SRC/" "$T/live/"
$G -C "$T/live" init -q -b main && $G -C "$T/live" add -A && $G -C "$T/live" commit -q -m base || { ko "temp repo setup"; exit 1; }
$G -C "$T/live" worktree add -q -b selftest/move "$T/wt" main || { ko "temp worktree setup"; exit 1; }

ID=c371c3a5-2ffe-47a3-80f2-bfceba3f27d7      # Reviewer daily review: listed by module agent-reviewer, enabled
[[ -f "$T/wt/automations/$ID.json" ]] || { ko "automation $ID not exported in this checkout"; exit 1; }
NEW=agents/reviewer/SELFTEST-MOVED.md
/usr/bin/python3 -I - "$T/wt/automations/$ID.json" "~/live/$NEW" <<'PY'
import json, sys
p, ref = sys.argv[1], sys.argv[2]
j = json.load(open(p))
j["enabled"] = True
j["payload"]["message"] = f"Selftest. Read `{ref}` and stop."
json.dump(j, open(p, "w"), indent=2)
PY

# HOME is the temp dir: the check only reads home paths (~/...), so the fixture ref is ~/live/<path>
run() { (cd /tmp && HOME="$T" ALTA_OS_REPO="$T/wt" "$T/wt/scripts/checks/alta-os-check" --module agent-reviewer 2>&1) }

print "moved charter" > "$T/wt/$NEW"
out=$(run)
grep -q "references missing path ~/live/$NEW in the runtime checkout; this branch adds it, so it resolves at merge" <<< "$out" \
  && ok "path only in the worktree: WARN resolves at merge" || ko "path only in the worktree: expected the at-merge WARN: $(grep -F "$NEW" <<< "$out" | head -2)"
grep -E "^ +FAIL .*$NEW" <<< "$out" >/dev/null && ko "path only in the worktree still FAILs" || ok "path only in the worktree: no FAIL"

rm -f "$T/wt/$NEW"
out=$(run)
grep -E "^ +FAIL automation .*references missing path ~/live/$NEW\$" <<< "$out" >/dev/null \
  && ok "control: path in neither checkout FAILs" || ko "control: expected a FAIL: $(grep -F "$NEW" <<< "$out" | head -2)"

print "\n$pass passed, $failn failed"
[[ $failn -eq 0 ]]
