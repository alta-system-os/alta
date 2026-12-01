#!/bin/zsh
# test-alta-git-host.sh: offline tests of scripts/install/alta-git-host (lib/alta_git_host.py), both backends.
# Stub gh and glab on PATH (no network, no real CLI, nothing outside a temp dir); a temp system.toml per case.
# Covers: host selection (env, system.toml git_host, default gitlab.com), allowed hosts, clone URLs (https, ssh,
# logical alta:), slug/match parsing (subgroups, look-alikes), exists/visibility/clone on GitLab (glab) and GitHub (gh),
# backend picked by the URL's host, missing CLI and errors = exit 2, malformed system.toml fails closed.
# usage: tests/test-alta-git-host.sh [--quiet]     Exit 0 = all pass.
set -uo pipefail
QUIET=0; [[ "${1:-}" == --quiet ]] && QUIET=1
H="${0:A:h:h}/scripts/install/alta-git-host"
[[ -x "$H" ]] || { echo "FAIL helper missing: $H"; exit 1; }
T=$(mktemp -d "${TMPDIR:-/tmp}/test-alta-git-host.XXXXXX") || exit 1
trap 'rm -rf -- "$T"' EXIT
pass=0; failn=0
ok()  { pass=$((pass+1)); (( QUIET )) || echo "PASS $*"; }
bad() { failn=$((failn+1)); echo "FAIL $*"; }
# t <label> <expected exit> <expected stdout or -> cmd...
t() {
  local label="$1" want_rc="$2" want_out="$3"; shift 3
  local out rc; out=$("$@" 2>"$T/err"); rc=$?
  if (( rc != want_rc )); then bad "$label (exit $rc, want $want_rc; out=$out err=$(<$T/err))"
  elif [[ "$want_out" != - && "$out" != "$want_out" ]]; then bad "$label (out=$out, want $want_out)"
  else ok "$label"; fi
}

# --- stub CLIs: log argv + GITLAB_HOST, answer from fixtures
mkdir -p "$T/stub" "$T/nocli"
cat > "$T/stub/glab" <<'EOF'
#!/bin/zsh
print -r -- "glab GITLAB_HOST=${GITLAB_HOST:-} $*" >> "$STUB_LOG"
case "$1 $2" in
  "api projects/alta-system%2Ftools%2Flibrary") print -r -- '{"path_with_namespace":"alta-system/tools/library","visibility":"private"}' ;;
  "api projects/alta-system%2Finstall") print -r -- '{"path_with_namespace":"alta-system/install","visibility":"public"}' ;;
  "api projects/alta-system%2Fbroken") print -r -- "glab: connection refused" >&2; exit 1 ;;
  "api projects/"*) print -r -- '{"message":"404 Project Not Found"}'; print -r -- "glab: 404 Not Found (HTTP 404)" >&2; exit 1 ;;
  "repo clone") mkdir -p "$4/.git" ;;
  *) exit 3 ;;
esac
EOF
cat > "$T/stub/gh" <<'EOF'
#!/bin/zsh
print -r -- "gh $*" >> "$STUB_LOG"
case "$1 $2 $3" in
  "repo view github.com/altasystem-ai/alta-brain-setup") print -r -- '{"name":"alta-brain-setup","visibility":"PRIVATE"}' ;;
  "repo view github.com/altasystem-ai/alta-protocol") print -r -- '{"name":"alta-protocol","visibility":"INTERNAL"}' ;;
  "repo view github.com/example-system/offline") print -r -- "error connecting to api.github.com" >&2; exit 1 ;;
  "repo view "*) print -r -- "GraphQL: Could not resolve to a Repository with the name 'x'. (repository)" >&2; exit 1 ;;
  "repo clone "*) mkdir -p "$4/.git" ;;
  *) exit 3 ;;
esac
EOF
chmod +x "$T/stub/glab" "$T/stub/gh"
export STUB_LOG="$T/stub.log"; : > "$STUB_LOG"
export PATH="$T/stub:/usr/bin:/bin"
unset ALTA_GIT_HOST
toml() { print -rl -- "$@" > "$T/system.toml"; export ALTA_SYSTEM_TOML="$T/system.toml"; }

