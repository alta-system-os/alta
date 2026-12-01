#!/bin/zsh
# agent-prepush-test.sh: offline tests of the R-019 push guard (agent-precommit.sh --pre-push, module agent-repos).
# Builds throwaway agent repos and local bare remotes in a temp dir (no network, nothing outside the temp dir) and checks:
# every personal repo, with or without [privacy] personal_content = true, may push only to <group>/<domain> (system.toml
# group, default <owner>-os) or the legacy <owner>-system/<repo> on an allowed git host (GitLab or GitHub, from a temp system.toml; alta: logical remotes too); the shared groups alta-system/*
# and altasystem-ai/* are always refused; a host left out of allowed_git_hosts is refused; real `git push` to a refused
# remote leaves the bare repo empty; agent-check.sh gives the same verdict on a repo's remote.
# Tests the guard next to this script (the branch copy), not ~/.local/bin. Exit 0 = all pass.
# usage: agent-prepush-test.sh [--quiet] | --help
set -uo pipefail
case "${1:-}" in --help|-h) sed -n 2,9p "$0" | sed 's/^# \{0,1\}//'; exit 0 ;; esac
QUIET=0; [[ "${1:-}" == --quiet ]] && QUIET=1
unset GIT_DIR GIT_INDEX_FILE GIT_WORK_TREE GIT_PREFIX GIT_OBJECT_DIRECTORY GIT_ALTERNATE_OBJECT_DIRECTORIES GIT_COMMON_DIR
GUARD="${0:A:h}/agent-precommit.sh"
[[ -x "$GUARD" ]] || { echo "FAIL guard missing: $GUARD"; exit 1; }
T=$(mktemp -d "${TMPDIR:-/tmp}/agent-prepush-test.XXXXXX") || exit 1
trap 'rm -rf -- "$T"' EXIT
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 GIT_TERMINAL_PROMPT=0
unset ALTA_GIT_HOST
export ALTA_SYSTEM_TOML="$T/system.toml"   # hermetic machine config: both hosts allowed, GitLab selected
print -rl -- 'schema = 1' 'git_host = "gitlab.com"' 'allowed_git_hosts = ["github.com", "gitlab.com"]' > "$ALTA_SYSTEM_TOML"
pass=0; failn=0
ok()  { pass=$((pass+1)); (( QUIET )) || echo "PASS $*"; }
bad() { failn=$((failn+1)); echo "FAIL $*"; }

# make_repo <dir name> <optin 0|1> [owner in agent.toml]
make_repo() {
  local r="$T/agents/$1" own="${3:-${1%%-*}}"
  mkdir -p "$r/hooks"
  git -C "$r" init -q -b main
  { print -r -- "id = \"${1#*-}\""; print -r -- "owner = \"$own\""; print -r -- "domain = \"${1#*-}\""
    (( $2 )) && { print; print -r -- "[privacy]"; print -r -- "personal_content = true"; } } > "$r/agent.toml"
  print -r -- '#!/bin/zsh' "exec \"$GUARD\" --pre-push \"\$@\"" > "$r/hooks/pre-push"; chmod +x "$r/hooks/pre-push"
  git -C "$r" config core.hooksPath hooks
  git -C "$r" add -A && git -C "$r" -c user.name=test -c user.email=test@example.invalid commit -qm init
  print -r -- "$r"
}
# direct <expect allow|block> <repo> <url> <label>: call the guard exactly as git does (cwd = repo, args NAME URL)
direct() {
  local out rc; out=$(cd "$2" && "$GUARD" --pre-push origin "$3" </dev/null 2>&1); rc=$?
  if [[ "$1" == allow ]]; then (( rc == 0 )) && ok "$4" || bad "$4 (expected allow, got: $out)"
  else (( rc != 0 )) && [[ "$out" == *"pre-push: BLOCKED"* ]] && ok "$4" || bad "$4 (expected block, rc=$rc: $out)"; fi
}
# e2e_block <repo> <bare path> <label>: real git push to a local bare remote must be refused and leave it empty
e2e_block() {
  mkdir -p "${2:h}"; git init -q --bare "$2"
  if git -C "$1" push -q "$2" HEAD:refs/heads/main >/dev/null 2>&1; then bad "$3 (push went through)"
  elif git --git-dir="$2" rev-parse -q --verify refs/heads/main >/dev/null; then bad "$3 (ref reached the bare repo)"
  else ok "$3"; fi
}

plain=$(make_repo example-plain 0)      # no opt-in
optin=$(make_repo example-optin 1)      # [privacy] personal_content = true

