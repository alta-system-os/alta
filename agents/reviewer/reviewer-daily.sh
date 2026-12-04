#!/bin/zsh
# reviewer-daily.sh [check] [--weekly] [--since <git-date>] [--date YYYY-MM-DD] [--no-refresh] [--no-state] : collect the day's system changes for the Reviewer (core) review into ~/.local/share/reviewer/<date>/input.md.
#
# Deterministic and read-only, except: it refreshes the repo mirrors (scripts/sync/sync-skills.sh, scripts/sync/export-automations.sh)
# and commits that refresh ("Refresh skills mirror ...", trailer "Agent: reviewer"), and it records its own last-run marker in ~/.local/share/reviewer/last-run.
#   --weekly      add the data-retention section (largest dirs, old large files, unreferenced state dirs, backups, assets without SOURCE.md)
#   --since D     git range start (git date, e.g. "7 days ago"); default: last run's commit, else "24 hours ago"
#   --date D      report date (default: today, local time)
#   --no-refresh  only check the mirrors (no sync/export, no commit)
#   --no-state    do not update the last-run marker (dry runs)
#   check         read-only module check: charters and the Engine template of the Reviewer exist and parse, merge argPattern
#                 node test, TIP-MOVED selftest, reviewer-fresh.sh selftest (OK/FAIL lines)
#   selftest      TIP-MOVED detection, ledger_report (real writer lines) and bin_report (linked_rel) on fixtures in a
#                 temp dir (OK/FAIL lines; touches nothing else)
# Prints: REFRESHED/NO_REFRESH/COMMIT_FAILED lines, then "INPUT <path>". Exit 0 unless the input file cannot be written.
# Merge gate queue: per queued branch, TIP-OK / TIP-MOVED / NO-REVIEW-SHA comparing the branch tip with the head SHA of
# the latest "REVIEW branch <b> (<sha>" line in architect/inbox/questions.md (cards are not read: their notes have no
# fixed SHA field). TIP-MOVED = the branch moved after the review request: send the card back (REVIEWER.md section 2).
set -uo pipefail
export PATH="$HOME/.local/bin:$HOME/.openclaw/bin:$HOME/.bun/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"
ENGINE="${0:A:h:h:h}"   # this code and the scripts it runs
# Owner OS repo: ALTA_OS_REPO, then ~/.config/alta/system.toml os_repo, then this checkout (lib/alta_owner.py).
_res=$(/usr/bin/python3 -I "${0:A:h:h:h}/lib/alta_owner.py" "${0:A:h:h:h}") || exit 2
OS_REPO=${${(f)_res}[1]#os_repo$'\t'}
REPO="$OS_REPO"; export ALTA_OS_REPO="$OS_REPO"   # owner content and git history; children resolve the same repo
# Resolve owner records and the addendum through the shared R-059 runtime/legacy layout.
_records=$(/usr/bin/python3 -I - "$ENGINE/lib" "$REPO" <<'PY_OWNER_RECORDS'
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, sys.argv[1])
from alta_owner import records_path

repo = sys.argv[2]
for parts in ((), ("owner.md",)):
    print(os.path.relpath(records_path(repo, *parts), repo))
PY_OWNER_RECORDS
) || exit 2
REC=${${(f)_records}[1]}
OWNERMD=${${(f)_records}[2]}
OS_NAME=$(git -C "$REPO" rev-parse --path-format=absolute --git-common-dir 2>/dev/null); OS_NAME=${${OS_NAME:h}:t}; [[ -n "$OS_NAME" && "$OS_NAME" != . ]] || OS_NAME=${REPO:t}
STATE="$HOME/.local/share/reviewer"
KB="$HOME/alta_system/knowledge_base/06-deployment"
WS="$HOME/.openclaw/workspace"
WEEKLY=0 REFRESH=1 SAVE=1 SINCE="" DATE=""

# tip_report <inbox-file> <branch>... (cwd = the repo): one line per branch, tip vs the SHA of its latest REVIEW line.
tip_report() {
  local inbox=$1 b rev tip full n; shift
  for b in "$@"; do
    tip=$(git rev-parse -q --verify "refs/heads/$b^{commit}" 2>/dev/null) || { echo "NO-BRANCH $b"; continue; }
    rev=$( { grep -F "REVIEW branch $b " "$inbox" 2>/dev/null || true; } \
      | sed -nE "s#.*REVIEW branch $b \\((commit |head )?([0-9a-f]{7,40})([^0-9a-f].*)?\$#\\2#p" | tail -1)
    if [ -z "$rev" ]; then echo "NO-REVIEW-SHA $b tip=${tip[1,12]} (no REVIEW inbox line: take the head SHA from the card)"; continue; fi
    full=$(git rev-parse -q --verify "$rev^{commit}" 2>/dev/null)
    if [ "$full" = "$tip" ]; then echo "TIP-OK $b reviewed=$rev tip=${tip[1,12]}"
    elif [ -n "$full" ] && git merge-base --is-ancestor "$full" "$tip" 2>/dev/null; then
      n=$(git rev-list --count "$full..$tip"); echo "TIP-MOVED $b reviewed=$rev tip=${tip[1,12]} (+$n commits after the review request: send the card back)"
    else echo "TIP-MOVED $b reviewed=$rev tip=${tip[1,12]} (reviewed SHA $([ -n "$full" ] && echo 'not an ancestor of the tip: history rewritten' || echo 'unknown in this repo'): send the card back)"; fi
  done
}

