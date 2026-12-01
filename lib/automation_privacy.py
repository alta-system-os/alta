"""automation_privacy.py : redaction of private automations in the automations/ export (plan 2026-11-27 engine flip, §5).

An automation is private when its agent's agent.toml has `[privacy] personal_content = true`, or the owner's core holds
only a pointer to the agent's own private repo (agent_configs(): ALTA_AGENTS_ROOT, else <core>/agents/<id>/ and
~/alta_system/agents), or when the job is labelled private:
`private: true` (or `labels: [private]`) on its MANIFEST.yaml entry (the repo-side label: Gateway jobs carry no
labels), a `labels` or `tags` list holding "private", or a "[private]" marker in its name, displayName or description.

A private job keeps every structural field (id, name, agent, schedule, enabled, delivery, ...). Its free-text fields
(payload.message, payload.script, trigger.script, description) become "[private: <agent id>, sha256 <first 12 hex>]",
the hash of the original field so the export still notices a change. `refs` lists the ~/.local/bin/<name> and repo
paths the dependency fields used (explicit paths, ~/.local/bin/<name> for a linked-script name, skills/<name>/SKILL.md
for a skill mention), so depmap.py and alta-os-check keep their callers and path checks. `private: true` marks the job, so the plain-text check works without the agent configs.

Stdlib only, safe under python3 -I. Used by scripts/sync/export-automations.sh, scripts/checks/alta-os-check and
scripts/checks/depmap.py."""
import glob
import hashlib
import os
import re

HOME = os.path.expanduser("~")
# (container, key) of every free-text field that can carry personal content
TEXT_FIELDS = ((None, "description"), ("payload", "message"), ("payload", "script"), ("trigger", "script"))
MARKER_RE = re.compile(r"^\[private: [A-Za-z0-9_.-]+, sha256 [0-9a-f]{12}\]$")
PATH_RE = re.compile(r"(?:~|\$HOME|\$\{HOME\}|/Users/[A-Za-z0-9_.-]+)/[^\s\"'`<>()|;,*\\]+")
LABEL_RE = re.compile(r"\[private\]", re.I)


def agent_configs():
    """[agent.toml path] of every agent the owner runs that can carry its own privacy flag, plus the number of agent
    sources read (form A core-agent folders count: a core agent has no personal content by definition).
    ALTA_AGENTS_ROOT (tests, explicit): <root>/*/agent.toml only. Otherwise (plan 2026-11-28 core-agent overlays and
    hooks, R-059): the owner's core repo agents/<id>/agent.toml (form B instances, and pointers `repo = "<group>/<x>"`
    to an agent with its own private repo) and its form A folders agents/<id>/hooks.toml (core agents: Engine template
    plus fillers, never personal), then the legacy ~/alta_system/agents/<owner>-<domain>/agent.toml repos (custom agents
    with their own repo on an OS repo install)."""
    env = os.environ.get("ALTA_AGENTS_ROOT")
    if env:
        paths = sorted(glob.glob(os.path.join(env, "*", "agent.toml")))
        return paths, len(paths)
    paths, n = [], 0
    core = _core_repo()
    if core:
        for d in sorted(glob.glob(os.path.join(core, "agents", "*"))):
            if os.path.isfile(os.path.join(d, "agent.toml")):
                paths.append(os.path.join(d, "agent.toml")); n += 1
            elif os.path.isfile(os.path.join(d, "hooks.toml")):
                n += 1
    legacy = sorted(glob.glob(os.path.join(HOME, "alta_system", "agents", "*", "agent.toml")))
    return paths + legacy, n + len(legacy)


def agents_sources():
    """Where agent_configs() reads, for messages."""
    env = os.environ.get("ALTA_AGENTS_ROOT")
    if env:
        return env
    core = _core_repo()
    return ", ".join(x for x in ((os.path.join(core, "agents") if core else None),
                                 os.path.join(HOME, "alta_system", "agents")) if x)


def _core_repo():
    try:
        import alta_owner
        return alta_owner.os_repo(alta_owner.code_root(__file__, 2))
    except (ImportError, SystemExit, Exception):
        return None


def _toml(p):
    try:
        import tomllib
        with open(p, "rb") as f:
            return tomllib.load(f)
    except ModuleNotFoundError:   # python < 3.11: read just `id` and `[privacy] personal_content`
        d, sect = {}, None
        for line in open(p, encoding="utf-8"):
            s = line.split("#", 1)[0].strip()
            m = re.match(r"^\[([^\]]+)\]$", s)
            if m:
                sect = m.group(1).strip(); continue
            m = re.match(r'^(\w+)\s*=\s*(.+)$', s)
            if not m:
                continue
            k, v = m.group(1), m.group(2).strip()
            v = v.strip('"') if v.startswith('"') else (v == "true" if v in ("true", "false") else v)
            (d.setdefault(sect, {}) if sect else d)[k] = v
        return d


def private_agents(root=None):
    """(set of agent ids with personal content, number of agent sources read). Personal: `[privacy] personal_content =
    true`, or a core pointer `repo = "<group>/<x>"` (an agent keeps its own repo only for personal content, R-059).
    root: read <root>/*/agent.toml only. Unreadable files are skipped."""
    if root:
        paths = sorted(glob.glob(os.path.join(root, "*", "agent.toml"))); n = len(paths)
    else:
        paths, n = agent_configs()
    ids = set()
    for p in paths:
        try:
            d = _toml(p)
        except Exception:
            continue
        if ((d.get("privacy") or {}).get("personal_content") is True or isinstance(d.get("repo"), str)) and d.get("id"):
            ids.add(str(d["id"]))
    return ids, n