# --- host selection
export ALTA_SYSTEM_TOML="$T/absent.toml"
t "no system.toml: default host gitlab.com, gitlab backend" 0 $'gitlab.com\tgitlab' "$H" host
t "no system.toml: only gitlab.com allowed" 0 "gitlab.com" "$H" hosts
toml 'schema = 1' 'git_host = "github.com"'
t "system.toml git_host = github.com: gh backend" 0 $'github.com\tgithub' "$H" host
toml 'schema = 1' 'git_host = "git.example.org"' 'allowed_git_hosts = ["gitlab.com"]'
t "self-hosted git_host: gitlab backend" 0 $'git.example.org\tgitlab' "$H" host
t "allowed = system.toml list + selected host" 0 $'gitlab.com\ngit.example.org' "$H" hosts
ALTA_GIT_HOST=gitlab.com t "ALTA_GIT_HOST wins over system.toml" 0 $'gitlab.com\tgitlab' "$H" host
toml 'schema = 1' 'git_host = "bad host!"'
t "invalid git_host = exit 2" 2 - "$H" host
toml 'git_host = = broken'
t "malformed system.toml fails closed (exit 2)" 2 - "$H" host

# --- URLs and parsing (both hosts allowed, GitLab selected)
toml 'schema = 1' 'git_host = "gitlab.com"' 'allowed_git_hosts = ["github.com", "gitlab.com"]'
t "clone-url https on the selected host" 0 "https://gitlab.com/alta-system/tools/library.git" "$H" clone-url alta-system/tools/library
t "clone-url --ssh" 0 "git@gitlab.com:alta-system/engine.git" "$H" clone-url alta-system/engine --ssh
t "clone-url --logical" 0 "alta:alta-system/engine.git" "$H" clone-url alta-system/engine --logical
t "clone-url keeps a GitHub URL on GitHub" 0 "https://github.com/altasystem-ai/alta-protocol.git" "$H" clone-url git@github.com:altasystem-ai/alta-protocol.git
t "clone-url --logical refuses another host" 2 - "$H" clone-url https://github.com/altasystem-ai/alta-protocol --logical
t "clone-url refuses a host outside the allowlist" 2 - "$H" clone-url https://gitlab.example/a/b
t "clone-url refuses a bare name" 2 - "$H" clone-url engine
t "alias-config line" 0 'git config --global url."https://gitlab.com/".insteadOf "alta:"' "$H" alias-config
t "slug https with subgroups" 0 "alta-system/agents/librarian" "$H" slug https://gitlab.com/alta-system/agents/librarian.git
t "slug ssh GitLab" 0 "demo-system/demo-x" "$H" slug git@gitlab.com:demo-system/demo-x.git
t "slug ssh:// with trailing slash" 0 "demo-system/demo-x" "$H" slug ssh://git@gitlab.com/demo-system/demo-x/
t "slug GitHub https without .git" 0 "altasystem-ai/alta-protocol" "$H" slug https://github.com/altasystem-ai/alta-protocol
t "slug alta: logical remote" 0 "alta-system/engine" "$H" slug alta:alta-system/engine.git
t "slug host is case-insensitive" 0 "alta-system/engine" "$H" slug https://GitLab.com/alta-system/engine.git
t "slug look-alike path host = no match" 1 "" "$H" slug https://evil.example/gitlab.com/alta-system/engine
t "slug look-alike suffix host = no match" 1 "" "$H" slug https://gitlab.com.evil.example/alta-system/engine
t "slug credentials in URL = no match" 1 "" "$H" slug "https://user:pw""@gitlab.com/alta-system/engine"
t "slug local path = no match" 1 "" "$H" slug /tmp/remotes/gitlab.com/alta-system/engine.git
t "slug single segment = no match" 1 "" "$H" slug https://gitlab.com/engine
t "slug dot-dot segment = no match" 1 "" "$H" slug https://gitlab.com/../engine
t "match exact path" 0 "" "$H" match git@gitlab.com:demo-system/demo-x.git demo-system/demo-x
t "match refuses a deeper path" 1 "" "$H" match https://gitlab.com/demo-system/sub/demo-x demo-system/demo-x
t "match refuses another repo" 1 "" "$H" match https://gitlab.com/demo-system/other demo-system/demo-x
t "bad command = exit 2" 2 - "$H" frobnicate

