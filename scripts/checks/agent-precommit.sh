#!/bin/zsh
# agent-precommit.sh: shared privacy guard for personal agent repos (module agent-repos). Fails closed.
# Each repo ~/alta_system/agents/<owner>-<domain>/ has hooks/pre-commit (core.hooksPath=hooks) that execs this script.
# Blocks, without ever printing the matched content (file names only):
#   - instance paths: memory/, journal, records/, transcripts, MEMORY.md, USER.md, media, out/, inbox*.jsonl, *.pdf,
#     audio/video files, plus the repo's own agent.toml [instance] paths (globs);
#   - R-009/R-010/R-012 paths: data_collection/{journal,network,...}, network digest, social collect cache, wacli store;
#   - secrets (same regex as the OS repo pre-commit, plus generic key=value tokens);
#   - private content markers: e-mail addresses, phone numbers, WhatsApp JIDs, Telegram chat ids;
#   - the local private keyword list ~/.config/alta/privacy-keywords.txt (one ERE per line, never committed);
#     missing list = BLOCK. Skipped only when agent.toml has [privacy] personal_content = true (owner opt-in for a
#     private personal repo, R-019); secrets, private markers and instance paths are still blocked. That is the opt-in's
#     only effect: it does not change the push rule below.
# usage: agent-precommit.sh                  (as a git hook: scans the staged changes of the current repo)
#        agent-precommit.sh --scan-tree DIR  (read-only: scans every tracked file of DIR; used by agent-check.sh)
#        agent-precommit.sh --pre-push NAME URL  (as hooks/pre-push, every personal agent repo, opt-in or not: refuses
#          any push to the shared groups alta-system/* and altasystem-ai/* (promotion only, agent-promote + privacy scan
#          + the owner's go) and any URL that is not <group>/<domain> (system.toml group, default <owner>-os; domain =
#          repo dir minus "<owner>-") or the legacy <owner>-system/<repo dir> on an allowed git host (alta-git-host,
#          system.toml allowed_git_hosts, R-035), owner = repo dir prefix = agent.toml owner; R-019)
#        agent-precommit.sh --scan-text [--engine-paths] [LABEL]  (read-only: scans text on stdin for secrets, private
#          markers, instance paths and the keyword list, always applied, no opt-in; prints categories only, never
#          content; exit 1 on a hit or when the list is missing. Used by the alta-protocol content gate, step 1.6)
#          --engine-paths: for Engine files and tool repos that must name the documented Engine layout (alta-engine-stage,
#          people-digest, network-digest). Before the instance-path check only, tokens that are exactly a documented
#          layout path (ENGINE_PATHS below: ~/.openclaw/workspace/memory/<placeholder file>, MEMORY.md, USER.md,
#          [~/alta_system/]data_collection/[<placeholder>/...], the wacli tool name) are masked. Concrete values
#          (dated or named files, a real data kind, a home path, a store path, any personal-agent journal path) are
#          still flagged; secrets, private markers and the keyword list always scan the unmasked text.
#        agent-precommit.sh --help
set -uo pipefail
case "${1:-}" in --help|-h) sed -n 2,30p "$0" | sed 's/^# \{0,1\}//'; exit 0 ;; esac
# Pre-push mode (R-019): every personal agent repo may only push to its owner's private group, never to a shared group.
# Independent of [privacy] personal_content (that opt-in only skips the keyword list). Fails closed.
if [[ "${1:-}" == "--pre-push" ]]; then
  pp_block() { echo "pre-push: BLOCKED $*" >&2; exit 1; }
  url="${3:-}"; [[ -n "$url" ]] || pp_block "no push URL given"
  top=$(git rev-parse --show-toplevel 2>/dev/null) || pp_block "not a git repo"
  name="${top:t}"; owner="${name%%-*}"
  [[ "$name" == *-* && "$owner" =~ '^[a-z0-9]+$' ]] || pp_block "repo dir '$name' is not <owner>-<domain> (R-018)"
  if [[ -f "$top/agent.toml" ]]; then
    towner=$(/usr/bin/env python3 -I -c 'import sys,tomllib
print(tomllib.load(open(sys.argv[1],"rb")).get("owner") or "")' "$top/agent.toml" 2>/dev/null) || pp_block "agent.toml does not parse"
    [[ -z "$towner" || "$towner" == "$owner" ]] || pp_block "agent.toml owner '$towner' != repo dir owner '$owner'"
  fi
  [[ "${url:l}" == *altasystem-ai* || "${url:l}" =~ '(^|[/:])alta-system/' ]] \
    && pp_block "personal repo cannot push to a shared group ($url). Shared group only via promotion (agent-promote, full privacy scan, the owner's go; R-019)"
  githost="${0:A:h:h}/install/alta-git-host"
  [[ -x "$githost" ]] || pp_block "$githost missing (push guard fails closed)"
  # Allowed targets: the owner's private group from system.toml (`group`, written by alta-bootstrap; default
  # <owner>-os) as <group>/<domain>, domain = repo dir minus "<owner>-"; plus the legacy <owner>-system/<repo dir>.
  # The group is trusted only when system.toml's owner is absent or this repo's owner, and never a shared group.
  group=$(/usr/bin/env python3 -I -c 'import os,re,sys,tomllib
p=os.environ.get("ALTA_SYSTEM_TOML") or os.path.expanduser("~/.config/alta/system.toml")
d=tomllib.load(open(p,"rb")) if os.path.exists(p) else {}
o=sys.argv[1]; g=d.get("group")
if d.get("owner") not in (None,o) or g is None: g=o+"-os"
if not isinstance(g,str) or not re.fullmatch(r"[a-z0-9][a-z0-9._-]*[a-z0-9]",g) or g in ("alta-system","altasystem-ai"): sys.exit(3)
print(g)' "$owner" 2>/dev/null) || pp_block "system.toml group missing, malformed or a shared group (push guard fails closed)"
  domain="${name#${owner}-}"
  for target in "${group}/${domain}" "${owner}-system/${name}"; do
    "$githost" match "$url" "$target" 2>/dev/null && exit 0
  done
  pp_block "personal repo may only push to ${group}/${domain} (or legacy ${owner}-system/${name}) on an allowed git host ($("$githost" hosts 2>/dev/null | paste -sd, -)) (got: $url) (R-019, R-035)"
fi
KW="${ALTA_PRIVACY_KEYWORDS:-$HOME/.config/alta/privacy-keywords.txt}"
SECRETS='((^|[^A-Za-z0-9_-])sk-(ant-[A-Za-z0-9_-]{10,}|[A-Za-z0-9]{32,}|[A-Za-z0-9]+-[A-Za-z0-9_-]{20,})|eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,}\.|AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{30,}|xox[abp]-[A-Za-z0-9-]{10,}|AIza[0-9A-Za-z_-]{35}|-----BEGIN [A-Z ]*PRIVATE KEY|[0-9]{8,10}:AA[A-Za-z0-9_-]{33}|(api[_-]?key|secret|token|password)[[:space:]]*[:=][[:space:]]*["'\'']?[A-Za-z0-9_-]{16,})'
# Private markers: e-mail, international phone number, WhatsApp JID, Telegram supergroup id.
MARKERS='([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}|\+[0-9]{2,3}[ .-]?[0-9][0-9 .-]{6,}[0-9]|[0-9]+@(s\.whatsapp\.net|g\.us|lid)|-100[0-9]{10})'
# Instance paths mentioned in free text (text mode only; the commit modes match file names below).
INSTANCE_TEXT='(\.openclaw/workspace[A-Za-z0-9_-]*/(memory|journal|records|media|inbox)|(^|[^A-Za-z0-9_])(MEMORY|USER)\.md|data_collection/|wacli|network-digest|social-cache|/transcripts?/)'
# Documented Engine layout paths (--engine-paths). Each entry must match a whole token (split on whitespace, quotes,
# backticks, brackets, commas, pipes; trailing . : ; stripped). Only placeholders may follow a layout dir: <name>,
# YYYY, YYYY-MM, YYYY-MM-DD, MM, DD. A concrete file or sub-dir is never on this list. Keep it in sync with the
# layout table in agents/architect/ARCHITECT.md.
ENGINE_PATHS_PY='
import re, sys
H = r"(?:~/|\{\{OWNER_HOME\}\}/|\$HOME/)"
PH = r"(?:<[A-Za-z0-9_ -]+>|YYYY(?:-MM(?:-DD)?)?|MM|DD)"
PHFILE = r"[A-Za-z0-9_-]*(?:<[A-Za-z0-9_ -]+>|YYYY(?:-MM(?:-DD)?)?)[A-Za-z0-9_<> .-]*"
ENGINE_PATHS = [
    H + r"?\.openclaw/workspace/memory/(?:" + PHFILE + r")?",       # memory dir, placeholder file names only
    r"(?:" + H + r"?\.openclaw/workspace/)?(?:MEMORY|USER)\.md",      # the two curated memory files, by name
    r"(?:" + H + r"?alta_system/)?data_collection/(?:" + PH + r"/)*(?:" + PH + r")?",  # data root, placeholders only
    r"(?:[A-Za-z0-9_-]+/)*wacli",                                     # the wacli tool name (not a ~/ or / store path)
]
ok = re.compile("(?:" + "|".join(ENGINE_PATHS) + ")")
SEP = re.compile(r"([\s`\x27\x22()\[\]{},;|*]+)")
def mask(tok):
    core = tok.rstrip(".:;")
    return "" if core and ok.fullmatch(core) else tok
