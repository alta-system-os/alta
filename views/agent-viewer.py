#!/usr/bin/env python3
"""agent-viewer.py: local static page "Agents" (module agent-repos): each person's agent repos, their agents,
modules / Core and status. Sibling of the galaxy's generated views (fleet/, machine/): it writes
~/alta_system/knowledge_base/08-ecosystem/galaxy/interactive/agents/index.html (generated folder, `.generated` marker),
a single offline file (data inlined, no server). Open it with `open <path>`.

Reads (read-only, never fetches or sends):
- ~/alta_system/agents/*/agent.toml           this Mac's personal agent repos (owner = agent.toml owner)
- ~/alta_system/orgs/<owner>-system/*/agent.toml  local checkouts of other people's repos (e.g. <peer>-core)
- each repo's git state from local refs only (HEAD, date, dirty, remote, ahead/behind the last fetched origin)
- MANIFEST.yaml + architect/views.yaml of this repo (module phase, galaxy node, organ, cycle element)
- `agent-check.sh` output for this Mac's repos; `agent-precommit.sh --scan-tree` for other owners' checkouts
- demos/<owner>.toml inside a core repo (Core modules on / optional)
Privacy: names, ids, file NAMES and statuses only. Never the content of SOUL/AGENTS/USER/MEMORY, never commit
messages, never workspace instance files.

usage: agent-viewer.py [--out FILE] [--check] [--json]
  (default)  write the page; prints "ok: N repos, M owners -> FILE"
  --check    read-only: build in memory, exit 1 if a repo's agent.toml does not parse or the page is missing/stale (>26 h)
  --json     print the collected data instead of writing
"""
import json, os, subprocess, sys, time, tomllib
from datetime import datetime, timezone

HOME = os.path.expanduser("~")
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "lib"))
import alta_owner  # noqa: E402  owner OS repo + owner slug: env, then ~/.config/alta/system.toml, then this checkout
import alta_git_host  # noqa: E402  host-neutral remote URL parsing (R-035)
REPO = alta_owner.os_repo(alta_owner.code_root(__file__))   # owner OS repo (MANIFEST, views)
AGENTS_ROOT = os.environ.get("ALTA_AGENTS_ROOT") or os.path.join(HOME, "alta_system", "agents")
ORGS_ROOT = os.environ.get("ALTA_ORGS_ROOT") or os.path.join(HOME, "alta_system", "orgs")
OUT = os.path.join(HOME, "alta_system", "knowledge_base", "08-ecosystem", "galaxy", "interactive", "agents", "index.html")
CFG = os.environ.get("OPENCLAW_CONFIG") or os.path.join(HOME, ".openclaw", "openclaw.json")
BIN = os.path.join(HOME, ".local", "bin")
LOCAL_OWNER = alta_owner.owner(REPO)
LOCAL_CORE = {"repo": os.path.basename(alta_owner.live_repo(REPO)), "path": REPO}   # R-018: the OS repo keeps its name


def sh(args, cwd=None, timeout=60):
    try:
        p = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout, p.stderr
    except Exception as e:  # missing binary, timeout
        return 99, "", str(e)


def yaml_load(path):
    rc, out, err = sh(["/usr/bin/ruby", "-ryaml", "-rjson", "-e", "puts JSON.dump(YAML.load_file(ARGV[0]))", path])
    return json.loads(out) if rc == 0 and out.strip() else {}


def remote_slug(url):
    """Repo path of a remote on any git host (group/subgroup/repo); a local path shows as its last component."""
    p = alta_git_host.parse_url(url)
    return p[1] if p else os.path.basename(url.rstrip("/")).removesuffix(".git")


