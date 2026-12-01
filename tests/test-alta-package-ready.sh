#!/bin/zsh
# tests/test-alta-package-ready.sh: offline selftest of scripts/checks/alta-package-ready (plan 2026-11-27 B4).
# Builds a CLEAN and a DIRTY fixture package repo in a temp dir (placeholder owner terms only) and asserts:
#   clean = exit 0, 0 FAIL; dirty = exit 1 with the expected FAIL per criterion, including an owner path that lives
#   only in an old commit (history-only hit); the check never writes into the target repo.
# usage: zsh tests/test-alta-package-ready.sh [--keep]
set -u
R="${0:A:h:h}"
CHECK="$R/scripts/checks/alta-package-ready"
T=$(mktemp -d -t alta-package-ready-test); KEEP=0; [[ "${1:-}" == --keep ]] && KEEP=1
trap '(( KEEP )) || rm -rf "$T"' EXIT
# Run from a git hook (alta-os-check in pre-commit), GIT_DIR / GIT_INDEX_FILE point at the caller's repo: the fixture
# git commands would commit into it. Drop every repo-locating variable first (tested below with a hostile GIT_DIR).
unset GIT_DIR GIT_INDEX_FILE GIT_WORK_TREE GIT_PREFIX GIT_OBJECT_DIRECTORY GIT_COMMON_DIR GIT_ALTERNATE_OBJECT_DIRECTORIES GIT_NAMESPACE GIT_QUARANTINE_PATH
pass=0 fail=0
ok() { print -r -- "PASS $*"; (( pass++ )); }
ko() { print -r -- "FAIL $*"; (( fail++ )); }
chk() { local d="$1"; shift; if "$@"; then ok "$d"; else ko "$d"; fi; }
has() { grep -qF -- "$2" "$1"; }

# Placeholder owner: the keyword list holds a made-up name; the real list is never read.
export ALTA_PRIVACY_KEYWORDS="$T/keywords.txt"
print -r -- 'ownerjane' > "$ALTA_PRIVACY_KEYWORDS"
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
G=(git -c user.name=fixture -c user.email=fixture@example.invalid -c init.defaultBranch=main -c commit.gpgsign=false -c tag.gpgsign=false -c core.hooksPath=/dev/null)
fp() { (cd "$1/.git" && find . -type f -print0 | sort -z | xargs -0 shasum 2>/dev/null | shasum); git -C "$1" status --porcelain; }

# ------------------------------------------------------------------ clean fixture
C="$T/cleanpkg"; mkdir -p "$C/cleanpkg" "$C/tests"; $G init -q "$C"
cat > "$C/cleanpkg/__init__.py" <<'EOF'
"""cleanpkg: posts a message to a chat through the Telegram Bot API."""
import os

API = "https://api.telegram.org"


def config_path():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "cleanpkg", "config.toml")


def token():
    return os.environ.get("CLEANPKG_TOKEN", "")


def main():
    print("config:", config_path())
    return 0
EOF
cat > "$C/tests/selftest.sh" <<'EOF'
#!/bin/sh
# offline: imports the package only
python3 -c 'import cleanpkg; assert cleanpkg.config_path().endswith("cleanpkg/config.toml")'
EOF
cat > "$C/pyproject.toml" <<'EOF'
[project]
name = "cleanpkg"
version = "1.0.0"

[project.scripts]
cleanpkg = "cleanpkg:main"
EOF
cat > "$C/README.md" <<'EOF'
# cleanpkg
Posts a message to a chat through the Telegram Bot API. Use of that API is subject to the Telegram Terms of Service.

## Install
pipx install .

## Configuration
CLEANPKG_TOKEN (env) and ~/.config/cleanpkg/config.toml.

## Usage
cleanpkg

## Limits
One message per call.
EOF
print -r -- 'MIT License (fixture)' > "$C/LICENSE"
print -r -- '# Contributing: open a merge request.' > "$C/CONTRIBUTING.md"
print -r -- '# Changelog\n## 1.0.0\n- first release' > "$C/CHANGELOG.md"
cat > "$C/.gitlab-ci.yml" <<'EOF'
workflow:
  rules:
    - if: $CI_PIPELINE_SOURCE == "merge_request_event"
lint:
  script: [python3 -m py_compile cleanpkg/__init__.py, sh -n tests/selftest.sh]
selftest:
  script: [sh tests/selftest.sh]
EOF
(cd "$C" && $G add -A && $G commit -qm "cleanpkg 1.0.0" && $G tag v1.0.0)

before=$(fp "$C")
"$CHECK" "$C" > "$T/clean.txt" 2>&1; rc=$?
chk "clean fixture: exit 0" [ $rc -eq 0 ]
chk "clean fixture: summary fail=0" has "$T/clean.txt" "fail=0"
for n in 1 2 3 4 5 6 7; do
  grep -qE "^(OK|WARN) +$n " "$T/clean.txt" && ok "clean fixture: criterion $n not FAIL" || ko "clean fixture: criterion $n ($(grep -E "^FAIL +$n " "$T/clean.txt"))"
done
chk "clean fixture: criterion 1 OK (tree + history clean)" grep -qE '^OK +1 owner-agnostic' "$T/clean.txt"
chk "clean fixture: criterion 7 names the service" grep -qE '^OK +7 .*Telegram Bot API' "$T/clean.txt"
chk "clean fixture: repo unchanged by the check" [ "$before" = "$(fp "$C")" ]

