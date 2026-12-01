#!/bin/zsh
# tests/engine-selftest.sh: fresh-install test of an Alta Engine checkout. Runs everything under a temporary HOME
# (owner config, owner OS repo, ~/.local/bin links), so it never touches the real machine. Offline.
# Folder layout (R-038 point 13): no bin/; commands in agents/<id>/, scripts/<purpose>/, views/ (all linked).
# usage: tests/engine-selftest.sh [--keep]      (run from a clone: zsh tests/engine-selftest.sh)
set -u
E="${0:A:h:h}"
T=$(mktemp -d -t alta-engine-selftest); KEEP=0; [[ "${1:-}" == --keep ]] && KEEP=1
trap '(( KEEP )) || rm -rf "$T"' EXIT
unset ALTA_OS_REPO ALTA_OWNER ALTA_SYSTEM_TOML
export HOME="$T/home"; mkdir -p "$HOME"
pass=0 fail=0
ok() { print -r -- "PASS $*"; (( pass++ )); }
ko() { print -r -- "FAIL $*"; (( fail++ )); }
chk() { local d="$1"; shift; if "$@"; then ok "$d"; else ko "$d"; fi; }
OSR="$HOME/alta_system/testowner-system/testowner-operating-system"

print "== 1. engine checkout, no owner config"
chk "engine marker .alta-engine present" [ -e "$E/.alta-engine" ]
chk "no owner content in the engine (MANIFEST.yaml, alta.lock)" [ ! -e "$E/MANIFEST.yaml" -a ! -e "$E/alta.lock" ]
(cd /tmp && "$E/scripts/checks/alta-lock" check >/dev/null 2>&1); chk "alta-lock without owner config refuses (exit 2)" [ $? -eq 2 ]
(cd /tmp && "$E/scripts/checks/alta-os-check" --quiet >/dev/null 2>&1); chk "alta-os-check without owner config refuses (exit 2)" [ $? -eq 2 ]

print "== 2. owner repo (alta-bootstrap seed-core, which replaced alta-owner-init) and machine config"
PYB=/opt/homebrew/bin/python3; [[ -x $PYB ]] || PYB=python3
$PYB -I "$E/scripts/install/alta-bootstrap" seed-core --slug 'Bad-Slug' --os-repo "$OSR" >/dev/null 2>&1; chk "invalid slug refused (64)" [ $? -eq 64 -a ! -e "$OSR" ]
git config --global user.name engine-selftest; git config --global user.email engine-selftest@example.invalid   # temp HOME
out=$($PYB -I "$E/scripts/install/alta-bootstrap" seed-core --slug testowner --os-repo "$OSR" 2>&1); rc=$?
chk "seed-core: exit 0 and one commit" [ $rc -eq 0 -a -n "$(git -C "$OSR" log -1 --format=%h 2>/dev/null)" ]
for f in MANIFEST.yaml AGENTS.md ARCHITECTURE.md .gitignore alta.lock; do chk "owner repo has $f" [ -f "$OSR/$f" ]; done
chk "no placeholder left in the owner repo" [ -z "$(grep -rl '{{OWNER_' "$OSR" --exclude-dir=.git 2>/dev/null)" ]
out=$($PYB -I "$E/scripts/install/alta-bootstrap" seed-core --slug testowner --os-repo "$OSR" 2>&1); rc=$?
chk "second run is idempotent (KEEP, exit 0)" [ $rc -eq 0 -a "$(grep -c '  KEEP ' <<< "$out")" -ge 5 ]
mkdir -p "$HOME/.config/alta"   # O4's job in alta-bootstrap; written here so the engine tools resolve the owner repo
print -r -- "schema = 1
owner = \"testowner\"
kind = \"person\"
os_repo = \"$OSR\"" > "$HOME/.config/alta/system.toml"
r=$(/usr/bin/python3 -I "$E/lib/alta_owner.py" "$E"); chk "resolver reads system.toml (python 3.9 parser)" [ "$r" = "os_repo	${OSR:A}
owner	testowner" ]

print "== 3. engine tools against the new owner repo"
(cd /tmp && "$E/scripts/checks/alta-os-check" > "$T/oscheck.txt" 2>&1); rc=$?
chk "alta-os-check: exit 0, 0 FAIL" [ $rc -eq 0 ] ; grep -q ' 0 FAIL' "$T/oscheck.txt" && ok "alta-os-check summary 0 FAIL" || { ko "alta-os-check summary"; tail -5 "$T/oscheck.txt"; }
(cd /tmp && "$E/scripts/checks/alta-lock" check >/dev/null 2>&1); chk "alta-lock check exit 0" [ $? -eq 0 ]
(cd /tmp && "$E/scripts/backup/alta-backup" check >/dev/null 2>&1); chk "alta-backup check exit 0 (offline)" [ $? -eq 0 ]
(/usr/bin/python3 -I "$E/scripts/checks/depmap.py" --json >/dev/null 2>&1); chk "depmap runs against the owner repo" [ $? -eq 0 ]
out=$(zsh "$E/scripts/checks/agent-prepush-test.sh" 2>&1); chk "agent-prepush-test (push guard)" [ $? -eq 0 ]

print "== 4. alta-engine-link"
zsh "$E/scripts/install/alta-engine-link" >/dev/null; chk "dry run creates no link" [ ! -e "$HOME/.local/bin" ]
mkdir -p "$HOME/.local/bin"; print 'foreign' > "$HOME/.local/bin/alta-lock"
out=$(zsh "$E/scripts/install/alta-engine-link" --apply)
chk "existing foreign entry is skipped, not replaced" [ "$(cat "$HOME/.local/bin/alta-lock")" = foreign ]
chk "alta-os-check linked to the engine" [ "$HOME/.local/bin/alta-os-check" -ef "$E/scripts/checks/alta-os-check" ]
chk "no bin/ folder in the engine (folder layout)" [ ! -e "$E/bin" ]
for s in "$E"/agents/*/*(N.x) "$E"/scripts/*/*(N.x) "$E"/tools/*/*(N.x) "$E"/views/*(N.x); do   # every engine command is linked
  [[ ${s:t} == alta-lock ]] && continue   # the foreign entry above: skipped by design
  chk "${s#$E/} linked" [ "$HOME/.local/bin/${s:t}" -ef "$s" ]
done
out=$(zsh "$E/scripts/install/alta-engine-link" --apply); chk "second run: 0 new" grep -q '== 0 new' <<< "$out"
(cd /tmp && "$HOME/.local/bin/alta-os-check" --quiet >/dev/null 2>&1); chk "alta-os-check through the link: exit 0" [ $? -eq 0 ]

print "== summary: $pass passed, $fail failed"
(( fail == 0 ))
