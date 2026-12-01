#!/bin/zsh
# test-legacy-link.sh : offline self-test of the R-051 "legacy link" case in alta-os-check.
# A branch adds a linked script whose ~/.local/bin link already exists and points outside the runtime checkout (an old
# worktree). Builds a temp main checkout plus a linked worktree and a fake HOME, then checks:
#   1. from the worktree: the link is a WARN ("re-point to the runtime checkout before the merge"), the module is not FAIL,
#   2. from the worktree: the module's check runs the worktree copy, not the linked old script (which exits 1), and
#      no GIT_* variable exported by the caller (the pre-commit hook) reaches the checks,
#   3. control, from main after the merge: the same link is a FAIL ("not to the repo").
# Read-only on the real checkout, the Gateway and ~/.local/bin; writes only under a mktemp dir it removes.
set -u
# The pre-commit hook exports GIT_DIR/GIT_INDEX_FILE (and git may set others): drop every GIT_* variable so the temp
# repo's git commands cannot reach the real checkout (a re-init there would set core.bare=true).
for v in ${(k)parameters[(I)GIT_*]}; do unset $v; done
SRC=${0:A:h:h}
# Owner OS repo content under test: an Engine checkout (marker .alta-engine) ships this file but not that content.
if [[ -e "$SRC/.alta-engine" && ! -e "$SRC/MANIFEST.yaml" ]]; then print "SKIP test-legacy-link: needs MANIFEST.yaml of the owner OS repo, not part of an Engine checkout"; exit 0; fi
T=$(mktemp -d -t legacy-link); trap 'rm -rf "$T"' EXIT
pass=0; failn=0
ok() { print "ok   $1"; pass=$((pass+1)); }
ko() { print "FAIL $1"; failn=$((failn+1)); }
G=(git -c user.name=selftest -c user.email=selftest@localhost -c core.hooksPath=/dev/null -c commit.gpgsign=false)

rsync -a --exclude .git "$SRC/" "$T/main/"
M=$T/main; W=$T/wt; H=$T/home; B=legacy-tool-selftest.sh
$G init -q -b main "$M" || { ko "temp repo init"; exit 1; }
[[ $(git -C "$M" rev-parse --path-format=absolute --git-common-dir 2>/dev/null) == "${M:A}/.git" ]] \
  || { ko "temp repo does not resolve to $M/.git: refusing to write"; exit 1; }
(cd "$M" && $G add -A && $G commit -qm base) || { ko "temp repo setup"; exit 1; }
(cd "$M" && $G worktree add -q -b build/legacy "$W") || { ko "temp worktree setup"; exit 1; }

# the branch adds the script and its module; the old worktree copy exits 1
mkdir -p "$W/agents/legacyselftest" "$T/oldwt/bin" "$H/.local/bin"
print '#!/bin/zsh\nexit 0' > "$W/agents/legacyselftest/$B"; chmod +x "$W/agents/legacyselftest/$B"
print '#!/bin/zsh\necho old copy; exit 1' > "$T/oldwt/bin/$B"; chmod +x "$T/oldwt/bin/$B"
ln -s "$T/oldwt/bin/$B" "$H/.local/bin/$B"
/usr/bin/python3 -I - "$W/MANIFEST.yaml" "$B" <<'PY'
import sys
p, b = sys.argv[1], sys.argv[2]
s = open(p).read()
mod = (f'modules:\n\n  legacy-selftest:\n    layer: catalogue\n    owner: selftest\n'
       f'    description: legacy link selftest\n    files: [agents/legacyselftest/{b}]\n    check:\n      - "~/.local/bin/{b}"\n'
       f'      - "test -z \\"${{GIT_DIR-}}${{GIT_INDEX_FILE-}}\\""\n')
assert "\nmodules:\n" in s
open(p, "w").write(s.replace("\nmodules:\n", "\n" + mod, 1))
PY
(cd "$W" && $G add -A && $G commit -qm "add legacy-selftest") || { ko "temp branch commit"; exit 1; }

# run as the pre-commit hook does, with GIT_DIR/GIT_INDEX_FILE exported (here at a decoy): checks must not see them
mkdir -p "$T/decoy"
out=$(cd /tmp && GIT_DIR="$T/decoy" GIT_INDEX_FILE="$T/decoy/index" HOME="$H" ALTA_OS_REPO="$W" "$W/scripts/checks/alta-os-check" --module legacy-selftest 2>&1)
grep -q "links to $T/oldwt/bin/$B, outside the runtime checkout: .*re-point to the runtime checkout before the merge" <<< "$out" \
  && ok "worktree: legacy link is a WARN to re-point before the merge" || ko "worktree: expected the legacy-link WARN: $(print -r -- "$out" | tail -4)"
grep -q '^FAIL  legacy-selftest' <<< "$out" && ko "worktree: module FAILs: $(print -r -- "$out" | grep -A3 '^FAIL  legacy-selftest')" \
  || ok "worktree: module is not FAIL"
grep -q "check \`" <<< "$out" && ko "worktree: check did not run the worktree copy: $(grep 'check `' <<< "$out")" \
  || ok "worktree: checks ran the worktree copy (the old copy exits 1) without the caller's GIT_* variables"

# control: merged into main, the same link seen from main is a FAIL
(cd "$M" && $G merge -q --ff-only build/legacy) || { ko "temp merge"; exit 1; }
out=$(cd /tmp && HOME="$H" ALTA_OS_REPO="$M" "$M/scripts/checks/alta-os-check" --module legacy-selftest 2>&1)
grep -q '^FAIL  legacy-selftest' <<< "$out" && grep -q "~/.local/bin/$B links to $T/oldwt/bin/$B, not to the repo" <<< "$out" \
  && ok "control: from main the same link is a FAIL" || ko "control: expected a FAIL from main: $(print -r -- "$out" | tail -4)"

print "\n$pass passed, $failn failed"
[[ $failn -eq 0 ]]