def agent_of(job):
    return job.get("agentId") or "main"


def is_labelled_private(job):
    for k in ("labels", "tags"):
        v = job.get(k)
        if isinstance(v, list) and any(str(x).strip().lower() == "private" for x in v):
            return True
    return any(LABEL_RE.search(str(job.get(k) or "")) for k in ("name", "displayName", "description"))


def manifest_private_ids(man):
    """Automation ids labelled private in a parsed MANIFEST.yaml (modules.*.automations, external_automations,
    transient_automations): `private: true` or `labels` holding "private"."""
    man = man or {}
    rows = [a for m in (man.get("modules") or {}).values() if isinstance(m, dict) for a in (m.get("automations") or [])]
    rows += list(man.get("external_automations") or []) + list(man.get("transient_automations") or [])
    out = set()
    for a in rows:
        if isinstance(a, dict) and a.get("id") and (a.get("private") is True or "private" in [str(x).lower() for x in (a.get("labels") or [])]):
            out.add(str(a["id"]))
    return out


def load_manifest_private_ids(repo):
    """manifest_private_ids of <repo>/MANIFEST.yaml, parsed with the system ruby (stdlib python has no YAML)."""
    import json, subprocess
    p = os.path.join(repo, "MANIFEST.yaml")
    if not os.path.exists(p):
        return set()
    r = subprocess.run(["/usr/bin/ruby", "-ryaml", "-rjson", "-e", "puts JSON.dump(YAML.load_file(ARGV[0]))", p],
                       capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"FAIL {p} does not parse: cannot read private labels: {r.stderr.strip()[-200:]}")
    return manifest_private_ids(json.loads(r.stdout))


def is_private(job, priv_agents, private_ids=()):
    return bool(job.get("private") is True or agent_of(job) in priv_agents or job.get("id") in private_ids
                or is_labelled_private(job))


def marker(agent, text):
    return f"[private: {agent}, sha256 {hashlib.sha256(text.encode('utf-8')).hexdigest()[:12]}]"


def _norm(p):
    p = p.rstrip(".:)]}»")
    p = re.sub(r"^(\$HOME|\$\{HOME\})", "~", p)
    return "~" + p[len(HOME):] if p.startswith(HOME + "/") else p


def refs_in(text, scripts=(), skills=()):
    """~/.local/bin/<name> and repo paths a text depends on: explicit paths, plus ~/.local/bin/<name> for every linked
    script named in it and skills/<name>/SKILL.md for every skill mentioned (same patterns as depmap.py)."""
    out = set()
    for m in PATH_RE.findall(text or ""):
        m = _norm(m)
        if any(x in m for x in ("<", "{", "$(", "YYYY")) or "$" in m[1:]:   # placeholders, runtime-built names
            continue
        out.add(m)
    for sc in scripts:
        if re.search(r"(?<![\w.-])" + re.escape(sc) + r"(?![\w-])", text or ""):
            out.add(f"~/.local/bin/{sc}")
    for sk in skills:
        e = re.escape(sk)
        if re.search(rf"(skills?\W{{1,3}}`?{e}`?(?![\w-])|(?<![\w-])`?{e}`?\W{{1,3}}skill)", text or "", re.I):
            out.add(f"skills/{sk}/SKILL.md")   # repo-relative: portable across checkouts
    return sorted(out)


def redact(job, priv_agents, scripts=(), skills=(), private_ids=()):
    """Return the job unchanged when not private, else a copy with markers, `refs` and `private: true`."""
    if not is_private(job, priv_agents, private_ids):
        return job
    j = dict(job)
    agent, texts = agent_of(j), []
    for cont, key in TEXT_FIELDS:
        box = j if cont is None else j.get(cont)
        if not isinstance(box, dict) or not isinstance(box.get(key), str) or MARKER_RE.match(box[key]):
            continue
        if cont is not None:
            box = j[cont] = dict(box)
        if key != "description":   # refs come from the fields depmap/alta-os-check read, so their callers stay the same
            texts.append(box[key])
        box[key] = marker(agent, box[key])
    j["refs"] = sorted(set(job.get("refs") or []) | set(refs_in("\n".join(texts), scripts, skills)))
    j["private"] = True
    return j


def plain_text_fields(job):
    """Free-text fields of a job that are not a redaction marker (empty list = clean)."""
    bad = []
    for cont, key in TEXT_FIELDS:
        box = job if cont is None else job.get(cont)
        if isinstance(box, dict) and box.get(key) not in (None, "") and not MARKER_RE.match(str(box[key])):
            bad.append(key if cont is None else f"{cont}.{key}")
    return bad


def dep_text(job):
    """Text depmap/alta-os-check read for dependencies: free text plus refs (the only source for a private job)."""
    pl, tr = job.get("payload") or {}, job.get("trigger") or {}
    # command payloads (kind: command) carry argv (or a shell string) instead of a message or script (salvaged from
    # Engine kuro/2026-11-25-owner-manifest-list, 85ebaac)
    argv = pl.get("argv")
    argv = " ".join(str(x) for x in argv) if isinstance(argv, list) else argv
    parts = [pl.get("message"), pl.get("script"), tr.get("script"), pl.get("command"), argv] + list(job.get("refs") or [])
    return "\n".join(str(x) for x in parts if x and not MARKER_RE.match(str(x)))