# --- GitLab backend (glab stub)
: > "$STUB_LOG"
t "gitlab exists" 0 "" "$H" exists alta-system/tools/library
t "gitlab missing (404) = exit 1" 1 "" "$H" exists alta-system/nope
t "gitlab error = exit 2" 2 "" "$H" exists alta-system/broken
t "gitlab visibility private" 0 "private" "$H" visibility alta-system/tools/library
t "gitlab visibility public" 0 "public" "$H" visibility https://gitlab.com/alta-system/install.git
t "gitlab visibility of a missing repo = exit 2" 2 "" "$H" visibility alta-system/nope
grep -q 'glab GITLAB_HOST=gitlab.com api projects/alta-system%2Ftools%2Flibrary' "$STUB_LOG" \
  && ok "glab called with GITLAB_HOST and the url-encoded full path" || bad "glab call: $(<$STUB_LOG)"
t "gitlab clone" 0 "" "$H" clone alta-system/tools/library "$T/c1"
[[ -d "$T/c1/.git" ]] && grep -q 'glab GITLAB_HOST=gitlab.com repo clone alta-system/tools/library' "$STUB_LOG" \
  && ok "gitlab clone went through glab repo clone" || bad "gitlab clone: $(<$STUB_LOG)"
grep -q '^gh ' "$STUB_LOG" && bad "gh called for a GitLab repo" || ok "gh never called for GitLab repos"

# --- GitHub backend (gh stub), picked by the URL host
: > "$STUB_LOG"
t "github exists (URL)" 0 "" "$H" exists https://github.com/altasystem-ai/alta-brain-setup
t "github missing = exit 1" 1 "" "$H" exists git@github.com:altasystem-ai/nope.git
t "github offline = exit 2" 2 "" "$H" exists https://github.com/example-system/offline
t "github visibility normalised to lower case" 0 "private" "$H" visibility https://github.com/altasystem-ai/alta-brain-setup
t "github internal visibility" 0 "internal" "$H" visibility https://github.com/altasystem-ai/alta-protocol
t "github clone" 0 "" "$H" clone https://github.com/altasystem-ai/alta-brain-setup "$T/c2"
[[ -d "$T/c2/.git" ]] && grep -q 'gh repo clone github.com/altasystem-ai/alta-brain-setup' "$STUB_LOG" \
  && ok "github clone went through gh repo clone" || bad "github clone: $(<$STUB_LOG)"
grep -q '^glab ' "$STUB_LOG" && bad "glab called for a GitHub repo" || ok "glab never called for GitHub repos"
toml 'schema = 1' 'git_host = "github.com"'
t "github selected: a bare path goes to gh" 0 "private" "$H" visibility altasystem-ai/alta-brain-setup
toml 'schema = 1' 'git_host = "gitlab.com"'
t "GitHub URL refused when github.com is not allowed" 2 "" "$H" exists https://github.com/altasystem-ai/alta-brain-setup

# --- missing CLI = cannot tell
toml 'schema = 1' 'git_host = "gitlab.com"' 'allowed_git_hosts = ["github.com", "gitlab.com"]'
PATH="$T/nocli:/usr/bin:/bin" t "no glab on PATH = exit 2" 2 "" "$H" exists alta-system/tools/library
PATH="$T/nocli:/usr/bin:/bin" t "no gh on PATH = exit 2" 2 "" "$H" visibility https://github.com/altasystem-ai/alta-brain-setup

echo "test-alta-git-host: $pass passed, $failn failed"
(( failn == 0 ))