for r in $plain $optin; do
  n="${r:t}"; tag="$n ($([[ $n == *optin ]] && echo opt-in || echo no opt-in))"
  # outside the owner's org: blocked with and without the opt-in
  e2e_block "$r" "$T/remotes/elsewhere/$n.git"                    "$tag: git push to a local bare outside example-system is blocked"
  e2e_block "$r" "$T/remotes/github.com/example-system/$n.git"     "$tag: local path that merely contains github.com/example-system is blocked"
  direct block "$r" "https://github.com/other-system/$n.git"      "$tag: another owner's org is blocked"
  direct block "$r" "https://github.com/example-system/other.git"   "$tag: right org, wrong repo name is blocked"
  direct block "$r" "https://gitlab.example/example-system/$n.git" "$tag: host outside allowed_git_hosts is blocked"
  direct block "$r" "https://gitlab.com.evil.example/example-system/$n.git" "$tag: look-alike GitLab host is blocked"
  direct block "$r" "https://gitlab.com/example-system/sub/$n.git" "$tag: subgroup under the owner's group is blocked"
  direct block "$r" "https://evil.example/github.com/example-system/$n.git" "$tag: look-alike URL is blocked"
  direct block "$r" ""                                             "$tag: empty URL is blocked"
  # shared org: always blocked
  e2e_block "$r" "$T/remotes/altasystem-ai/$n.git"                 "$tag: git push to a remote under altasystem-ai is blocked"
  direct block "$r" "https://github.com/altasystem-ai/$n.git"      "$tag: https altasystem-ai is blocked"
  direct block "$r" "git@github.com:altasystem-ai/alta-module-${n#*-}.git" "$tag: ssh altasystem-ai template is blocked"
  direct block "$r" "https://github.com/AltaSystem-AI/$n.git"      "$tag: altasystem-ai is blocked case-insensitively"
  direct block "$r" "https://gitlab.com/alta-system/$n.git"        "$tag: GitLab product group alta-system is blocked"
  direct block "$r" "git@gitlab.com:alta-system/agents/${n#*-}.git" "$tag: ssh alta-system subgroup is blocked"
  direct block "$r" "alta:alta-system/$n.git"                      "$tag: logical alta:alta-system is blocked"
  # correct org: allowed
  direct allow "$r" "https://github.com/example-system/$n.git"      "$tag: https example-system/$n is allowed"
  direct allow "$r" "https://github.com/example-system/$n"          "$tag: https without .git is allowed"
  direct allow "$r" "git@github.com:example-system/$n.git"          "$tag: ssh example-system/$n is allowed"
  direct allow "$r" "https://gitlab.com/example-system/$n.git"      "$tag: GitLab https example-system/$n is allowed"
  direct allow "$r" "git@gitlab.com:example-system/$n.git"          "$tag: GitLab ssh example-system/$n is allowed"
  direct allow "$r" "ssh://git@gitlab.com/example-system/$n.git"    "$tag: GitLab ssh:// example-system/$n is allowed"
  direct allow "$r" "alta:example-system/$n.git"                    "$tag: logical alta:example-system/$n is allowed"
  # new layout: <group>/<domain>, group default <owner>-os (system.toml without a group key)
  d="${n#example-}"
  direct allow "$r" "https://gitlab.com/example-os/$d.git"          "$tag: new layout example-os/$d is allowed"
  direct allow "$r" "git@gitlab.com:example-os/$d.git"              "$tag: new layout ssh example-os/$d is allowed"
  direct block "$r" "https://gitlab.com/example-os/other.git"       "$tag: owner group, wrong domain is blocked"
  direct block "$r" "https://gitlab.com/example-os/sub/$d.git"      "$tag: subgroup under the owner group is blocked"
  direct block "$r" "https://gitlab.com/other-os/$d.git"            "$tag: another owner's -os group is blocked"
  direct block "$r" "https://gitlab.com/example-os-evil/$d.git"     "$tag: look-alike owner group is blocked"
