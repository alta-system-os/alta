#!/bin/zsh
# guard-selftest.sh: offline self-test of the two day-1 blocks of plan foundation step 1.6.
#   A. OS repo private/ block: hooks/pre-push refuses a push carrying a path under private/, hooks/pre-commit refuses
#      a staged private/ path, a clean push passes.
#   B. alta-protocol content gate: private-labelled task or card refused, personal-agent card refused, unreadable card
#      refused, keyword / instance path / marker text held or refused, state commit belt fails closed, clean case passes.
#   C. agent-precommit.sh --scan-text --engine-paths: documented Engine layout paths pass, real owner/instance values
#      (dated or named memory files, concrete data kinds, store paths, e-mail, keyword) are still refused.
# Only temp repos, local bare remotes and fake data (fake keyword list, fake card command). No network, nothing
# installed, nothing under ~ written except mktemp dirs (removed at exit). usage: scripts/checks/guard-selftest.sh [-v]
set -uo pipefail
ROOT=${0:A:h:h:h}
VERBOSE=${1:-}
T=$(mktemp -d -t guard-selftest)
trap 'rm -rf "$T"' EXIT
pass=0; failn=0
ok()  { pass=$((pass+1)); [[ "$VERBOSE" == -v ]] && echo "PASS $*"; return 0; }
bad() { failn=$((failn+1)); echo "FAIL $*"; }
expect() { local want=$1 got=$2 what=$3; [[ "$want" == "$got" ]] && ok "$what" || bad "$what (want rc=$want, got rc=$got)"; }
export GIT_AUTHOR_NAME=selftest GIT_AUTHOR_EMAIL=selftest@example.invalid GIT_COMMITTER_NAME=selftest GIT_COMMITTER_EMAIL=selftest@example.invalid
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1