# ledger_report <life-dir> <state-runs.jsonl>: action ledgers, last 24 h, counted per kind/status, then the last 10.
# Writers (normalised here, any key set): the Water agent and the Memory agent write verb/marker (ts, ts_s), the Operator writes
# action/target/result (ts_s). A line with neither verb nor action shows as "?" so a new writer format stays visible.
ledger_report() {
  /usr/bin/python3 -I -c 'import json,sys,time,glob,os,collections,datetime
now=float(os.environ.get("RD_NOW") or time.time()); cut=now-86400
files=sorted(glob.glob(os.path.join(sys.argv[1],"*","actions.jsonl")))+[p for p in sys.argv[2:] if os.path.isfile(p)]
if not files: print("NONE no action ledger yet")
def ts(r):
    t=r.get("ts_s")
    if isinstance(t,(int,float)): return float(t)
    t=r.get("ts") or r.get("at")
    if isinstance(t,(int,float)): return float(t)
    if isinstance(t,str):
        for v,fmt in ((t,"%Y-%m-%dT%H:%M:%S%z"),(t[:19],"%Y-%m-%dT%H:%M:%S")):
            try: return datetime.datetime.strptime(v,fmt).timestamp()
            except ValueError: pass
    return 0.0
def kind(r): return r.get("verb") or r.get("action") or "?"
def status(r): return r.get("marker") or r.get("result") or "?"
SHOW=("verb","action","marker","result","target","dry","warnings","reason","counts")
for f in files:
    rows=[]
    for ln in open(f, errors="replace"):
        try: r=json.loads(ln)
        except ValueError: continue
        if isinstance(r,dict) and ts(r)>=cut: rows.append(r)
    c=collections.Counter((kind(r),status(r)) for r in rows)
    print(f.replace(os.path.expanduser("~"),"~"), len(rows), "in 24 h:", ", ".join(f"{a}/{b}={n}" for (a,b),n in sorted(c.items(), key=str)) or "-")
    for r in rows[-10:]:
        d={"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(ts(r)))}
        d.update({k:r[k] for k in SHOW if k in r})
        print("  ", json.dumps(d, ensure_ascii=False, sort_keys=False)[:400])' "$@" 2>&1
  return 0
}

# bin_report <bin-dir> <root>...: one line per <bin-dir> entry that is not a valid repo link. A symlink into one of the
# roots (owner repo, Engine checkout, runtime checkout) is valid when lib/alta_owner.linked_rel accepts the target
# (agents/<id>/<f>, scripts/<folder>/<f>, tools/<module>/<f>, views/<f>, executable); otherwise REPO_LINK_INVALID.
bin_report() {
  local bin=$1; shift
  /usr/bin/python3 -I -c 'import os,sys,time
sys.path.insert(0, sys.argv[1]); from alta_owner import linked_rel
bindir=sys.argv[2]; roots=[]
for r in sys.argv[3:]:
    r=os.path.realpath(r)
    if r not in roots: roots.append(r)
THIRD={"claude","rmapi","wacli"}
for n in sorted(os.listdir(bindir)) if os.path.isdir(bindir) else []:
    f=os.path.join(bindir,n); islink=os.path.islink(f); tgt=os.path.realpath(f)
    if islink:
        hit=[r for r in roots if tgt.startswith(r+os.sep)]
        if hit:
            rel=os.path.relpath(tgt,hit[0])
            if linked_rel(rel,hit[0]): continue
            why="missing" if not os.path.exists(tgt) else "not a linked script per alta_owner.linked_rel"
            print(f"REPO_LINK_INVALID {n} -> {rel} ({why})"); continue
    st=os.lstat(f); day=time.strftime("%Y-%m-%d", time.localtime(st.st_mtime))
    if n in THIRD: print("THIRD_PARTY", n)
    elif ".bak" in n: print(f"BACKUP {n} ({st.st_size} bytes, {day})")
    elif n=="__pycache__": print(f"CACHE {n}/")
    elif islink: print("FOREIGN_LINK" if os.path.exists(tgt) else "DANGLING_LINK", n, "->", os.readlink(f))
    else: print(f"UNTRACKED {n} ({day})")' "$ENGINE/lib" "$bin" "$@" 2>&1
  return 0
}

if [ "${1:-}" = selftest ]; then   # throwaway repo in a temp dir; nothing else is touched
  # Called from a git hook (pre-commit -> alta-os-check -> check), git exports GIT_DIR, GIT_INDEX_FILE, GIT_WORK_TREE...
  # Unset every repo-local git variable, or the "throwaway" git commands below write into the caller's repo.
  unset $(git rev-parse --local-env-vars 2>/dev/null) GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_OBJECT_DIRECTORY \
        GIT_ALTERNATE_OBJECT_DIRECTORIES GIT_COMMON_DIR GIT_PREFIX GIT_NAMESPACE GIT_CEILING_DIRECTORIES 2>/dev/null
  export GIT_CEILING_DIRECTORIES="${TMPDIR:-/tmp}"
  T=$(mktemp -d) || exit 2; rc=0
  case "$T" in "${TMPDIR:-/tmp}"*|/tmp/*|/var/folders/*) ;; *) echo "FAIL selftest temp dir outside TMPDIR: $T"; exit 1;; esac
  ( cd "$T" && git init -q -b main && git -c user.name=t -c user.email=t@t commit -q --allow-empty -m base \
    && for b in ok moved none rewritten; do git checkout -q -b "build/2026-11-25-$b" main \
         && git -c user.name=t -c user.email=t@t commit -q --allow-empty -m "$b 1"; done \
    && git checkout -q main ) >/dev/null 2>&1 || { echo "FAIL selftest setup"; rm -rf "$T"; exit 1; }
  cd "$T"
  s() { git rev-parse --short=7 "build/2026-11-25-$1"; }
  { echo "- [ ] x · REVIEW branch build/2026-11-25-ok (0000000, worktree w): old line"
    echo "- [ ] x · REVIEW branch build/2026-11-25-ok (commit $(s ok), worktree w): text"
    echo "- [ ] x · REVIEW branch build/2026-11-25-moved ($(s moved)): text"
    echo "- [ ] x · REVIEW branch build/2026-11-25-rewritten ($(s rewritten)): text"
    echo "- [ ] x · REVIEW branch build/2026-11-25-okish (deadbee): another branch sharing a prefix"; } > inbox.md
  git checkout -q build/2026-11-25-moved && git -c user.name=t -c user.email=t@t commit -q --allow-empty -m "moved 2" \
    && git -c user.name=t -c user.email=t@t commit -q --allow-empty -m "moved 3"
  git checkout -q build/2026-11-25-rewritten && git -c user.name=t -c user.email=t@t commit -q --amend --allow-empty -m "rewritten 1b"
  git checkout -q main
  out=$(tip_report inbox.md build/2026-11-25-ok build/2026-11-25-moved build/2026-11-25-none build/2026-11-25-rewritten build/2026-11-25-gone)
  expect() { if print -r -- "$out" | grep -q -- "$1"; then echo "OK $2"; else echo "FAIL $2 (got: $(print -r -- "$out" | tr '\n' '|'))"; rc=1; fi; }
  expect "^TIP-OK build/2026-11-25-ok reviewed=$(s ok) " "tip == reviewed SHA (latest REVIEW line wins) -> TIP-OK"
  expect "^TIP-MOVED build/2026-11-25-moved .*(+2 commits" "commits after the review -> TIP-MOVED +2"
  expect "^NO-REVIEW-SHA build/2026-11-25-none " "no REVIEW line -> NO-REVIEW-SHA"
  expect "^TIP-MOVED build/2026-11-25-rewritten .*not an ancestor" "amended tip -> TIP-MOVED (history rewritten)"
  expect "^NO-BRANCH build/2026-11-25-gone" "missing branch -> NO-BRANCH"
  # ledger_report: real writer formats (Water agent line copied from its ledger on 2026-11-26, Operator, Memory agent)
  F="$T/fx"; mkdir -p "$F/life/water" "$F/life/operator" "$F/state"
  echo '{"marker": "WARN", "ts": "2026-11-26T00:15:09+0700", "ts_s": 1795626909, "verb": "status", "warnings": ["backup r2: restore-test-never"]}' > "$F/life/water/actions.jsonl"
  echo '{"ts_s": 1795626000, "action": "restart", "target": "gateway", "result": "done"}' > "$F/life/operator/actions.jsonl"
  echo '{"ts_s": 1795500000, "action": "restart", "target": "old", "result": "fail"}' >> "$F/life/operator/actions.jsonl"
  echo '{"counts": {"FAIL": 0, "OK": 27, "WARN": 1}, "dry": false, "marker": "WARN", "ts": "2026-11-26T00:10:00+0700", "verb": "verify"}' > "$F/state/runs.jsonl"
  out=$(RD_NOW=1795626969 ledger_report "$F/life" "$F/state/runs.jsonl")
  expect "water/actions.jsonl 1 in 24 h: status/WARN=1" "Water agent line -> verb/marker counted"
  expect '"verb": "status", "marker": "WARN", "warnings": \["backup r2: restore-test-never"\]' "Water agent entry shows verb, marker, warnings"
  expect "operator/actions.jsonl 1 in 24 h: restart/done=1" "Operator line -> action/result counted, >24 h line dropped"
  expect '"action": "restart", "result": "done", "target": "gateway"' "Operator entry shows action, result, target"
  expect "runs.jsonl 1 in 24 h: verify/WARN=1" "Memory agent line (ts with +0700, no ts_s) -> verb/marker counted"
  if print -r -- "$out" | grep -q 'null'; then echo "FAIL ledger entries print null keys (got: $(print -r -- "$out" | tr '\n' '|'))"; rc=1
  else echo "OK no null keys in ledger entries"; fi
  # bin_report: links classified with lib/alta_owner.linked_rel, not a folder list
  mkdir -p "$F/repo/tools/briefing/pkg" "$F/repo/scripts/journal-title" "$F/repo/agents/x" "$F/repo/views" "$F/bin" "$F/elsewhere"
  for p in tools/briefing/brief.sh scripts/journal-title/jt.sh agents/x/x-act views/v.py tools/briefing/pkg/helper.py; do
    print '#!/bin/sh' > "$F/repo/$p"; chmod +x "$F/repo/$p"; done
  : > "$F/repo/tools/briefing/module.toml"; print '#!/bin/sh' > "$F/elsewhere/e.sh"; chmod +x "$F/elsewhere/e.sh"
  for p in tools/briefing/brief.sh scripts/journal-title/jt.sh agents/x/x-act views/v.py; do ln -s "$F/repo/$p" "$F/bin/${p:t}"; done
  ln -s "$F/repo/tools/briefing/module.toml" "$F/bin/module.toml"; ln -s "$F/repo/tools/briefing/pkg/helper.py" "$F/bin/helper.py"
  ln -s "$F/repo/tools/briefing/gone.sh" "$F/bin/gone.sh"; ln -s "$F/elsewhere/e.sh" "$F/bin/e.sh"; ln -s "$F/elsewhere/nope" "$F/bin/nope"
  print x > "$F/bin/loose.sh"; print x > "$F/bin/a.bak"; ln -s "$F/elsewhere/e.sh" "$F/bin/claude"
  out=$(bin_report "$F/bin" "$F/repo" "$F/repo")
  if print -r -- "$out" | grep -qE ' (brief\.sh|jt\.sh|x-act|v\.py)( |$)'; then echo "FAIL linked scripts in tools/, scripts/, agents/, views/ reported (got: $(print -r -- "$out" | tr '\n' '|'))"; rc=1
  else echo "OK links into tools/<m>/, scripts/<f>/, agents/<id>/, views/ are valid (linked_rel)"; fi
  expect "^REPO_LINK_INVALID module.toml -> tools/briefing/module.toml (not a linked script" "non-executable repo file -> REPO_LINK_INVALID"
  expect "^REPO_LINK_INVALID helper.py -> tools/briefing/pkg/helper.py (not a linked script" "helper package file -> REPO_LINK_INVALID"
  expect "^REPO_LINK_INVALID gone.sh -> tools/briefing/gone.sh (missing)" "missing repo target -> REPO_LINK_INVALID (missing)"
  expect "^FOREIGN_LINK e.sh -> " "link outside the roots -> FOREIGN_LINK"
  expect "^DANGLING_LINK nope -> " "dangling link outside the roots -> DANGLING_LINK"
  expect "^UNTRACKED loose.sh " "plain file -> UNTRACKED"
  expect "^BACKUP a.bak " "backup file -> BACKUP"
  expect "^THIRD_PARTY claude" "known third party -> THIRD_PARTY"
  cd / && rm -rf "$T"
  exit $rc
fi

if [ "${1:-}" = check ]; then   # read-only; paths relative to this script's repo (runtime checkout or a worktree)
  rc=0
  # regression (2026-11-25): the selftest must not write into a repo named by inherited GIT_* variables (git hooks)
  D=$(mktemp -d) && ( unset $(git rev-parse --local-env-vars 2>/dev/null); git init -q "$D/decoy" \
     && git -C "$D/decoy" -c user.name=d -c user.email=d@d commit -q --allow-empty -m decoy ) >/dev/null 2>&1
  dbefore=$(cd / && env -u GIT_DIR -u GIT_INDEX_FILE -u GIT_WORK_TREE git -C "$D/decoy" for-each-ref --format='%(refname)%(objectname)' | tr -d '\n')
  GIT_DIR="$D/decoy/.git" GIT_INDEX_FILE="$D/decoy/.git/index" GIT_WORK_TREE="$D/decoy" "$0" selftest >/dev/null 2>&1
  dafter=$(cd / && env -u GIT_DIR -u GIT_INDEX_FILE -u GIT_WORK_TREE git -C "$D/decoy" for-each-ref --format='%(refname)%(objectname)' | tr -d '\n')
  if [ -n "$dbefore" ] && [ "$dbefore" = "$dafter" ]; then echo "OK selftest isolated from inherited GIT_* variables"
  else echo "FAIL selftest wrote into the repo named by GIT_DIR (hook context)"; rc=1; fi
  rm -rf "$D"
  for f in agents/reviewer/REVIEWER.md agents/architect/ARCHITECT.md $REC/rules-registry.md $OWNERMD \
           agents/reviewer/AGENTS.md agents/reviewer/SOUL.md agents/reviewer/IDENTITY.md; do
    case "$f" in $REC/rules-registry.md|$OWNERMD) b="$REPO" ;; *) b="$ENGINE" ;; esac   # owner records vs Engine files (charters included)
    if [ -s "$b/$f" ]; then echo "OK $f"; else echo "FAIL $f missing or empty"; rc=1; fi
  done
  if out=$(/usr/bin/env python3 -I -c 'import sys,tomllib
d=tomllib.load(open(sys.argv[1],"rb"))
assert d.get("id")=="reviewer" and d.get("display_name")=="Reviewer (core)", "id/display_name"
assert d.get("manifest_module")=="agent-reviewer", "manifest_module"
t=d.get("tools") or {}
assert t.get("exec",{}).get("mode")=="allowlist", "exec mode"
assert not {"write","edit","apply_patch"} & set(t.get("allow") or []), "write/edit/apply_patch must not be allowed"
assert {"write","edit","apply_patch"} <= set(t.get("deny") or []), "write/edit/apply_patch must be denied"
assert any(str(e.get("pattern","")).endswith("/reviewer-act") for e in t["exec"].get("allow") or []), "reviewer-act not on the exec allowlist"
print(len(d["tools"]["exec"].get("allow") or []))' "$ENGINE/agents/reviewer/agent.toml" 2>&1); then
    echo "OK agents/reviewer/agent.toml parses ($out exec allowlist entries)"
  else echo "FAIL agents/reviewer/agent.toml: $(print -r -- "$out" | tail -1)"; rc=1; fi
  if ! command -v node >/dev/null 2>&1; then echo "WARN node not found: merge argPattern test not run"
  elif out=$(node --test "$ENGINE/agents/reviewer/tests/merge-argpattern.test.mjs" 2>&1); then
    echo "OK merge argPattern (SHA target, fixed message, Agent trailer): $(print -r -- "$out" | grep -E '^ℹ (pass|fail) ' | tr '\n' ' ')"
  else echo "FAIL merge argPattern test: $(print -r -- "$out" | grep -E '^(not ok|✖)' | head -3 | tr '\n' ' ')"; rc=1; fi
  if out=$(zsh "${0:A}" selftest 2>&1); then echo "OK selftest: TIP-MOVED, ledger keys, bin links ($(print -r -- "$out" | grep -c '^OK') cases)"
  else echo "FAIL selftest: $(print -r -- "$out" | grep -v '^OK' | head -3 | tr '\n' ' ')"; rc=1; fi
  if out=$(zsh "$ENGINE/agents/reviewer/reviewer-fresh.sh" selftest 2>&1); then echo "OK reviewer-fresh: $(print -r -- "$out" | tail -1)"
  else echo "FAIL reviewer-fresh selftest: $(print -r -- "$out" | grep '^FAIL' | head -3 | tr '\n' ' ')"; rc=1; fi
  exit $rc
fi
while [ $# -gt 0 ]; do
  case "$1" in
    --weekly) WEEKLY=1 ;;
    --since) SINCE="$2"; shift ;;
    --date) DATE="$2"; shift ;;
    --no-refresh) REFRESH=0 ;;
    --no-state) SAVE=0 ;;
    -h|--help) sed -n '2,18p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac; shift
done
[ -n "$DATE" ] || DATE=$(date +%F)
OUTDIR="$STATE/$DATE"; mkdir -p "$OUTDIR" || exit 1
OUT="$OUTDIR/input.md"; : > "$OUT" || exit 1
cd "$REPO" || exit 1

w() { print -r -- "$*" >> "$OUT"; }
block() { w '```'; cat >> "$OUT"; w '```'; w ""; }   # stdin -> fenced block
count() { [ -f "$2" ] || { echo 0; return 0; }; grep -c -- "$1" "$2"; return 0; }   # count <regex> <file>, 0 when missing
count_open() { count '^- \[ \]' "$1"; }

LAST_SHA="" LAST_AT=""
if [ -f "$STATE/last-run" ]; then
  LAST_SHA=$(sed -n 's/^sha=//p' "$STATE/last-run"); LAST_AT=$(sed -n 's/^at=//p' "$STATE/last-run")
fi

w "# Reviewer input $DATE"
w ""
w "Generated $(date '+%F %H:%M %Z') by agents/reviewer/reviewer-daily.sh$([ $WEEKLY = 1 ] && echo ' --weekly'). Repo: $REPO. Last run: ${LAST_AT:-never}${LAST_SHA:+ (commit ${LAST_SHA[1,8]})}."
w ""

# ---- 1. Mirrors: drift before refresh (= skills and automations changed since the last export), then refresh + commit
SK_CHECK=$(zsh "$ENGINE/scripts/sync/sync-skills.sh" --check 2>&1); SK_RC=$?
AU_CHECK=$(zsh "$ENGINE/scripts/sync/export-automations.sh" --check 2>&1); AU_RC=$?
w "## 1. Skills and automations changed since the last mirror refresh"
w ""
w "Skills (live workshop skills vs skills/ mirror):"
print -r -- "$SK_CHECK" | block
w "Automations (Gateway vs automations/ export):"
print -r -- "$AU_CHECK" | block
if [ $REFRESH = 1 ] && { [ $SK_RC != 0 ] || [ $AU_RC != 0 ]; }; then
  R=""
  [ $SK_RC != 0 ] && R+=$(zsh "$ENGINE/scripts/sync/sync-skills.sh" 2>&1)$'\n'
  [ $AU_RC != 0 ] && R+=$(zsh "$ENGINE/scripts/sync/export-automations.sh" 2>&1)$'\n'
  git add -A -- skills automations
  if git diff --cached --quiet -- skills automations; then
    MSG="REFRESHED (no content change after sync)"
  else
    STAT=$(git diff --cached --stat -- skills automations | tail -1)
    if CO=$(git commit -q -m "Refresh skills mirror and automations export" -m "Agent: reviewer" -- skills automations 2>&1); then
      MSG="REFRESHED committed $(git rev-parse --short HEAD): $STAT"
    else
      MSG="COMMIT_FAILED mirror refresh not committed: $(print -r -- "$CO" | tail -3 | tr '\n' ' ')"
    fi
  fi
  print -r -- "$MSG"; w "Refresh: $MSG"; print -r -- "$R" | block
else
  MSG=$([ $REFRESH = 1 ] && echo "NO_REFRESH mirrors already up to date" || echo "NO_REFRESH --no-refresh given")
  print -r -- "$MSG"; w "Refresh: $MSG"; w ""
fi

# ---- 2. Repo changes since the last run
if [ -n "$SINCE" ]; then RANGE_DESC="since $SINCE"; LOGARGS=(--since="$SINCE")
elif [ -n "$LAST_SHA" ] && git merge-base --is-ancestor "$LAST_SHA" HEAD 2>/dev/null; then RANGE_DESC="$LAST_SHA..HEAD"; LOGARGS=("$LAST_SHA..HEAD")
else RANGE_DESC="since 24 hours ago (no usable last run)"; LOGARGS=(--since="24 hours ago"); fi
w "## 2. $OS_NAME commits ($RANGE_DESC)"
w ""
git log --no-merges --date=format:'%F %H:%M' --pretty='format:%h %ad %an  %s' --stat=120 "${LOGARGS[@]}" 2>&1 | block
w "Diff of MANIFEST.yaml, ARCHITECTURE.md, AGENTS.md, architect/, memory-config/ in that range (interfaces and rules):"
FIRST=$(git log --reverse --format=%H "${LOGARGS[@]}" 2>/dev/null | head -1)
if [ -n "$FIRST" ]; then
  BASE=$(git rev-parse -q --verify "$FIRST^" 2>/dev/null || git hash-object -t tree /dev/null)
  git diff "$BASE" HEAD -- MANIFEST.yaml ARCHITECTURE.md AGENTS.md architect memory-config 2>&1 | head -250 | block
else w "(no commits in range)"; w ""; fi
w "Changes to state/collections.toml in that range (privacy classes are enforced by this file, not by code; REVIEWER.md daily item 10):"
if [ -n "$FIRST" ]; then git diff "$BASE" HEAD -- state/collections.toml 2>&1 | head -200 | block
else w "(no commits in range)"; w ""; fi
w "Uncommitted changes in the repo working tree:"
{ git status --porcelain=v1; true; } | block
w "Merge gate queue: typed branches not merged into main (REVIEWER.md section 2; the card holds the design intent):"
{ git branch --no-merged main --list 'build/*' 'maint/*' 'fix/*' 'docs/*' 'chore/*' 'dissolve/*' 'arch/*' 'mirror/*' 'fleet/*' 'architect/*' \
    --format='%(refname:short) %(committerdate:short) %(authorname)  %(subject)'; true; } | block
# Gate check 1 (REVIEWER.md section 2): Agent trailers on commits after the flip commit recorded in the owner addendum architect/owner.md.
FLIP=$(sed -n 's/.*\*\*Flip commit: `\([0-9a-f]\{7,40\}\)`\*\*.*/\1/p' $OWNERMD 2>/dev/null | head -1)
FLIP_AT=""; [ -n "$FLIP" ] && FLIP_AT=$(git show -s --format=%ct "$FLIP" 2>/dev/null)
if [ -n "$FLIP_AT" ]; then w "Agent trailers per queued branch (commits in main..branch committed after flip ${FLIP[1,8]}; first word of the trailer; a claim, not proof):"
else w "Agent trailers per queued branch (flip commit not recorded in $OWNERMD yet: all commits in main..branch counted, informational only):"; fi
{ for b in $(git branch --no-merged main --list 'build/*' 'maint/*' 'fix/*' 'docs/*' 'chore/*' 'dissolve/*' 'arch/*' 'mirror/*' 'fleet/*' 'architect/*' --format='%(refname:short)'); do
    git log --format='%ct%x09%(trailers:key=Agent,valueonly,separator=%x2C)' "main..$b" 2>/dev/null \
      | awk -F '\t' -v b="$b" -v flip="${FLIP_AT:-0}" '
          $1 > flip { n++; split($2, w, /[ ,]/); a = w[1]; if (a == "") miss++; else { seen[a]++; if (a == "reviewer") self++ } }
          END { s = ""; for (k in seen) s = s (s == "" ? "" : ",") k ":" seen[k]
                printf "%s commits=%d missing_trailer=%d agents=%s%s\n", b, n, miss, (s == "" ? "-" : s), (self ? " SELF=" self : "") }'
  done; true; } | block
w "Tip vs reviewed SHA per queued branch (source: the latest 'REVIEW branch <b> (<sha>' line in $REC/inbox/questions.md; Workboard cards are not read, so NO-REVIEW-SHA means: compare the tip with the head SHA on the card). TIP-MOVED = send the card back (REVIEWER.md section 2):"
{ tip_report $REC/inbox/questions.md $(git branch --no-merged main --list 'build/*' 'maint/*' 'fix/*' 'docs/*' 'chore/*' 'dissolve/*' 'arch/*' 'mirror/*' 'fleet/*' 'architect/*' --format='%(refname:short)'); true; } | block
w "Workboard cards in review for more than 24 h (task-dispatch.py review-stale; R-054: hand off, merge or send back):"
{ /usr/bin/python3 -I "$ENGINE/scripts/run/task-dispatch.py" review-stale --hours 24 2>&1; true; } | block

# ---- 3. Health
w "## 3. alta-os-check --live"
w ""
"$ENGINE/scripts/checks/alta-os-check" --live 2>&1 | tail -80 | block
w "DEPENDENCIES.md vs a fresh depmap:"
if diff -q <(/usr/bin/python3 -I "$ENGINE/scripts/checks/depmap.py" 2>&1) DEPENDENCIES.md >/dev/null; then w "OK up to date"; w ""
else diff <(/usr/bin/python3 -I "$ENGINE/scripts/checks/depmap.py" 2>&1) DEPENDENCIES.md | head -60 | block; fi

# ---- 4. Inventory
w "## 4. New components on the machine (alta-inventory.sh)"
w ""
INV=$(~/.local/bin/alta-inventory.sh 2>&1)
print -r -- "${INV:-(nothing new or gone)}" | block

# ---- 5. ~/.local/bin entries not in the repo
w "## 5. ~/.local/bin entries that are not repo symlinks"
w ""
MAIN_CO=$(git -C "$REPO" rev-parse --path-format=absolute --git-common-dir 2>/dev/null); MAIN_CO=${MAIN_CO:h}
bin_report ~/.local/bin "$REPO" "$ENGINE" ${MAIN_CO:+"$MAIN_CO"} | block

# ---- 6. Script copies outside the repo
w "## 6. Script copies outside the repo"
w ""
w "Knowledge base $KB/scripts vs the repo copies (agents/, scripts/, tools/, views/; SAME / DIFF / ONLY_KB):"
{
  for f in "$KB"/scripts/*(N); do
    n=${f:t}; b=$n; [ "$n" = inventory.sh ] && b=alta-inventory.sh
    if [ -d "$f" ]; then echo "DIR $n/"
    elif src=(agents/*/$b(N.) scripts/*/$b(N.) tools/*/$b(N.) views/$b(N.)) && (( ${#src} )); then
      cmp -s "$f" "$src[1]" && echo "SAME $n" || echo "DIFF $n (kb $(stat -f '%Sm' -t '%F %H:%M' "$f"), repo $(git log -1 --format=%cd --date=format:'%F %H:%M' -- "$src[1]"))"
    else echo "ONLY_KB $n"; fi
  done
  true
} | block
w "Workspace $WS/scripts:"
{ ls -l "$WS/scripts" 2>/dev/null | tail -n +2; true; } | block

# ---- 7. Rule sources changed since the last run
w "## 7. Rule sources"
w ""
w "memory-config/ copies vs live workspace files (SAME / DIFF):"
{
  for f in memory-config/*(N); do
    n=${f:t}; live="$WS/memory/$n"
    [ -f "$live" ] || { echo "NO_LIVE $n"; continue; }
    cmp -s "$f" "$live" && echo "SAME $n" || echo "DIFF $n (live modified $(stat -f '%Sm' -t '%F %H:%M' "$live"))"
  done
  true
} | block
REF="$STATE/last-run"; [ -f "$REF" ] || REF=""
w "Rule-bearing files modified since the last run (workspace AGENTS.md, rules files, workshop skills):"
{
  if [ -n "$REF" ]; then
    find "$WS/AGENTS.md" "$WS/memory" "$HOME/.openclaw/agents/main/agent/workshop-skills" -maxdepth 2 -newer "$REF" \
      \( -name 'AGENTS.md' -o -name '*rules*.md' -o -name 'SKILL.md' -o -name '*watchlist*.md' \) -not -path '*/.archive/*' 2>/dev/null
  else
    find "$WS/AGENTS.md" "$WS/memory" "$HOME/.openclaw/agents/main/agent/workshop-skills" -maxdepth 2 -mtime -1 \
      \( -name 'AGENTS.md' -o -name '*rules*.md' -o -name 'SKILL.md' -o -name '*watchlist*.md' \) -not -path '*/.archive/*' 2>/dev/null
  fi
  true
} | sed "s|$HOME|~|" | block
w "Rules registry: $(count '^## R-' $REC/rules-registry.md) entries."
w ""

# ---- 8. Inbox
w "## 8. Inbox"
w ""
w "- Open questions: $(count_open $REC/inbox/questions.md) ($REC/inbox/questions.md)"
w "- Open ideas: $(count_open $REC/inbox/ideas.md) ($REC/inbox/ideas.md)"
w ""
w "Items added since the last run:"
{
  for f in $REC/inbox/questions.md $REC/inbox/ideas.md; do
    if [ -n "$LAST_SHA" ] && git cat-file -e "$LAST_SHA:$f" 2>/dev/null; then
      diff <(git show "$LAST_SHA:$f") "$f" | sed -n 's/^> //p' | sed "s|^|${f:t:r}: |"
    else grep '^- \[ \]' "$f" 2>/dev/null | sed "s|^|${f:t:r}: |"; fi
  done
  true
} | block

# ---- 9. Reserve (Water): pulse freshness, escalation budget, action ledgers (R-043: Metal is Water's mother)
LIFE="$HOME/.local/share/lifecycle"
w "## 9. Reserve: pulse_fresh, escalation budget, action ledgers"
w ""
w "pulse.py check (pulse_fresh, gateway_watch):"
{ python3 -I "$ENGINE/scripts/run/pulse.py" check 2>&1; echo "exit $?"; } | block
w "status.json escalation (target, budget):"
{ python3 -I -c 'import json,sys
try: e=(json.load(open(sys.argv[1])).get("escalation") or {})
except Exception as x: print("NO_STATUS", type(x).__name__); raise SystemExit(0)
print("target", e.get("target")); print("budget", json.dumps(e.get("budget") or {}, sort_keys=True))' "$LIFE/status.json" 2>&1; true; } | block
w "Action ledgers (~/.local/share/lifecycle/*/actions.jsonl, ~/.local/share/alta-state/runs.jsonl), entries in the last 24 h per verb|action / marker|result, then the last 10:"
ledger_report "$LIFE" "$HOME/.local/share/alta-state/runs.jsonl" | block
CFG="${ALTA_LIFECYCLE_CONFIG:-$HOME/.config/alta/lifecycle.json}"
if [ -f "$CFG" ]; then w "Budget config ${CFG/$HOME/~}: modified $(stat -f '%Sm' -t '%F %H:%M' "$CFG") (values not copied here; compare with git-tracked defaults when it changed today)."
else w "Budget config ${CFG/$HOME/~}: absent (code defaults apply)."; fi
w ""

# ---- 10. Weekly: data retention (facts only; the Reviewer proposes, the owner decides)
if [ $WEEKLY = 1 ]; then
  w "## 10. Data retention (weekly, propose only)"
  w ""
  for root in "$HOME/alta_system/data_collection" "$HOME/.local/share" "$REPO"; do
    w "Largest directories in ${root/$HOME/~} (depth 2, KB):"
    { du -d 2 -k "$root" 2>/dev/null | sort -rn | head -15 | sed "s|$HOME|~|"; true; } | block
  done
  w "Files over 100 MB not modified for 30+ days (hard links to the same inode shown once, with their link count):"
  { find "$HOME/alta_system/data_collection" "$HOME/.local/share" -type f -size +100M -mtime +30 -exec stat -f '%z %i %l %Sm %N' -t '%F' {} + 2>/dev/null \
      | sort -rn | awk '!seen[$2]++ {n=$0; for(i=1;i<=4;i++) sub(/^[^ ]+ /,"",n); printf "%.0f MB %s links=%s %s\n",$1/1048576,$4,$3,n}' | head -30 | sed "s|$HOME|~|"; true; } | block
  w "~/.local/share directories referenced by nothing in the repo, LaunchAgents or OpenClaw config (orphan candidates):"
  {
    for d in "$HOME"/.local/share/*(N/); do
      n=${d:t}
      if ! grep -rqsF -- ".local/share/$n" agents scripts tools views skills automations MANIFEST.yaml memory-config "$HOME/Library/LaunchAgents" "$HOME/.openclaw/openclaw.json" "$KB/modules" 2>/dev/null; then
        echo "UNREFERENCED ~/.local/share/$n ($(du -sk "$d" 2>/dev/null | cut -f1) KB, modified $(stat -f '%Sm' -t '%F' "$d"))"
      fi
    done
    true
  } | block
  w "Backup files (*.bak*) in ~/.local/bin, the repo and ~/.local/share (depth 3):"
  { find "$HOME/.local/bin" "$REPO" "$HOME/.local/share" -maxdepth 3 -name '*.bak*' -not -path '*/.git/*' -exec stat -f '%z %Sm %N' -t '%F' {} + 2>/dev/null | sed "s|$HOME|~|"; true; } | block
  w "Empty directories in data_collection: $(find "$HOME/alta_system/data_collection" -type d -empty 2>/dev/null | wc -l | tr -d ' ')"
  w ""
  w "Asset directories in ~/.local/share without SOURCE.md (module state dirs from MANIFEST outputs excluded; check the playbook names their source):"
  STATEDIRS=$(/usr/bin/ruby -ryaml -e 'YAML.load_file(ARGV[0])["modules"].each_value{|m| (m["outputs"]||[]).each{|o| puts o}}' MANIFEST.yaml 2>/dev/null | grep -o '\.local/share/[^/ ]*' | sed 's|.*/||' | sort -u)
  { for d in "$HOME"/.local/share/*(N/); do
      n=${d:t}; case "$n" in architect|reviewer|"$OS_NAME") continue ;; esac
      print -r -- "$STATEDIRS" | grep -qx -- "$n" && continue
      [ -f "$d/SOURCE.md" ] || echo "NO_SOURCE ~/.local/share/$n ($(du -sk "$d" 2>/dev/null | cut -f1) KB)"
    done; true; } | block
fi

w "## End"
w "Next: follow $ENGINE/agents/reviewer/REVIEWER.md section 3 and write ~/.openclaw/workspace/memory/reviewer-report-$DATE.md."

if [ $SAVE = 1 ]; then
  printf 'sha=%s\nat=%s\n' "$(git rev-parse HEAD)" "$(date '+%F %H:%M %Z')" > "$STATE/last-run"
fi
echo "INPUT $OUT"
