"""alta_core: checks of an owner's `core` repo (R-059, plans 2026-11-28 thin-owner-core §5 and core-agent overlays and hooks §6).

Run by alta-os-check when the owner repo is a separate core (alta.lock at its root, not the Engine checkout).
{{OWNER_NAME}}'s correction (2026-11-28, relayed by main): owner code is allowed in core; what the check keeps out is SHARED
code. So:
  FAIL  a code file identical (sha256) to a file of the Engine or of a catalogue checkout, or near-identical (>= 90 %
        similar) to the Engine file at the same path: shared code copied into core;
  FAIL  `personal_content = true` in any TOML of core (an agent with personal content keeps its own repo, R-019);
  FAIL  a form A core-agent folder that fails `alta-hook check agent-<id>` (fillers only: hooks.toml, addenda/,
        automations/, records/ when the template declares it), or a form B agent.toml without id or template/repo;
  WARN  a code file that no owner module and no hook filler declares. Declared places: modules/<id>/ of a MANIFEST
        module with `layer: owner`, a file listed in such a module's `files`, overlays/<module>/hooks/ (filler scripts
        next to their overlay), hooks/<module>/ when overlays/<module>/ or agents/<module>/ has a hooks.toml, form B
        agents/<id>/overrides/scripts/, and any script a hooks.toml `command` names (its ~/.local/bin link resolves
        into core);
  WARN  a top-level entry outside the R-059 layout, or a form B agent pinned to no template.
Stdlib only, Python 3.9 compatible. `python3 lib/alta_core.py selftest` runs the offline tests (temp dirs)."""
import difflib
import glob
import hashlib
import os
import re
import subprocess
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import alta_owner  # noqa: E402

HOME = os.path.expanduser("~")
LAYOUT = {"MANIFEST.yaml", "alta.lock", "system.toml", "overlays", "agents", "decisions", "automations", "modules",
          "hooks", "README.md", "AGENTS.md", ".gitignore", ".git", ".DS_Store"}
CODE_EXT = (".py", ".sh", ".zsh", ".bash", ".js", ".mjs", ".cjs", ".ts", ".rb", ".pl", ".swift", ".go")
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv"}
CATALOGUE = os.path.join(HOME, "alta_system", "alta-system")
NEAR = 0.9


def is_owner_core(repo, engine):
    r, e = os.path.realpath(repo), os.path.realpath(engine)
    return r != e and os.path.isfile(os.path.join(r, "alta.lock")) \
        and not os.path.exists(os.path.join(r, alta_owner.ENGINE_MARKER))


def is_code(p):
    if not os.path.isfile(p) or os.path.islink(p):
        return False
    if p.endswith(CODE_EXT) or os.access(p, os.X_OK):
        return True
    try:
        with open(p, "rb") as f:
            return f.read(2) == b"#!"
    except OSError:
        return False


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(65536), b""):
            h.update(b)
    return h.hexdigest()