# ---------------------------------------------------------------- A. private/ path block
git init -q --bare "$T/remote.git"
git init -q -b main "$T/os"
cd "$T/os"
mkdir -p hooks scripts/checks
cp "$ROOT/hooks/pre-push" "$ROOT/hooks/pre-commit" hooks/
printf '#!/bin/sh\nexit 0\n' > scripts/checks/alta-os-check; chmod +x scripts/checks/alta-os-check hooks/*   # stub: only the private/ part is under test
printf 'private/\n' > .gitignore
git config core.hooksPath hooks
git remote add origin "$T/remote.git"
echo "clean content" > README.md
git add README.md .gitignore hooks scripts && git commit -qm "clean" || bad "A setup commit"
git push -q origin main 2>/dev/null; expect 0 $? "A1 clean push passes"

mkdir -p private && echo "fake private draft" > private/fake-note.md
git add -f private/fake-note.md
git commit -qm "try private" 2>/dev/null; expect 1 $? "A2 pre-commit refuses a staged private/ file"
git commit -q --no-verify -m "private via --no-verify" 2>/dev/null || bad "A3 setup (--no-verify commit)"
before=$(git --git-dir="$T/remote.git" rev-parse main)
git push -q origin main 2>/dev/null; expect 1 $? "A3 pre-push refuses a commit adding private/"
[[ "$(git --git-dir="$T/remote.git" rev-parse main)" == "$before" ]] && ok "A3 remote unchanged" || bad "A3 remote moved"

git rm -q --cached private/fake-note.md && git commit -q -m "untrack it again" 2>/dev/null; expect 0 $? "A3b pre-commit allows untracking a private/ file (no --no-verify)"
git push -q origin main 2>/dev/null; expect 1 $? "A4 removal on top does not help: history still carries private/"
git checkout -q -b feat/x "$before"
echo more >> README.md && git commit -qam "clean branch"
git push -q origin feat/x 2>/dev/null; expect 0 $? "A5 new clean branch passes"
git checkout -q -b feat/y main
git push -q origin feat/y 2>/dev/null; expect 1 $? "A6 new branch built on the private commit is refused"

# ---------------------------------------------------------------- B. alta-protocol content gate
KW="$T/fake-keywords.txt"
printf '# fake list for the self-test\nzebrafakeword\n' > "$KW"
export ALTA_PRIVACY_KEYWORDS="$KW" ALTA_PRIVACY_SCANNER="$ROOT/scripts/checks/agent-precommit.sh"
AP="$ROOT/tools/alta-protocol/alta-protocol"
# alta-protocol is an OS repo module, not shipped in the Engine: an Engine checkout (marker .alta-engine) without it
# skips the rest of B and says so (the fake keyword list above is also C's); anywhere else a missing script
# still fails every B check.
if [[ ! -e "$AP" && -e "$ROOT/.alta-engine" ]]; then
  echo "SKIP B alta-protocol content gate: tools/alta-protocol is not part of this Engine checkout"
  py_rc=0
else
export ALTA_PROTOCOL_SHARE="$T/share" ALTA_PROTOCOL_REPO="$T/ap" ALTA_PROTOCOL_CONFIG="$T/ap.yaml"
printf 'machine_id: selftest\ncapabilities: [local-llm]\nfounder: tester\n' > "$ALTA_PROTOCOL_CONFIG"
mkdir -p "$T/share" "$T/ap/map/planets" "$T/ap/config" "$T/ap/state/tasks"
cat > "$T/ap/map/vision.yaml" <<'EOF'
vision: self-test map
EOF
cat > "$T/ap/map/planets/demo.yaml" <<'EOF'
id: demo
name: demo
tasks:
  - {id: clean-task, title: clean, goal: do a clean thing, acceptance: [ok], resources: [local-llm]}
  - {id: private-task, title: p, goal: g, acceptance: [ok], resources: [local-llm], labels: [private]}
  - {id: flagged-task, title: f, goal: g, acceptance: [ok], resources: [local-llm], private: true}
  - {id: card-private, title: c, goal: g, acceptance: [ok], resources: [local-llm], card: fake-private}
  - {id: card-personal, title: c, goal: g, acceptance: [ok], resources: [local-llm], card: fake-personal}
  - {id: card-missing, title: c, goal: g, acceptance: [ok], resources: [local-llm], card: fake-missing}
  - {id: card-clean, title: c, goal: g, acceptance: [ok], resources: [local-llm], source_card: fake-clean}
EOF
printf 'providers: {local-llm: {}}\n' > "$T/ap/config/credit-policy.yaml"
( cd "$T/ap" && git init -q -b main && git add -A && git commit -qm init )
cat > "$T/fakecard" <<'EOF'
#!/bin/sh
case "$1" in
  fake-private)  echo '{"id":"fake-private","labels":["private","module:x"],"agentId":"main"}' ;;
  fake-personal) echo '{"id":"fake-personal","labels":["module:x"],"agentId":"medicine"}' ;;
  fake-clean)    echo '{"id":"fake-clean","labels":["module:x"],"agentId":"architect"}' ;;
  *) echo "card not found" >&2; exit 1 ;;
esac
EOF
chmod +x "$T/fakecard"
export FAKECARD="$T/fakecard"

"$AP" gate task private-task >/dev/null; expect 1 $? "B1 gate task: private-labelled task refused"
"$AP" gate task flagged-task >/dev/null; expect 1 $? "B2 gate task: private: true refused"
"$AP" gate task clean-task >/dev/null;   expect 0 $? "B3 gate task: clean task allowed"
echo "clean summary: 3 tests pass" | "$AP" gate text >/dev/null; expect 0 $? "B4 gate text: clean text allowed"
echo "met zebrafakeword yesterday" | "$AP" gate text >/dev/null; expect 1 $? "B5 gate text: keyword refused"
echo "copied ~/.openclaw/workspace/memory/x.md" | "$AP" gate text >/dev/null; expect 1 $? "B6 gate text: instance path refused"
echo "write to someone@example.com" | "$AP" gate text >/dev/null; expect 1 $? "B7 gate text: contact marker refused"
echo "clean" | ALTA_PRIVACY_KEYWORDS="$T/none.txt" "$AP" gate text >/dev/null; expect 1 $? "B8 gate text: missing keyword list fails closed"
n0=$(git -C "$T/ap" rev-list --count HEAD)
"$AP" run private-task build 1 >/dev/null; expect 1 $? "B10 run: private task refused before any model brief"
"$AP" send-back clean-task "note mentions zebrafakeword" >/dev/null; expect 1 $? "B11 founder note with keyword refused"
[[ "$(git -C "$T/ap" rev-list --count HEAD)" == "$n0" ]] && ok "B10-11 nothing committed" || bad "B10-11 a commit landed"
"$AP" validate >/dev/null; expect 1 $? "B12 validate: private tasks in the shared map fail the check"

# Internals (fake card command, eligible(), commit belt, hold), imported from the script itself.
PY="$HOME/.local/share/alta-protocol/.venv/bin/python"; [[ -x "$PY" ]] || PY=python3
"$PY" -I - "$AP" <<'EOF'
import importlib.machinery, importlib.util, os, stat, sys
ld = importlib.machinery.SourceFileLoader("ap", sys.argv[1])
spec = importlib.util.spec_from_loader("ap", ld); ap = importlib.util.module_from_spec(spec); ld.exec_module(ap)
ap.CARD_CMD = [os.environ["FAKECARD"]]
res = []
def check(name, cond): res.append((name, bool(cond)))
cfg = ap.local_cfg()
check("B13 card labeled private refused", not ap.card_gate("fake-private", cfg)[0])
check("B14 card owned by a personal agent refused", not ap.card_gate("fake-personal", cfg)[0])
check("B15 unreadable card refused (fails closed)", not ap.card_gate("fake-missing", cfg)[0])
check("B16 clean card allowed", ap.card_gate("fake-clean", cfg)[0])
tasks = ap.load_map()[2]
ap.pick_resource = lambda cfg, order, why: order[0] if order else None   # resources are not under test
ap.policy = lambda: {}
got = {t for t, job, r, why in ap.eligible(cfg, tasks, ap.all_states(tasks), {})[0]}
check("B17 eligible() keeps only clean tasks", got == {"clean-task", "card-clean"})
n0 = ap.git("rev-list", "--count", "HEAD").stdout.strip()
p = ap.state_file("clean-task")
open(p, "w").write("status: review\nresult: {summary: 'saw zebrafakeword'}\n")
check("B18 state commit with a keyword refused by the belt", ap.cas_commit([p], "belt test") is False)
check("B18 nothing committed, file reset", ap.git("rev-list", "--count", "HEAD").stdout.strip() == n0 and not os.path.exists(p))
os.makedirs(os.path.dirname(p), exist_ok=True)
open(p, "w").write("status: review\nresult: {summary: 'built the parser, tests pass'}\n")
check("B19 clean state commit passes", ap.cas_commit([p], "clean test") is True
      and ap.git("rev-list", "--count", "HEAD").stdout.strip() != n0)
real_scanner = ap.scanner
ap.scanner = lambda: None
check("B9 missing scanner: text refused (fails closed)", not ap.gate_text("clean text")[0])
open(p, "w").write("status: todo\n")
check("B9 missing scanner: even a clean state commit is refused", ap.cas_commit([p], "no scanner") is False)
ap.scanner = real_scanner
note = ap.hold("demo__build__1", "raw output with zebrafakeword", "personal/private keyword")
held = [f for f in os.listdir(ap.HELD)]
check("B20 held text stays local (0600), placeholder carries no content",
      "zebrafakeword" not in note and len(held) == 1
      and stat.S_IMODE(os.stat(os.path.join(ap.HELD, held[0])).st_mode) == 0o600)
ok_t, why_t = ap.gate_text("saw zebrafakeword here")
note2 = ap.hold("demo__build__2", "x", why_t)
note3 = ap.hold("demo__build__3", "x", "keyword list missing (list: /Users/someone/.config/alta/privacy-keywords.txt) at ~/x")
check("B21 placeholder carries no local path (/Users/ or ~/)",
      not ok_t and all("/Users/" not in n and "~/" not in n for n in (why_t, note2, note3)))
st_orphan = {"orphan-task": {"status": "review"}}
try:
    ap.eligible({"machine_id": "m1", "roles": ["reviewer"]}, {}, st_orphan, {})
    check("B22 review loop skips a state file missing from the map (no KeyError)", True)
except KeyError:
    check("B22 review loop skips a state file missing from the map (no KeyError)", False)
for n, c in res:
    print(("PASS " if c else "FAIL ") + n)
sys.exit(0 if all(c for _, c in res) else 1)
EOF
py_rc=$?
fi

# ---------------------------------------------------------------- C. --scan-text --engine-paths allowlist
SC="$ROOT/scripts/checks/agent-precommit.sh"
st() { print -r -- "$2" | zsh "$SC" --scan-text $1 c 2>/dev/null; echo $?; }   # $1 = flag (or ""), $2 = text
stc() { print -r -- "$2" | zsh "$SC" --scan-text $1 c 2>&1 >/dev/null; }        # categories printed
layout=$'| Rule file | `~/.openclaw/workspace/memory/<file>` | workspace |\n| Data | `~/alta_system/data_collection/<kind>/YYYY/YYYY-MM-DD/` | never in the repo |\nReports in `~/.openclaw/workspace/memory/reviewer-report-<date>.md`.\nNever modify `MEMORY.md`, `USER.md`; data in `data_collection/`.\nNever touch `rmapi`, `wacli`; rmapi/plaud/wacli stores.\nHome form: {{OWNER_HOME}}/.openclaw/workspace/memory/YYYY-MM-DD.md'
# Large input (card c909c9ad): grep -q on a pipe exited early and the SIGPIPE made the verdict nondeterministic.
big="$(head -c 400000 /dev/zero | tr '\0' x)"$'\n'"sk-""ant-abcdefghijklmnopqrstuv"
for i in 1 2 3; do expect 1 "$(st "" "$big")" "C0 large input: a secret after 400 KB is always found (run $i)"; done
# Secret patterns (salvaged from Engine kuro/2026-11-26-host-checks): sk- is anchored, JWTs and sk-proj- keys caught.
sk="sk"; dash="-"
expect 0 "$(st "" "task${dash}abcdefghijklmnopqrstuvwxyz0123456789ABCD and desk${dash}abcdefghijklmnopqrstuvwxyz0123456789")" "C0 task-/desk- words are not sk- keys"
expect 1 "$(st "" "key ${sk}${dash}proj${dash}abcdefghijklmnopqrstuvwxyz012345")" "C0 hyphenated sk-proj- key is a secret"
expect 1 "$(st "" "token eyJ""hbGciOiJIUzI1NiIsInR5cCI6.eyJ""zdWIiOiIxMjM0NTY3ODkwIiwibmFt.sig")" "C0 a JWT is a secret"
expect 1 "$(st "" "$layout")" "C1 without --engine-paths the layout text is still an instance path (default unchanged)"
expect 0 "$(st --engine-paths "$layout")" "C2 --engine-paths: documented layout paths pass"
for v in '~/.openclaw/workspace/memory/2026-11-27.md' '~/.openclaw/workspace/memory/profile-health.md' \
         '~/alta_system/data_collection/journal/2026/' 'data_collection/health/2026-11-27/' '~/.wacli/store.db' \
         '/Users/someone/.wacli' '~/.openclaw/workspace-spirit-guide/journal/2026-11-27-ceremony.md' \
         '~/.openclaw/workspace/journal/' 'see /transcripts/ here' 'network-digest output' \
         '~/.openclaw/workspace/memory/USER.md.bak'; do
  [[ "$(stc --engine-paths "$layout $v")" == *"instance path"* ]] && ok "C3 still flagged: $v" || bad "C3 owner/instance value passed the allowlist: $v"
done
# Personal-agent journal paths are never layout (Reviewer send-back on 7ccdd156): this exact file must stay flagged.
for v in '~/.openclaw/workspace-spirit-guide/journal/ALTA-LIFECYCLE-MODEL.md' \
         '{{OWNER_HOME}}/.openclaw/workspace-spirit-guide/journal/ALTA-LIFECYCLE-MODEL.md'; do
  [[ "$(stc --engine-paths "$layout $v")" == *"instance path"* ]] && ok "C3 journal path still flagged: $v" || bad "C3 journal path passed the allowlist: $v"
done
expect 1 "$(st --engine-paths "$layout"$'\nmail fake.person@example.org')" "C4 --engine-paths: an e-mail is still refused"
expect 1 "$(st --engine-paths "$layout zebrafakeword")" "C5 --engine-paths: a keyword is still refused"
expect 1 "$(st --engine-paths "data_collection/ zebrafakeword in ~/.openclaw/workspace/memory/zebrafakeword.md")" "C6 a keyword inside an allowlisted-looking path is still refused"
[[ "$(stc --engine-paths "$layout data_collection/journal/")" == *"instance path"* ]] && ok "C7 one real path among allowlisted ones is flagged" || bad "C7 real path hidden by allowlisted neighbours"
cd /
echo "guard-selftest: shell checks $pass passed, $failn failed; python checks rc=$py_rc"
(( failn == 0 && py_rc == 0 ))
