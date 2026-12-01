#!/bin/zsh
# export-automations.sh : export every OpenClaw automation (enabled and disabled) to automations/<id>.json,
# with runtime state stripped so the files only change when the definition changes.
# Private jobs (agent.toml `[privacy] personal_content = true`, or labelled private: `private: true` on the job's
# MANIFEST.yaml entry, or a labels/tags list or "[private]" marker on the job) keep every structural field but
# their free text is replaced by "[private: <agent id>, sha256 <12 hex>]" plus `refs` (lib/automation_privacy.py,
# plan 2026-11-27 engine flip §5). Private agents are read from ALTA_AGENTS_ROOT, else the owner's core
# agents/<id>/ (form B agent.toml, a pointer `repo = ...` to a private agent repo, form A core-agent folders) and
# ~/alta_system/agents (lib/automation_privacy.agent_configs); no agent source at all = exit 2, never a plain-text export.
# Read-only on the Gateway (list only). Removes JSON files of automations that no longer exist.
# Usage: scripts/sync/export-automations.sh [--check|--selftest]
#   --check     print drift and plain-text private jobs, write nothing, exit 1 on either
#   --selftest  offline: a private agent's job is redacted with refs kept, a non-private job stays verbatim,
#               a plain-text private export makes --check fail (temp dirs only, no Gateway call)
# ALTA_AUTOMATIONS_LIST=<file> reads that listing instead of the Gateway (used by --selftest).
set -euo pipefail
SELF=${0:A}; ENGINE=${SELF:h:h:h}
case ${1:-} in -h|--help) sed -n 2,14p "$SELF" | sed 's/^# \{0,1\}//'; exit 0 ;; esac
if [[ ${1:-} == --selftest ]]; then
  T=$(mktemp -d -t export-autos-selftest); trap 'rm -rf "$T"' EXIT
  mkdir -p "$T/agents/x-priv" "$T/agents/x-open" "$T/repo/automations" "$T/repo/skills/demo-skill"
  print 'id = "priv-agent"\n[privacy]\npersonal_content = true' > "$T/agents/x-priv/agent.toml"
  print 'id = "open-agent"\n[privacy]\npersonal_content = false' > "$T/agents/x-open/agent.toml"
  : > "$T/repo/skills/demo-skill/SKILL.md"
  print 'external_automations:\n  - {id: 00000000-0000-4000-8000-00000000000d, name: "manifest-labelled job", private: true}' > "$T/repo/MANIFEST.yaml"
  SECRET="Selftest secret practice note: breathing 20 min, then run ~/.local/bin/demo-tool and use the demo-skill skill."
  /usr/bin/python3 -I - "$T/list.json" "$SECRET" <<'PY'
import json, sys
p, secret = sys.argv[1], sys.argv[2]
jobs = [
  {"id": "00000000-0000-4000-8000-00000000000a", "name": "private job", "agentId": "priv-agent", "enabled": True,
   "schedule": {"kind": "cron", "expr": "0 7 * * *"}, "delivery": {"mode": "none"}, "description": secret,
   "payload": {"kind": "agentTurn", "message": secret}, "state": {"x": 1}},
  {"id": "00000000-0000-4000-8000-00000000000b", "name": "labelled job", "agentId": "open-agent", "enabled": False,
   "labels": ["private"], "schedule": {"kind": "cron", "expr": "0 8 * * *"}, "delivery": {"mode": "none"},
   "payload": {"kind": "agentTurn", "message": secret}},
  {"id": "00000000-0000-4000-8000-00000000000c", "name": "open job", "agentId": "open-agent", "enabled": True,
   "schedule": {"kind": "cron", "expr": "0 9 * * *"}, "delivery": {"mode": "none"}, "description": "public text",
   "payload": {"kind": "agentTurn", "message": "Open message: run ~/.local/bin/demo-tool."}},
  {"id": "00000000-0000-4000-8000-00000000000d", "name": "manifest-labelled job", "agentId": "main", "enabled": True,
   "schedule": {"kind": "cron", "expr": "0 10 * * *"}, "delivery": {"mode": "none"},
   "payload": {"kind": "agentTurn", "message": secret}},
]
json.dump({"jobs": jobs, "hasMore": False}, open(p, "w"))
PY
  run() { ALTA_OS_REPO="$T/repo" ALTA_AGENTS_ROOT="$T/agents" ALTA_AUTOMATIONS_LIST="$T/list.json" /bin/zsh "$SELF" "$@"; }
  pass=0; failn=0
  ok() { print "ok   $1"; pass=$((pass+1)); }
  ko() { print "FAIL $1"; failn=$((failn+1)); }
  run >/dev/null 2>&1 && ok "export runs on the fixture" || ko "export failed on the fixture"
  /usr/bin/python3 -I - "$T/repo/automations" "$SECRET" <<'PY' && ok "redaction contract holds" || ko "redaction contract broken"