def git_state(path):
    g = lambda *a: sh(["git", "-C", path, *a])[1].strip()
    if sh(["git", "-C", path, "rev-parse", "--is-inside-work-tree"])[0]:
        return {"git": False}
    st = {"git": True, "head": g("rev-parse", "--short", "HEAD"), "date": g("log", "-1", "--format=%cI"),
          "commits": int(g("rev-list", "--count", "HEAD") or 0) if g("rev-parse", "-q", "--verify", "HEAD") else 0,
          "dirty": bool(g("status", "--porcelain")), "branch": g("rev-parse", "--abbrev-ref", "HEAD")}
    url = g("remote", "get-url", "origin")
    if url:
        st["remote"] = remote_slug(url)
        up = g("rev-parse", "-q", "--verify", "origin/" + st["branch"])
        if up:
            ab = g("rev-list", "--left-right", "--count", f"HEAD...origin/{st['branch']}").split()
            if len(ab) == 2:
                st["ahead"], st["behind"] = int(ab[0]), int(ab[1])
        else:
            st["ahead"] = st["commits"]; st["unpushed_branch"] = True
    return st


def definition(path, link_files):
    items = [f for f in link_files if os.path.exists(os.path.join(path, f))]
    sk = sorted(d for d in os.listdir(os.path.join(path, "skills")) if os.path.isdir(os.path.join(path, "skills", d))) \
        if os.path.isdir(os.path.join(path, "skills")) else []
    sc = sorted(f for f in os.listdir(os.path.join(path, "scripts")) if not f.startswith(".")) \
        if os.path.isdir(os.path.join(path, "scripts")) else []
    return {"files": items, "skills": sk, "scripts": sc}


def agent_check():
    """agent-check.sh lines grouped by repo dir name: {name: [[level, msg], ...]}"""
    rc, out, _ = sh([os.path.join(BIN, "agent-check.sh")], timeout=120)
    res = {}
    for line in out.splitlines():
        lvl, _, rest = line.partition(" ")
        if lvl not in ("OK", "WARN", "FAIL", "INFO"):
            continue
        rest = rest.strip()
        name = rest.split(" ", 1)[0]
        msg = rest.split(": ", 1)[1] if ": " in rest else rest
        res.setdefault(name, []).append([lvl, msg])
    return res


def scan_tree(path):
    rc, _, err = sh([os.path.join(BIN, "agent-precommit.sh"), "--scan-tree", path])
    if rc == 0:
        return [["OK", "tracked tree passes the privacy guard"]]
    n = len([l for l in err.splitlines() if "BLOCKED" in l])
    return [["FAIL", f"privacy guard: {n} blocked item(s) (run agent-precommit.sh --scan-tree)"]]


def worst(checks):
    lv = {c[0] for c in checks}
    return "bad" if "FAIL" in lv else "warn" if "WARN" in lv else "ok" if checks else "unknown"