# ------------------------------------------------------------------ dirty fixture
D="$T/dirtypkg"; mkdir -p "$D/config"; $G init -q "$D"
# commit 1: an owner home path and the owner keyword, removed again in commit 2 (history-only hit)
print -r -- "notes of /Users/ownerjane/projects (ownerjane)" > "$D/notes.txt"
print -r -- 'print("v0")' > "$D/tool.py"
(cd "$D" && $G add -A && $G commit -qm "first")
rm "$D/notes.txt"
cat > "$D/tool.py" <<'EOF'
STATE = "~/.openclaw/dirtypkg/state.json"
URL = "https://api.telegram.org/bot"
print("state", STATE)
EOF
# an example config with a credential-looking value, assembled at run time (never a literal in this repo)
k="api""_key"; v="q8Zr3LmX0pT7""vB2nK9sWd4Fh"
print -r -- "{\"$k\": \"$v\"}" > "$D/config/app.json.example"
print -r -- '# dirtypkg\nRun tool.py.' > "$D/README.md"
(cd "$D" && $G add -A && $G commit -qm "second" && $G tag release-1)

before=$(fp "$D")
"$CHECK" "$D" > "$T/dirty.txt" 2>&1; rc=$?
chk "dirty fixture: exit 1" [ $rc -eq 1 ]
chk "dirty fixture: summary fail=7" has "$T/dirty.txt" "fail=7"
chk "1 history-only hit on notes.txt (keyword)" grep -qE 'FAIL history-only: notes\.txt: .*keyword' "$T/dirty.txt"
chk "1 history-only owner home path" grep -qE 'FAIL history-only: notes\.txt: owner home path' "$T/dirty.txt"
chk "1 squash required (R-055)" has "$T/dirty.txt" "squashed before going public (R-055)"
chk "1 no tree hit for the removed file" [ -z "$(grep -E 'FAIL tree: notes\.txt' "$T/dirty.txt")" ]
chk "2 hardcoded ~/.openclaw in tool.py" grep -qE 'FAIL tool\.py:1 hardcodes ~/\.openclaw' "$T/dirty.txt"
chk "3 no standard packaging" grep -qE '^FAIL +3 packaging: no standard packaging' "$T/dirty.txt"
chk "4 credential value in the example file" grep -qE 'FAIL config/app\.json\.example:1: credential-looking value' "$T/dirty.txt"
if command -v gitleaks >/dev/null || [[ -x /opt/homebrew/bin/gitleaks ]]; then
  chk "4 gitleaks flags the example credential" grep -qE 'FAIL gitleaks [a-z-]+: tree in config/app\.json\.example' "$T/dirty.txt"
fi
chk "5 no LICENSE" has "$T/dirty.txt" "FAIL no LICENSE"
chk "5 README sections missing" grep -qE 'FAIL README has no install/configure/usage/limits section' "$T/dirty.txt"
chk "5 no CONTRIBUTING / CHANGELOG" grep -q 'FAIL no CONTRIBUTING' "$T/dirty.txt"
chk "5 no semver tag (release-1 is not v<x.y.z>)" grep -qE 'FAIL no semver tag v<x\.y\.z> \(tags: release-1\)' "$T/dirty.txt"
chk "6 no selftest and no .gitlab-ci.yml" grep -qE 'FAIL no selftest' "$T/dirty.txt"
chk "6 no .gitlab-ci.yml" has "$T/dirty.txt" "FAIL no .gitlab-ci.yml"
chk "7 upstream service not named in README" grep -qE 'FAIL README does not name upstream service\(s\): Telegram Bot API' "$T/dirty.txt"
chk "dirty fixture: repo unchanged by the check" [ "$before" = "$(fp "$D")" ]

# ------------------------------------------------------------------ fail-closed and usage
ALTA_PRIVACY_KEYWORDS="$T/missing.txt" "$CHECK" "$C" > "$T/nokw.txt" 2>&1; rc=$?
chk "missing keyword list: criterion 1 FAILs (fails closed)" [ $rc -eq 1 ] && grep -qE '^FAIL +1 owner-agnostic: .*keyword list' "$T/nokw.txt"
"$CHECK" "$T" > /dev/null 2>&1; rc=$?
chk "not a git repo: exit 2" [ $rc -eq 2 ]
"$CHECK" > /dev/null 2>&1; rc=$?
chk "no argument: exit 2" [ $rc -eq 2 ]
ALTA_GITLEAKS=none "$CHECK" "$C" > "$T/nogl.txt" 2>&1
chk "without gitleaks: criterion 4 WARN, still 0 FAIL" grep -qE '^WARN +4 credentials: gitleaks not installed' "$T/nogl.txt"

# a hook-like environment pointing at the clean fixture must not redirect the check away from its target
GIT_DIR="$C/.git" GIT_INDEX_FILE="$C/.git/index" "$CHECK" "$D" > "$T/hostile.txt" 2>&1; rc=$?
chk "inherited GIT_DIR/GIT_INDEX_FILE ignored: target still checked (exit 1, fail=7)" [ $rc -eq 1 ] && has "$T/hostile.txt" "END repo=dirtypkg ok=0 warn=0 fail=7"
chk "hostile env: both fixtures unchanged" [ "$before" = "$(fp "$D")" ]

(( fail )) && { print -r -- "--- clean report"; cat "$T/clean.txt"; print -r -- "--- dirty report"; cat "$T/dirty.txt"; }
print "test-alta-package-ready: $pass passed, $fail failed"
(( fail == 0 ))