done
# system.toml group key (alta-bootstrap layout)
print -rl -- 'schema = 1' 'owner = "example"' 'group = "example-private"' 'allowed_git_hosts = ["github.com", "gitlab.com"]' > "$T/group.toml"
ALTA_SYSTEM_TOML="$T/group.toml" direct allow "$plain" "https://gitlab.com/example-private/plain.git" "system.toml group: <group>/<domain> is allowed"
ALTA_SYSTEM_TOML="$T/group.toml" direct allow "$plain" "https://gitlab.com/example-system/example-plain.git" "system.toml group: legacy <owner>-system/<repo> still allowed"
ALTA_SYSTEM_TOML="$T/group.toml" direct block "$plain" "https://gitlab.com/example-os/plain.git" "system.toml group: the default -os group is not allowed when another group is set"
ALTA_SYSTEM_TOML="$T/group.toml" direct block "$plain" "https://gitlab.com/altasystem-ai/plain.git" "system.toml group: shared group altasystem-ai still blocked"
ALTA_SYSTEM_TOML="$T/group.toml" direct block "$plain" "https://gitlab.com/alta-system/plain.git" "system.toml group: shared group alta-system still blocked"
# another owner's system.toml: its group is not trusted for this repo, default <owner>-os applies
print -rl -- 'schema = 1' 'owner = "other"' 'group = "other-os"' 'allowed_git_hosts = ["gitlab.com"]' > "$T/other.toml"
ALTA_SYSTEM_TOML="$T/other.toml" direct block "$plain" "https://gitlab.com/other-os/plain.git" "other owner's system.toml group is blocked"
ALTA_SYSTEM_TOML="$T/other.toml" direct allow "$plain" "https://gitlab.com/example-os/plain.git" "other owner's system.toml: own default group still allowed"
# a shared or malformed group in system.toml fails closed
print -rl -- 'schema = 1' 'owner = "example"' 'group = "alta-system"' 'allowed_git_hosts = ["gitlab.com"]' > "$T/shared.toml"
ALTA_SYSTEM_TOML="$T/shared.toml" direct block "$plain" "https://gitlab.com/alta-system/plain.git" "system.toml group = alta-system is blocked"
ALTA_SYSTEM_TOML="$T/shared.toml" direct block "$plain" "https://gitlab.com/example-system/example-plain.git" "system.toml group = alta-system blocks every push (fails closed)"
print -rl -- 'schema = 1' 'owner = "example"' 'group = "Bad/Group"' 'allowed_git_hosts = ["gitlab.com"]' > "$T/badgroup.toml"
ALTA_SYSTEM_TOML="$T/badgroup.toml" direct block "$plain" "https://gitlab.com/example-os/plain.git" "malformed system.toml group is blocked"
# altasystem-ai message names the promotion path
out=$(cd "$plain" && "$GUARD" --pre-push origin "https://github.com/altasystem-ai/example-plain.git" 2>&1)
[[ "$out" == *agent-promote* ]] && ok "altasystem-ai refusal points to agent-promote" || bad "altasystem-ai refusal message: $out"
# owner consistency and fail-closed parsing
mism=$(make_repo example-mismatch 0 other)
direct block "$mism" "https://github.com/example-system/example-mismatch.git" "agent.toml owner != repo dir owner is blocked"
broken=$(make_repo example-broken 1); print -r -- 'not = = toml' >> "$broken/agent.toml"
direct block "$broken" "https://github.com/example-system/example-broken.git" "unparsable agent.toml is blocked"
# allowlist from system.toml (R-035): GitLab only -> GitHub refused
print -rl -- 'schema = 1' 'allowed_git_hosts = ["gitlab.com"]' > "$T/gitlab-only.toml"
ALTA_SYSTEM_TOML="$T/gitlab-only.toml" direct block "$plain" "https://github.com/example-system/example-plain.git" "GitHub refused when only gitlab.com is allowed"
ALTA_SYSTEM_TOML="$T/gitlab-only.toml" direct allow "$plain" "https://gitlab.com/example-system/example-plain.git" "GitLab allowed when only gitlab.com is allowed"
ALTA_SYSTEM_TOML="$T/none.toml" direct allow "$plain" "https://gitlab.com/example-system/example-plain.git" "no system.toml: gitlab.com is the default host"
ALTA_SYSTEM_TOML="$T/none.toml" direct block "$plain" "https://github.com/example-system/example-plain.git" "no system.toml: GitHub is not allowed"
print -r -- 'git_host = = broken' > "$T/broken.toml"
ALTA_SYSTEM_TOML="$T/broken.toml" direct block "$plain" "https://gitlab.com/example-system/example-plain.git" "malformed system.toml blocks (fails closed)"
noowner=$(make_repo nodash 0)
direct block "$noowner" "https://github.com/nodash-system/nodash.git" "repo dir without <owner>-<domain> is blocked"

# agent-check.sh (next to this script) judges a repo's remotes with the same guard: one rule for both checks
CHECK="${0:A:h}/agent-check.sh"
print -r -- '{}' > "$T/openclaw.json"
rem=$(make_repo example-remote 0)
# chk <expect OK|FAIL> <url> <label> [system.toml]: set origin, run agent-check on that repo, read its origin line
chk() {
  git -C "$rem" remote remove origin 2>/dev/null; git -C "$rem" remote add origin "$2"
  local line; line=$(ALTA_SYSTEM_TOML="${4:-$ALTA_SYSTEM_TOML}" ALTA_AGENTS_ROOT="$T/agents" OPENCLAW_CONFIG="$T/openclaw.json" \
    zsh "$CHECK" example-remote 2>&1 | grep 'remote origin')
  [[ "$line" == "$1 "* ]] && ok "agent-check: $3" || bad "agent-check: $3 (expected $1, got: ${line:-no origin line})"
}
chk OK   "https://gitlab.com/example-os/remote.git"              "new layout <owner>-os/<domain> is OK"
chk OK   "https://gitlab.com/example-system/example-remote.git"  "legacy <owner>-system/<repo> is OK"
chk FAIL "https://gitlab.com/alta-system/remote.git"             "shared group alta-system FAILs"
chk FAIL "https://github.com/altasystem-ai/example-remote.git"   "shared group altasystem-ai FAILs"
chk FAIL "https://gitlab.com/other-os/remote.git"                "another owner's -os group FAILs"
chk FAIL "https://gitlab.com/example-os/other.git"               "owner group, wrong domain FAILs"
chk OK   "https://gitlab.com/example-private/remote.git"         "system.toml group key: <group>/<domain> is OK" "$T/group.toml"
chk FAIL "https://gitlab.com/other-os/remote.git"                "other owner's system.toml group FAILs" "$T/other.toml"

echo "agent-prepush-test: $pass passed, $failn failed"
(( failn == 0 ))