import json, os, re, sys
d, secret = sys.argv[1], sys.argv[2]
L = lambda i: json.load(open(os.path.join(d, f"00000000-0000-4000-8000-00000000000{i}.json")))
a, b, c, dd = L("a"), L("b"), L("c"), L("d")
M = re.compile(r"^\[private: priv-agent, sha256 [0-9a-f]{12}\]$")
errs = []
if not M.match(a["payload"]["message"]) or not M.match(a["description"]): errs.append("private agent job not redacted")
if not re.match(r"^\[private: open-agent, sha256 [0-9a-f]{12}\]$", b["payload"]["message"]): errs.append("labelled job not redacted")
if not re.match(r"^\[private: main, sha256 [0-9a-f]{12}\]$", dd["payload"]["message"]): errs.append("MANIFEST-labelled job not redacted")
for j in (a, b, dd):
    if secret in json.dumps(j) or "breathing" in json.dumps(j): errs.append(f"{j['name']}: plain text left")
    if j.get("private") is not True: errs.append(f"{j['name']}: no private flag")
    for k in ("id", "name", "agentId", "schedule", "enabled", "delivery"):
        if k not in j: errs.append(f"{j['name']}: structural field {k} dropped")
if a.get("refs") != ["skills/demo-skill/SKILL.md", "~/.local/bin/demo-tool"]: errs.append(f"refs wrong: {a.get('refs')}")
if "state" in a: errs.append("runtime state kept")
if c["payload"]["message"] != "Open message: run ~/.local/bin/demo-tool." or c["description"] != "public text" \
        or "refs" in c or "private" in c: errs.append("non-private job not verbatim")
if errs: print("\n".join(errs))
sys.exit(1 if errs else 0)
PY
  run --check >/dev/null 2>&1 && ok "--check is clean right after an export" || ko "--check not clean after an export"
  /usr/bin/python3 -I -c 'import json,sys; p=sys.argv[1]; j=json.load(open(p)); j["payload"]["message"]="leaked plain text"; open(p,"w").write(json.dumps(j, indent=2, sort_keys=True)+"\n")' \
    "$T/repo/automations/00000000-0000-4000-8000-00000000000a.json" || true
  out=$(run --check 2>&1) && ko "--check passed on a plain-text private export" || {
    grep -q "PLAINTEXT 00000000-0000-4000-8000-00000000000a" <<< "$out" && ok "--check FAILs on a plain-text private export" \
      || ko "--check failed without naming the plain-text job: $out"; }
  # Engine install: no ALTA_AGENTS_ROOT, no ~/alta_system/agents; the agent configs are the owner core's agents/<id>/:
  # a pointer to a private agent repo (repo = "<group>/<x>") makes that agent private; form A folders are counted
  mkdir -p "$T/home" "$T/repo/agents/x-priv" "$T/repo/agents/operator"
  print 'schema = 1\nid = "priv-agent"\nrepo = "grp-os/priv"' > "$T/repo/agents/x-priv/agent.toml"
  print 'schema = 1\nagent = "operator"' > "$T/repo/agents/operator/hooks.toml"
  print 'owner = "grp"\ngroup = "grp-os"' > "$T/system.toml"
  rm -rf "$T/repo/automations"; mkdir -p "$T/repo/automations"
  env -u ALTA_AGENTS_ROOT HOME="$T/home" ALTA_SYSTEM_TOML="$T/system.toml" ALTA_OS_REPO="$T/repo" \
    ALTA_AUTOMATIONS_LIST="$T/list.json" /bin/zsh "$SELF" >/dev/null 2>&1 \
    && grep -q '"\[private: priv-agent, sha256' "$T/repo/automations/00000000-0000-4000-8000-00000000000a.json" \
    && ok "Engine install: core agents/<id>/ pointer to a private repo read, private job redacted" \
    || ko "Engine install: export did not read the core's agents/<id>/"
  mkdir -p "$T/empty"
  ALTA_OS_REPO="$T/repo" ALTA_AGENTS_ROOT="$T/empty" ALTA_AUTOMATIONS_LIST="$T/list.json" /bin/zsh "$SELF" >/dev/null 2>&1 \
    && ko "export ran with no agent.toml (would leak)" || ok "no agent.toml: export refuses (exit $?)"
  print "selftest: $pass ok, $failn FAIL"
  exit $(( failn > 0 ))