out = []
for line in sys.stdin.read().split("\n"):
    # {{OWNER_HOME}} has braces: protect it from the separator split
    line = line.replace("{{OWNER_HOME}}", "\x00OH\x00")
    parts = SEP.split(line)
    parts = [p if i % 2 else mask(p.replace("\x00OH\x00", "{{OWNER_HOME}}")) for i, p in enumerate(parts)]
    out.append("".join(parts).replace("\x00OH\x00", "{{OWNER_HOME}}"))
sys.stdout.write("\n".join(out))
'

# Text mode (step 1.6): stdin -> categories on stderr. Fails closed: unreadable list = hit.
if [[ "${1:-}" == "--scan-text" ]]; then
  shift; engine=0
  [[ "${1:-}" == "--engine-paths" ]] && { engine=1; shift; }
  label="${1:-text}"; hit=0
  tblock() { echo "privacy-guard: BLOCKED $label: $*" >&2; hit=1; }
  body=$(cat)
  if [[ -n "$body" ]]; then
    grep -Eq "$SECRETS" <<< "$body" && tblock "possible secret"
    grep -Eq "$MARKERS" <<< "$body" && tblock "private marker (e-mail, phone, WhatsApp JID or Telegram chat id)"
    ibody="$body"
    if (( engine )); then  # mask failure = unmasked body (fails closed: the path is still flagged)
      m=$(print -r -- "$body" | /usr/bin/env python3 -I -c "$ENGINE_PATHS_PY" 2>/dev/null) && ibody="$m"
    fi
    grep -Eq "$INSTANCE_TEXT" <<< "$ibody" && tblock "instance path"
  fi
  if [[ ! -r "$KW" ]]; then
    tblock "keyword list $KW missing (fails closed)"
  elif [[ -n "$body" ]]; then
    pats=$(grep -Ev '^[[:space:]]*(#|$)' "$KW")
    [[ -n "$pats" ]] && grep -Eiq -f <(print -r -- "$pats") <<< "$body" && tblock "personal/private keyword (list: $KW)"
  fi
  exit $hit