def collect():
    errors = []
    manifest = (yaml_load(os.path.join(REPO, "MANIFEST.yaml")).get("modules") or {})
    views = (yaml_load(os.path.join(REPO, "architect", "views.yaml")).get("modules") or {})
    try:
        oc = json.load(open(CFG)).get("agents", {}).get("entries", {})
    except Exception:
        oc = {}
    checks = agent_check()

    repos = []
    roots = []
    if os.path.isdir(AGENTS_ROOT):
        roots += [(os.path.join(AGENTS_ROOT, d), "local") for d in sorted(os.listdir(AGENTS_ROOT))]
    if os.path.isdir(ORGS_ROOT):
        for org in sorted(os.listdir(ORGS_ROOT)):
            od = os.path.join(ORGS_ROOT, org)
            if os.path.isdir(od):
                roots += [(os.path.join(od, d), "checkout") for d in sorted(os.listdir(od))]
    for path, where in roots:
        t = os.path.join(path, "agent.toml")
        if not os.path.isfile(t):
            continue
        name = os.path.basename(path)
        try:
            a = tomllib.load(open(t, "rb"))
        except Exception as e:
            errors.append(f"{name}: agent.toml does not parse ({type(e).__name__})")
            continue
        mod = a.get("manifest_module") or ""
        m = manifest.get(mod) or {}
        v = views.get(mod) or {}
        r = {
            "repo": name, "where": where, "owner": a.get("owner", ""), "id": a.get("id", ""),
            "kind": a.get("kind") or ("core" if a.get("domain") == "core" else "agent"),
            "display": a.get("display_name", ""), "emoji": a.get("emoji", ""), "domain": a.get("domain", ""),
            "template": a.get("template", ""), "legacy": bool(a.get("legacy_id")), "target_id": a.get("target_id", ""),
            "personal": bool((a.get("privacy") or {}).get("personal_content")),
            "model": (a.get("model") or {}).get("primary", ""), "channel": (a.get("channel") or {}).get("kind", ""),
            "phase": (a.get("status") or {}).get("phase") or m.get("phase") or "",
            "module": {"id": mod, "in_manifest": bool(m), "phase": m.get("phase", ""), "since": str(m.get("phase_since", "")),
                       "galaxy": v.get("galaxy", ""), "organ": v.get("organ", ""),
                       "element": (v.get("cycle") or {}).get("element", ""), "why": v.get("why", "")},
            "git": git_state(path),
            "def": definition(path, (a.get("link") or {}).get("files") or ["SOUL.md", "IDENTITY.md", "AGENTS.md"]),
            "registered": (a.get("id") in oc) if where == "local" else None,
        }
        c = checks.get(name, []) if where == "local" else scan_tree(path)
        if where == "checkout":
            c.append(["INFO", "checkout of another person's repo: not installed on this Mac"])
        if r["git"].get("git") and not r["git"].get("remote"):
            c.append(["INFO", "no GitHub remote yet (not pushed)"])
        r["checks"] = c
        r["status"] = worst([x for x in c if x[0] != "INFO"])
        demo = os.path.join(path, "demos", f"{r['owner']}.toml")
        if os.path.isfile(demo):
            try:
                d = tomllib.load(open(demo, "rb"))
                r["demo"] = {"core_on": (d.get("core") or {}).get("on", []), "core_optional": (d.get("core") or {}).get("optional", []),
                             "status": d.get("status", ""), "skipped": (d.get("skipped") or {}).get("questions", [])}
            except Exception:
                errors.append(f"{name}: demos/{r['owner']}.toml does not parse")
        repos.append(r)

    owners = {}
    for r in repos:
        owners.setdefault(r["owner"] or "?", []).append(r)
    # The owner's core = this OS repo (no agent.toml): module phases + galaxy nodes from MANIFEST/views
    core = {"repo": LOCAL_CORE["repo"], "git": git_state(LOCAL_CORE["path"]),
            "modules": [{"id": k, "phase": (manifest[k] or {}).get("phase", "run"),
                         "galaxy": (views.get(k) or {}).get("galaxy", ""), "organ": (views.get(k) or {}).get("organ", ""),
                         "element": ((views.get(k) or {}).get("cycle") or {}).get("element", "")} for k in manifest]}
    people = []
    for o in sorted(owners, key=lambda x: (x != LOCAL_OWNER, x)):
        people.append({"owner": o, "org": f"{o}-system", "local": o == LOCAL_OWNER,
                       "core": core if o == LOCAL_OWNER else None, "repos": owners[o]})
    if LOCAL_OWNER not in owners:
        people.insert(0, {"owner": LOCAL_OWNER, "org": f"{LOCAL_OWNER}-system", "local": True, "core": core, "repos": []})
    return {"generated": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
            "people": people, "errors": errors}