fi
# Owner OS repo: ALTA_OS_REPO, then ~/.config/alta/system.toml os_repo, then this checkout (lib/alta_owner.py).
_res=$(/usr/bin/python3 -I "$ENGINE/lib/alta_owner.py" "$ENGINE") || exit 2
OS_REPO=${${(f)_res}[1]#os_repo$'\t'}
export PATH="$HOME/.openclaw/bin:/opt/homebrew/bin:$PATH"
DST="$OS_REPO/automations"; mkdir -p "$DST"
TMP=$(mktemp -t oc-automations); trap 'rm -f "$TMP"' EXIT
if [[ -n ${ALTA_AUTOMATIONS_LIST:-} ]]; then cat "$ALTA_AUTOMATIONS_LIST" > "$TMP"; else openclaw automations list --all --json > "$TMP"; fi
/usr/bin/python3 -I - "$TMP" "$DST" "${1:-}" "$ENGINE/lib" "$OS_REPO" <<'PY'
import json, os, sys, glob
src, dst, mode, lib, repo = sys.argv[1:6]
sys.dont_write_bytecode = True
sys.path.insert(0, lib)
import alta_owner, automation_privacy as ap
raw = open(src).read(); raw = raw[raw.index("{"):]           # skip any banner before the JSON
d = json.loads(raw); jobs = d["jobs"]
if d.get("hasMore"): sys.exit("FAIL listing is paginated (hasMore); extend the exporter")
priv, n_agents = ap.private_agents()
if not n_agents:
    print(f"FAIL no agent config under {ap.agents_sources()}: cannot tell private agents, refusing a plain-text export "
          "(set ALTA_AGENTS_ROOT)", file=sys.stderr); sys.exit(2)
private_ids = ap.load_manifest_private_ids(repo)    # MANIFEST.yaml `private: true` labels
scripts = sorted(os.path.basename(r) for r in alta_owner.linked_files(repo))
skills = sorted(os.path.basename(os.path.dirname(p)) for p in glob.glob(os.path.join(repo, "skills", "*", "SKILL.md")))
# Runtime/bookkeeping fields: change on every run, not part of the definition.
DROP = {"state", "updatedAtMs", "configRevision", "nextRunAtMs", "lastRunAtMs", "lastRunStatus", "lastStatus",
        "lastDelivered", "lastDeliveryStatus", "lastFailureNotificationDeliveryStatus", "status",
        "effectiveAgentId", "lastDurationMs", "consecutiveErrors", "consecutiveSkipped", "lastDiagnostics",
        "lastDiagnosticSummary", "triggerState", "lastRunError", "lastDeliveryError", "deliverySuppressionReason"}
want, redacted = {}, []
for j in jobs:
    j = {k: v for k, v in j.items() if k not in DROP}
    r = ap.redact(j, priv, scripts, skills, private_ids)
    if r is not j: redacted.append(j["id"])
    want[j["id"] + ".json"] = json.dumps(r, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
have = {os.path.basename(p): open(p).read() for p in glob.glob(os.path.join(dst, "*.json"))}
drift = [f"CHANGED {k}" for k in want if k in have and have[k] != want[k]] + \
        [f"NEW {k}" for k in want if k not in have] + [f"GONE {k}" for k in have if k not in want]
if mode == "--check":
    plain = []
    for k, v in sorted(have.items()):
        try: j = json.loads(v)
        except ValueError: plain.append(f"UNREADABLE {k}"); continue
        bad = ap.plain_text_fields(j) if ap.is_private(j, priv, private_ids) else []
        if bad: plain.append(f"PLAINTEXT {j.get('id', k)} ({ap.agent_of(j)}): {', '.join(bad)}")
    if plain: print("FAIL private automations exported with plain text:\n  " + "\n  ".join(plain))
    print("OK automations export up to date" if not drift else "DRIFT automations:\n  " + "\n  ".join(drift))
    sys.exit(1 if drift or plain else 0)
for k, v in want.items(): open(os.path.join(dst, k), "w").write(v)
for k in have:
    if k not in want: os.remove(os.path.join(dst, k))
index = sorted((j["name"], j["id"], j.get("enabled")) for j in jobs)
with open(os.path.join(dst, "INDEX.md"), "w") as f:
    f.write("# Automations index (generated by scripts/sync/export-automations.sh)\n\n| id | name | enabled |\n|---|---|---|\n")
    for n, i, e in index: f.write(f"| `{i}` | {n} | {'yes' if e else 'no'} |\n")
print(f"EXPORTED {len(want)} automations" + (f" ({len(drift)} changes)" if drift else " (no changes)")
      + f", {len(redacted)} private redacted: {' '.join(sorted(redacted))}")
PY