fi

MODE=staged
if [[ "${1:-}" == "--scan-tree" ]]; then
  MODE=tree; unset GIT_DIR GIT_INDEX_FILE GIT_WORK_TREE GIT_PREFIX GIT_OBJECT_DIRECTORY GIT_ALTERNATE_OBJECT_DIRECTORIES GIT_COMMON_DIR  # tree mode only: a staged run must keep the hook's index
  cd "${2:?usage: --scan-tree DIR}" || { echo "BLOCKED cannot enter ${2}" >&2; exit 1; }
fi
git rev-parse --is-inside-work-tree >/dev/null 2>&1 || { echo "BLOCKED not a git repo: $PWD" >&2; exit 1; }
cd "$(git rev-parse --show-toplevel)"
fail=0
block() { echo "privacy-guard: BLOCKED $*" >&2; fail=1; }

# Repo-specific instance globs from agent.toml [instance] paths = [...]. Unparsable agent.toml = BLOCK.
extra=(); personal=0
if [[ -f agent.toml ]]; then
  out=$(/usr/bin/env python3 -I -c 'import sys,tomllib
d=tomllib.load(open(sys.argv[1],"rb"))
print("PERSONAL=1" if (d.get("privacy") or {}).get("personal_content") is True else "PERSONAL=0")
for p in (d.get("instance") or {}).get("paths") or []: print(p)' agent.toml 2>/dev/null) || { block "agent.toml does not parse"; out=""; }
  extra=("${(@f)out}")
  [[ "${extra[1]:-}" == PERSONAL=1 ]] && personal=1
  extra=("${(@)extra[2,-1]}")
fi

if [[ "$MODE" == staged ]]; then
  files=("${(@f)$(git diff --cached --name-only --diff-filter=ACMR)}")
else
  files=("${(@f)$(git ls-files)}")
fi

for f in $files; do
  [[ -z "$f" ]] && continue
  case "$f" in
    memory/*|*/memory/*|*journal*|records/*|*/records/*|transcripts/*|*transcript*|MEMORY.md|*/MEMORY.md|USER.md|*/USER.md|media/*|*/media/*|out/*|inbox*.jsonl|*.pdf|*.mp4|*.MP4|*.mov|*.MOV|*.m4a|*.wav|*.mp3|*.heic|*.HEIC)
      block "instance/private path: $f" ;;
    *data_collection/*|*network-digest*|*network/cache*|*social-cache*|*wacli*|*.sqlite|*.db)
      block "R-009/R-010/R-012 private data path: $f" ;;
  esac
  for g in $extra; do
    [[ -n "$g" && "$f" == ${~g} ]] && block "instance path from agent.toml [instance]: $f"
  done
done

# Content to scan: added lines (staged) or whole tracked files (tree). hooks/ is excluded (only the wrapper lives there).
if [[ "$MODE" == staged ]]; then
  content() { git diff --cached -U0 --diff-filter=ACMR -- . ':(exclude)hooks/*' | grep -E '^\+[^+]' || true; }
else
  content() { git ls-files -z -- . ':(exclude)hooks/*' | xargs -0 cat 2>/dev/null || true; }
fi
body=$(content)
if [[ -n "$body" ]]; then
  grep -Eq "$SECRETS" <<< "$body" && block "possible secret in content"
  grep -Eq "$MARKERS" <<< "$body" && block "private marker in content (e-mail, phone, WhatsApp JID or Telegram chat id)"
fi
if (( personal )); then
  :  # owner opt-in (R-019): personal content allowed in this private repo; keyword list not applied
elif [[ ! -r "$KW" ]]; then
  block "$KW missing (privacy guard fails closed)"
elif [[ -n "$body" ]]; then
  pats=$(grep -Ev '^[[:space:]]*(#|$)' "$KW")
  if [[ -n "$pats" ]] && grep -Eiq -f <(print -r -- "$pats") <<< "$body"; then
    block "personal/private keyword in content (list: $KW)"
  fi
fi
(( fail )) && [[ "$MODE" == staged ]] && echo "privacy-guard: commit refused. Instance data stays in the workspace (plan §0)." >&2
exit $fail