PAGE = r"""<!doctype html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Agents · Alta System</title>
<style>
:root{--bg:#0b0e1a;--card:#141a2e;--line:#26304f;--fg:#e6e9f5;--dim:#8a93b3;--ok:#3ecf8e;--warn:#f5b941;--bad:#ff5d6c;--unk:#6b7394;--acc:#8ab4ff}
*{box-sizing:border-box}body{margin:0;background:radial-gradient(ellipse at top,#1a2140,#0b0e1a 60%);color:var(--fg);font:14px/1.45 -apple-system,system-ui,sans-serif}
header{padding:18px 24px;border-bottom:1px solid var(--line);display:flex;gap:16px;align-items:baseline;flex-wrap:wrap}
h1{margin:0;font-size:20px}h2{margin:28px 0 10px;font-size:17px}h3{margin:0;font-size:15px}
a{color:var(--acc)}.dim{color:var(--dim)}main{padding:0 24px 40px;max-width:1400px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(330px,1fr));gap:12px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 14px;cursor:pointer}
.card:hover{border-color:var(--acc)}.card.open .more{display:block}.more{display:none;margin-top:8px;border-top:1px solid var(--line);padding-top:8px}
.dot{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:6px;vertical-align:middle}
.ok{background:var(--ok)}.warn{background:var(--warn)}.bad{background:var(--bad)}.unknown{background:var(--unk)}
.tag{display:inline-block;font-size:11px;padding:1px 7px;border-radius:9px;border:1px solid var(--line);margin:2px 3px 0 0;color:var(--dim)}
.tag.core{color:#c9a7ff;border-color:#5b3f8f}.tag.priv{color:#ffb3b3;border-color:#7a3a3a}.tag.phase{color:var(--acc)}
.row{display:flex;justify-content:space-between;gap:8px}.chk{font-size:12px;margin:2px 0}.chk b{display:inline-block;width:40px}
.L-OK{color:var(--ok)}.L-WARN{color:var(--warn)}.L-FAIL{color:var(--bad)}.L-INFO{color:var(--dim)}
.person{border-top:1px solid var(--line);margin-top:24px}.mods{display:flex;flex-wrap:wrap;gap:4px}
.mod{font-size:12px;padding:2px 8px;border-radius:6px;background:#1b2240;border:1px solid var(--line)}
.legend{font-size:12px}.err{color:var(--bad)}
</style></head><body>
<header><h1>Agents · dépôts par personne</h1><span class="dim" id="gen"></span>
<span class="legend"><span class="dot ok"></span>ok <span class="dot warn"></span>à vérifier <span class="dot bad"></span>en échec <span class="dot unknown"></span>inconnu</span>
<a href="../index.html">← Galaxie</a></header>
<main id="app"></main>
<script>
/*DATA-START*/const AGENTS = __DATA__;/*DATA-END*/
const E=(t,c,x)=>{const e=document.createElement(t);if(c)e.className=c;if(x!=null)e.textContent=x;return e};
const app=document.getElementById('app');
document.getElementById('gen').textContent='généré '+AGENTS.generated.replace('T',' ').slice(0,16)+' · agent-viewer.py';
const fr={build:'build',run:'run',retired:'retiré'};
const ago=d=>{if(!d)return'';const h=(Date.now()-new Date(d))/36e5;return h<1?"il y a <1 h":h<48?`il y a ${Math.round(h)} h`:`il y a ${Math.round(h/24)} j`};
if(AGENTS.errors.length){const p=E('p','err');p.textContent='Erreurs : '+AGENTS.errors.join(' · ');app.append(p)}
for(const P of AGENTS.people){
  const s=E('section','person');s.append(E('h2',null,`${P.owner} · org GitHub ${P.org}${P.local?' · ce Mac':''}`));
  if(P.core){
    const c=E('div','card');const g=P.core.git;
    const h=E('div','row');h.append(E('h3',null,'Core · '+P.core.repo));
    h.append(E('span','dim',(g.head||'')+(g.dirty?' · modifs locales':'')+(g.ahead?` · ${g.ahead} commit(s) non poussés`:'')));c.append(h);
    const by={};for(const m of P.core.modules){(by[m.galaxy||'?']=by[m.galaxy||'?']||[]).push(m)}
    const mm=E('div','mods');for(const k of Object.keys(by).sort())for(const m of by[k]){const t=E('span','mod',m.id);t.title=`${k} · ${m.organ} · ${m.element} · ${m.phase}`;if(m.phase==='build')t.style.borderColor='#8ab4ff';mm.append(t)}
    c.append(E('div','dim',`${P.core.modules.length} modules (bordure bleue = en build ; survol = galaxie · organe · élément)`));c.append(mm);
    c.onclick=()=>{};s.append(c)
  }
  const grid=E('div','grid');
  for(const r of P.repos){
    const c=E('div','card');const head=E('div','row');
    const t=E('h3');const d=E('span','dot '+r.status);t.append(d,document.createTextNode(`${r.emoji||''} ${r.display||r.id}`.trim()));head.append(t);
    head.append(E('span','dim',r.repo));c.append(head);
    const tags=E('div');
    const tg=(x,cl)=>tags.append(E('span','tag'+(cl?' '+cl:''),x));
    if(r.kind==='core')tg('Core','core');tg('id '+r.id+(r.legacy?` → ${r.target_id}`:''));tg('domaine '+r.domain);
    if(r.phase)tg(fr[r.phase]||r.phase,'phase');if(r.personal)tg('contenu perso privé','priv');
    if(r.template)tg('modèle '+r.template);if(r.where==='checkout')tg('copie locale');
    c.append(tags);
    const g=r.git;let gl='pas de git';
    if(g.git){gl=`${g.head||'—'} · ${g.commits} commit(s) · ${ago(g.date)}`;gl+=g.remote?` · ${g.remote}`:' · local seulement';
      if(g.ahead)gl+=` · ${g.ahead} non poussé(s)`;if(g.behind)gl+=` · ${g.behind} en retard`;if(g.dirty)gl+=' · modifs locales'}
    c.append(E('div','dim',gl));
    const m=r.module;if(m.id)c.append(E('div','dim',`module ${m.id}${m.in_manifest?'':' (hors MANIFEST)'}${m.galaxy?' · '+m.galaxy:''}${m.organ?' · '+m.organ:''}${m.element?' · '+m.element:''}`));
    const more=E('div','more');
    const df=r.def;more.append(E('div',null,'Définition : '+[...df.files,...df.skills.map(x=>'skills/'+x),...df.scripts.map(x=>'scripts/'+x)].join(', ')));
    if(r.model)more.append(E('div','dim','modèle '+r.model+(r.channel?' · canal '+r.channel:'')));
    if(r.registered!=null)more.append(E('div','dim',r.registered?'déclaré dans OpenClaw':'absent de openclaw.json'));
    if(m.why)more.append(E('div','dim',m.why));
    if(r.demo){more.append(E('div',null,`Démo (${r.demo.status}) · Core actif : ${r.demo.core_on.join(', ')}`));
      if(r.demo.core_optional.length)more.append(E('div','dim','optionnel : '+r.demo.core_optional.join(', ')));
      if(r.demo.skipped.length)more.append(E('div','dim','questions à poser : '+r.demo.skipped.join(', ')))}
    for(const [l,msg] of r.checks){const x=E('div','chk');const b=E('b','L-'+l,l);x.append(b,document.createTextNode(' '+msg));more.append(x)}
    c.append(more);c.onclick=()=>c.classList.toggle('open');grid.append(c)
  }
  if(!P.repos.length)s.append(E('p','dim','aucun dépôt local'));
  s.append(grid);app.append(s)
}
</script></body></html>
"""


def render(data):
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return PAGE.replace("__DATA__", blob)


def main():
    a = sys.argv[1:]
    if "-h" in a or "--help" in a:
        print(__doc__.strip()); return 0
    out = a[a.index("--out") + 1] if "--out" in a else OUT
    data = collect()
    if "--json" in a:
        print(json.dumps(data, ensure_ascii=False, indent=2)); return 0
    n = sum(len(p["repos"]) for p in data["people"])
    if "--check" in a:
        rc = 0
        for e in data["errors"]:
            print("FAIL " + e); rc = 1
        if not os.path.isfile(out):
            print(f"WARN page missing: {out} (run agent-viewer.py)")
        elif time.time() - os.path.getmtime(out) > 26 * 3600:
            print(f"WARN page older than 26 h: {out}")
        else:
            print(f"OK   agent viewer: {n} repo(s), page {out}")
        return rc
    os.makedirs(os.path.dirname(out), exist_ok=True)
    open(os.path.join(os.path.dirname(out), ".generated"), "w").write("generated by agent-viewer.py; do not edit\n")
    tmp = out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(render(data))
    os.replace(tmp, out)
    print(f"ok: {n} repos, {len(data['people'])} owners -> {out}")
    return 1 if data["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