def tracked(root):
    """Repo-relative files of a git checkout (git ls-files), or a walk when it is not one."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    try:
        # Only when root IS the checkout: a plain folder inside another repo (a temp dir under a workspace repo, since
        # the OpenClaw runtime sets TMP to <workspace>/.openclaw/tmp) would list that repo's files, i.e. none of root's.
        top = subprocess.run(["git", "-C", root, "rev-parse", "--show-toplevel"], capture_output=True, text=True,
                             timeout=30, env=env)
        if top.returncode == 0 and os.path.realpath(top.stdout.strip()) == os.path.realpath(root):
            r = subprocess.run(["git", "-C", root, "ls-files", "-z"], capture_output=True, timeout=30, env=env)
            if r.returncode == 0:
                return [x for x in r.stdout.decode("utf-8", "replace").split("\0") if x]
    except Exception:
        pass
    out = []
    for d, ds, fs in os.walk(root):
        ds[:] = [x for x in ds if x not in SKIP_DIRS]
        out += [os.path.relpath(os.path.join(d, f), root) for f in fs]
    return out


def shared_index(engine, catalogue_roots=None):
    """{sha256: "<source>:<rel>"} of every code file of the Engine and of each catalogue checkout."""
    roots = [("engine", engine)]
    if catalogue_roots is None:
        catalogue_roots = sorted(glob.glob(os.path.join(CATALOGUE, "*", "*", ".git")))
        catalogue_roots = [os.path.dirname(p) for p in catalogue_roots]
    roots += [(os.path.relpath(r, CATALOGUE) if r.startswith(CATALOGUE) else r, r) for r in catalogue_roots]
    idx = {}
    for name, root in roots:
        for rel in tracked(root):
            p = os.path.join(root, rel)
            if is_code(p):
                try:
                    idx.setdefault(sha(p), f"{name}:{rel}")
                except OSError:
                    pass
    return idx


def _load_toml(p):
    import alta_hooks
    with open(p, encoding="utf-8") as f:
        return alta_hooks.parse_toml(f.read())


def declared_code(repo, manifest):
    """(set of declared repo-relative files, list of declared folder prefixes)."""
    files, prefixes = set(), []
    for mid, m in ((manifest or {}).get("modules") or {}).items():
        if not isinstance(m, dict) or str(m.get("layer", "")) != "owner":
            continue
        prefixes.append(f"modules/{mid}/")
        files.update(str(f) for f in (m.get("files") or []))
        if isinstance(m.get("path"), str):
            prefixes.append(m["path"].rstrip("/") + "/")
    prefixes += [os.path.relpath(d, repo) + "/" for d in glob.glob(os.path.join(repo, "overlays", "*", "hooks"))]
    prefixes += [os.path.relpath(d, repo) + "/" for d in glob.glob(os.path.join(repo, "agents", "*", "overrides", "scripts"))]
    for d in glob.glob(os.path.join(repo, "hooks", "*")):
        m = os.path.basename(d)
        if os.path.isdir(d) and (os.path.isfile(os.path.join(repo, "overlays", m, "hooks.toml"))
                                 or os.path.isfile(os.path.join(repo, "agents", m, "hooks.toml"))):
            prefixes.append(f"hooks/{m}/")
    link_dir = os.path.expanduser(os.environ.get("ALTA_LINK_DIR") or os.path.join(HOME, ".local", "bin"))
    rr = os.path.realpath(repo)
    for reg in glob.glob(os.path.join(repo, "overlays", "*", "hooks.toml")) + glob.glob(os.path.join(repo, "agents", "*", "hooks.toml")):
        try:
            hooks = (_load_toml(reg).get("hooks") or {})
        except Exception:
            continue
        for e in hooks.values():
            cmds = [e.get("command")] if isinstance(e, dict) and e.get("command") else []
            cmds += [[x] for x in (e.get("add") or []) if isinstance(x, str)] if isinstance(e, dict) else []
            for c in cmds:
                if not isinstance(c, list) or not c or not isinstance(c[0], str):
                    continue
                cand = c[0] if "/" in c[0] else os.path.join(link_dir, c[0])
                real = os.path.realpath(os.path.expanduser(cand))
                if real.startswith(rr + os.sep):
                    files.add(os.path.relpath(real, rr))
    return files, prefixes


def check(repo, engine, manifest=None, catalogue_roots=None):
    """(fails, warns) for an owner core repo."""
    fails, warns = [], []
    for n in sorted(os.listdir(repo)):
        if n not in LAYOUT:
            warns.append(f"core: {n} is outside the R-059 layout (MANIFEST.yaml, alta.lock, system.toml, overlays/, "
                         "agents/, modules/, hooks/, decisions/, automations/, README.md, AGENTS.md)")
    idx = shared_index(engine, catalogue_roots)
    eng = os.path.realpath(engine)
    dfiles, dprefixes = declared_code(repo, manifest)
    undeclared = []
    for rel in sorted(tracked(repo)):
        p = os.path.join(repo, rel)
        if rel.endswith(".toml") and os.path.isfile(p):
            try:
                txt = open(p, encoding="utf-8", errors="replace").read()
            except OSError:
                txt = ""
            if re.search(r"(?m)^\s*personal_content\s*=\s*true\b", txt):
                fails.append(f"core: {rel} sets personal_content = true (an agent with personal content keeps its own "
                             "private repo; core holds only a pointer agent.toml with repo = ..., R-059)")
        if not is_code(p):
            continue
        h = sha(p)
        if h in idx:
            fails.append(f"core: {rel} is a copy of shared code ({idx[h]}): use it from the Engine or the catalogue")
            continue
        ep = os.path.join(eng, rel)
        if os.path.isfile(ep):
            try:
                a = open(p, encoding="utf-8", errors="replace").read().splitlines()
                b = open(ep, encoding="utf-8", errors="replace").read().splitlines()
                r = difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() if a and b else 0
            except OSError:
                r = 0
            if r >= NEAR:
                fails.append(f"core: {rel} is {int(r * 100)} % the Engine's {rel} (near copy of shared code): "
                             "extend it through a hook point instead")
                continue
        if rel in dfiles or any(rel.startswith(x) for x in dprefixes):
            continue
        undeclared.append(rel)
    if undeclared:
        tops = sorted({u.split("/")[0] + ("/" if "/" in u else "") for u in undeclared})
        warns.append(f"core: {len(undeclared)} code file(s) no owner module (MANIFEST layer: owner, modules/<id>/) and no "
                     f"hook filler declares, in {', '.join(tops)} (e.g. {undeclared[0]})")
    f2, w2 = check_agents(repo)
    return fails + f2, warns + w2


def check_agents(repo):
    """Form A folders through alta_hooks.check_agent (one code path with alta-hook check), form B agent.toml shape."""
    import alta_hooks
    fails, warns = [], []
    saved = os.environ.get("ALTA_OS_REPO")
    os.environ["ALTA_OS_REPO"] = repo
    try:
        for d in sorted(glob.glob(os.path.join(repo, "agents", "*"))):
            if not os.path.isdir(d):
                continue
            aid = os.path.basename(d)
            at = os.path.join(d, "agent.toml")
            if os.path.isfile(at):
                try:
                    t = _load_toml(at)
                except Exception as e:
                    fails.append(f"agents/{aid}/agent.toml does not parse: {e}"); continue
                if not t.get("id"):
                    fails.append(f"agents/{aid}/agent.toml: no id")
                if isinstance(t.get("repo"), str):
                    if not re.match(r"^[a-z0-9][a-z0-9._-]*/[a-z0-9][a-z0-9._-]*$", t["repo"]):
                        fails.append(f"agents/{aid}/agent.toml: repo {t['repo']!r} is not <group>/<repo>")
                    extra = sorted(set(os.listdir(d)) - {"agent.toml", ".DS_Store"})
                    if extra:
                        fails.append(f"agents/{aid}/: a pointer to a private repo holds agent.toml only, found {', '.join(extra)}")
                elif not t.get("template"):
                    warns.append(f"agents/{aid}/agent.toml: no template pin (alta-system/agents/<t>@<tag>)")
                continue
            lines, nf, nw = alta_hooks.check_agent(aid)
            fails += [f"agent-{aid}: {l[6:]}" for l in lines if l.startswith("FAIL")]
            warns += [f"agent-{aid}: {l[6:]}" for l in lines if l.startswith("WARN")]
    finally:
        if saved is None:
            os.environ.pop("ALTA_OS_REPO", None)
        else:
            os.environ["ALTA_OS_REPO"] = saved
    return fails, warns


def selftest():
    import shutil
    import tempfile
    tmp = os.path.realpath(tempfile.mkdtemp(prefix="alta-core-selftest-"))
    res = []

    def ok(name, cond, detail=""):
        res.append(bool(cond))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  [{str(detail)[:400]}]"))

    eng, core, cat, tpl = (os.path.join(tmp, x) for x in ("engine", "core", "cat", "tpl"))
    for d in (os.path.join(eng, "scripts", "run"), os.path.join(cat, "x"), os.path.join(tpl, "operator"),
              os.path.join(core, "agents", "operator", "addenda"), os.path.join(core, "overlays", "briefing", "hooks"),
              os.path.join(core, "modules", "mytool"), os.path.join(core, "scripts", "misc")):
        os.makedirs(d)
    shared = "#!/bin/sh\n" + "".join(f"echo line {i}\n" for i in range(40))
    open(os.path.join(eng, "scripts", "run", "shared.sh"), "w").write(shared)
    open(os.path.join(cat, "x", "tool.py"), "w").write("print('catalogue tool')\n")
    open(os.path.join(tpl, "operator", "agent.toml"), "w").write(
        'id = "operator"\n[tools]\ndeny = ["write"]\n[hooks.charter-addendum]\nwhen = "render"\nkind = "addendum"\n'
        'target = "AGENTS.md"\nmax_lines = 5\ncontract = 1\n')
    open(os.path.join(core, "alta.lock"), "w").write("schema = 1\n")
    open(os.path.join(core, "agents", "operator", "hooks.toml"), "w").write(
        'schema = 1\nagent = "operator"\ncontract_checked = { charter-addendum = 1 }\n'
        '[hooks.charter-addendum]\nfile = "addenda/charter-addendum.md"\n')
    open(os.path.join(core, "agents", "operator", "addenda", "charter-addendum.md"), "w").write("- rule\n")
    open(os.path.join(core, "overlays", "briefing", "hooks.toml"), "w").write('schema = 1\ntool = "briefing"\n')
    open(os.path.join(core, "overlays", "briefing", "hooks", "journal-title.sh"), "w").write("#!/bin/sh\necho mine\n")
    open(os.path.join(core, "modules", "mytool", "run.py"), "w").write("print('owner module')\n")
    os.makedirs(os.path.join(core, "agents", "health"))
    open(os.path.join(core, "agents", "health", "agent.toml"), "w").write(
        'schema = 1\nid = "medicine"\nrepo = "testowner-os/health"\ntemplate = "alta-system/agents/health@v0.1.0"\n')
    man = {"modules": {"mytool": {"layer": "owner", "files": []}}}
    os.environ["ALTA_AGENT_TEMPLATE_DIRS"] = tpl
    env_link = os.environ.get("ALTA_LINK_DIR")
    os.environ["ALTA_LINK_DIR"] = os.path.join(tmp, "nolinks")

    def run():
        return check(core, eng, man, catalogue_roots=[cat])

    f, w = run()
    ok("clean core: owner module and filler scripts allowed, 0 FAIL 0 code WARN", not f and not any("code file" in x for x in w), (f, w))
    open(os.path.join(core, "scripts", "misc", "copied.sh"), "w").write(shared)
    f, w = run()
    ok("copy of an Engine file anywhere in core: FAIL", any("copied.sh is a copy of shared code (engine:scripts/run/shared.sh)" in x for x in f), f)
    os.unlink(os.path.join(core, "scripts", "misc", "copied.sh"))
    os.makedirs(os.path.join(core, "scripts", "run"))
    open(os.path.join(core, "scripts", "run", "shared.sh"), "w").write(shared.replace("line 3\n", "line three\n"))
    f, w = run()
    ok("near copy of the Engine file at the same path: FAIL", any("near copy of shared code" in x for x in f), f)
    shutil.rmtree(os.path.join(core, "scripts", "run"))
    open(os.path.join(core, "modules", "mytool", "tool.py"), "w").write("print('catalogue tool')\n")
    f, w = run()
    ok("copy of a catalogue file, even inside an owner module: FAIL", any("copy of shared code (" in x and "tool.py" in x for x in f), f)
    os.unlink(os.path.join(core, "modules", "mytool", "tool.py"))
    open(os.path.join(core, "scripts", "misc", "mine.py"), "w").write("print('custom, undeclared')\n")
    f, w = run()
    ok("undeclared owner code: WARN only (no FAIL)", not f and any("no owner module" in x and "scripts/misc/mine.py" in x for x in w), (f, w))
    ok("scripts/ outside the layout: WARN", any("core: scripts is outside the R-059 layout" in x for x in w), w)
    os.symlink(os.path.join(core, "scripts", "misc", "mine.py"), os.path.join(tmp, "mine-link"))
    os.makedirs(os.path.join(tmp, "nolinks"))
    os.symlink(os.path.join(core, "scripts", "misc", "mine.py"), os.path.join(tmp, "nolinks", "mine.py"))
    open(os.path.join(core, "overlays", "briefing", "hooks.toml"), "w").write(
        'schema = 1\ntool = "briefing"\ncontract_checked = { x = 1 }\n[hooks.x]\ncommand = ["mine.py"]\n')
    f, w = run()
    ok("owner code named by a hooks.toml command is declared (no WARN)", not any("no owner module" in x for x in w), w)
    open(os.path.join(core, "agents", "operator", "SOUL.md"), "w").write("copied\n")
    f, w = run()
    ok("form A folder with a non-filler entry: FAIL (via alta-hook check)", any("agent-operator" in x and "not a filler" in x for x in f), f)
    os.unlink(os.path.join(core, "agents", "operator", "SOUL.md"))
    open(os.path.join(core, "agents", "health", "agent.toml"), "a").write("[privacy]\npersonal_content = true\n")
    f, w = run()
    ok("personal_content = true in core: FAIL", any("personal_content = true" in x for x in f), f)
    open(os.path.join(core, "agents", "health", "agent.toml"), "w").write('schema = 1\nid = "medicine"\nrepo = "testowner-os/health"\n')
    open(os.path.join(core, "agents", "health", "SOUL.md"), "w").write("x\n")
    f, w = run()
    ok("pointer agent folder holding more than agent.toml: FAIL", any("agent.toml only" in x for x in f), f)
    ok("is_owner_core: alta.lock at root and not the Engine", is_owner_core(core, eng) and not is_owner_core(eng, eng))
    if env_link is None:
        os.environ.pop("ALTA_LINK_DIR", None)
    else:
        os.environ["ALTA_LINK_DIR"] = env_link
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"alta_core selftest: {sum(res)}/{len(res)} passed")
    return 0 if all(res) else 1


if __name__ == "__main__":
    if sys.argv[1:] == ["selftest"]:
        sys.exit(selftest())
    print(__doc__)
    sys.exit(64)
