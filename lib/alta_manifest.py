"""alta_manifest (salvaged from Engine kuro/2026-11-25-owner-manifest-list, Kuro): load an owner MANIFEST.yaml and return it in the Engine's mapping form, whatever its layout.

Two layouts exist in owner OS repos:
  - mapping (Engine template, {{OWNER_NAME}}'s OS repo):
        modules: {X: {files, check: [cmd], automations: [{id, name}], skills, launchagents,
                      used_by: {key: [users]}, status, layer, ...}}
  - list (older owner repos, e.g. {{OWNER_PEER_SLUG}}-os-core):
        modules: [{name: X, files, checks: [cmd], automations: [automation names], used_by: ["kind:...", ...],
                   skills, launchagents, outputs, uses, playbook, status, ...}]

load(repo) returns (doc, warns). `doc` is the parsed MANIFEST with `modules` always a mapping name -> entry:
  - list entries are keyed by `name` (the key is dropped from the entry; a missing or duplicate name is a WARN and
    the entry is skipped / the first one kept);
  - `checks` becomes `check` (an entry that has both keeps `check` and reports a WARN);
  - automations given as names (either layout) become {id, name}, resolved by the `name` field of the owner's
    automations/*.json export; an unresolved name becomes {id: None, name} with a WARN (never a crash), an ambiguous
    one takes the first id in sorted order with a WARN;
  - a flat `used_by` list (list layout) cannot be keyed by file, so it moves to `used_by_flat` and `used_by` becomes
    {}: callers compare it against the union of the dependency map entries of the module's files and skills
    (used_by_drift);
  - check commands of the list layout were always run from the owner repo (its own checker: cwd = repo, and its
    checks use repo-relative paths such as `test -f architect/ARCHITECT.md`), while the Engine runs mapping-layout
    checks from /tmp. doc["check_cwd"] says which: "repo" for the list layout, "/tmp" for the mapping layout, unless the
    MANIFEST sets a top-level `check_cwd: repo | /tmp` itself;
  - every other key is kept as is. doc["_layout"] is "mapping" or "list" (absent modules: "mapping").
`warns` is a list of (module name or None, message). Nothing is written. Python 3.9 compatible, stdlib only
(PyYAML when importable, else /usr/bin/ruby -ryaml as the other Engine tools)."""
import glob
import json
import os
import subprocess

# depmap.py key kinds: used_by entries of another kind (agent:main, ...) are not generated, so never compared.
DEPMAP_KINDS = ("script", "skill", "automation", "hook", "memory-config", "launchagent", "openclaw-config")
SCRIPT_DIRS = ("agents", "scripts", "tools", "views")   # = alta-os-check SCRIPT_TOPS (folder layout, R-038 point 13)


class ManifestError(Exception):
    """MANIFEST.yaml exists but does not parse, or its top level / modules has an unknown shape."""


def parse_yaml(path):
    """Raw parsed YAML document ({} for an empty file). Raises ManifestError when it does not parse."""
    try:
        import yaml  # type: ignore
    except ImportError:
        yaml = None
    if yaml is not None:
        try:
            with open(path, encoding="utf-8") as f:
                return yaml.safe_load(f) or {}
        except Exception as e:  # yaml.YAMLError, OSError
            raise ManifestError(f"{path} does not parse: {e}")
    r = subprocess.run(["/usr/bin/ruby", "-ryaml", "-rjson", "-e", "puts JSON.dump(YAML.load_file(ARGV[0]))", path],
                       capture_output=True, text=True)
    if r.returncode:
        raise ManifestError(f"{path} does not parse: " + r.stderr.strip()[-300:])
    d = json.loads(r.stdout) if r.stdout.strip() else None
    return {} if d is None or d is False else d   # ruby loads an empty file as false


def automation_index(repo):
    """{automation name: sorted [ids]} from <repo>/automations/*.json (unreadable files are skipped)."""
    idx = {}
    for p in sorted(glob.glob(os.path.join(repo, "automations", "*.json"))):
        try:
            with open(p, encoding="utf-8") as f:
                a = json.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(a, dict) and a.get("id") and a.get("name"):
            idx.setdefault(a["name"], []).append(a["id"])
    return {k: sorted(v) for k, v in idx.items()}


def _automations(items, idx, mod, warns):
    out = []
    for a in items or []:
        if isinstance(a, dict):
            if not a.get("id") and a.get("name"):
                a = dict(a, **_resolve(a["name"], idx, mod, warns))
            out.append(a)
        elif isinstance(a, str):
            out.append(_resolve(a, idx, mod, warns))
        else:
            warns.append((mod, f"automations entry {a!r} is neither a name nor an {{id, name}} mapping (ignored)"))
    return out


def _resolve(name, idx, mod, warns):
    ids = idx.get(name) or []
    if not ids:
        warns.append((mod, f"automation '{name}' not found by name in automations/ (deleted or renamed? "
                           "run scripts/export-automations.sh)"))
        return {"id": None, "name": name}
    if len(ids) > 1:
        warns.append((mod, f"automation name '{name}' is ambiguous ({len(ids)} exports: {', '.join(ids)}); "
                           f"using {ids[0]}"))
    return {"id": ids[0], "name": name}


def _entry(m, mod, idx, warns):
    e = dict(m)
    if "checks" in e:
        if "check" in e:
            warns.append((mod, "both `check` and `checks` are set: `check` is used"))
            e.pop("checks")
        else:
            e["check"] = e.pop("checks")
    if "automations" in e:
        e["automations"] = _automations(e.get("automations"), idx, mod, warns)
    ub = e.get("used_by")
    if isinstance(ub, list):
        e["used_by_flat"] = [str(x) for x in ub]
        e["used_by"] = {}
    elif ub is not None and not isinstance(ub, dict):
        warns.append((mod, f"used_by has an unknown shape ({type(ub).__name__}): ignored"))
        e["used_by"] = {}
    return e


def normalize(raw, repo, idx=None):
    """(doc, warns): see the module docstring. `raw` is the parsed MANIFEST, `repo` the owner OS repo."""
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise ManifestError(f"MANIFEST.yaml top level is a {type(raw).__name__}, expected a mapping")
    idx = automation_index(repo) if idx is None else idx
    doc, warns = dict(raw), []
    mods = raw.get("modules")
    out = {}
    if mods is None:
        doc["_layout"] = "mapping"
    elif isinstance(mods, dict):
        doc["_layout"] = "mapping"
        for name, m in mods.items():
            out[name] = _entry(m or {}, name, idx, warns) if isinstance(m, dict) else m
    elif isinstance(mods, list):
        doc["_layout"] = "list"
        for i, m in enumerate(mods):
            if not isinstance(m, dict) or not m.get("name"):
                warns.append((None, f"modules[{i}] has no name: skipped"))
                continue
            name = str(m["name"])
            if name in out:
                warns.append((name, f"module {name} listed twice (modules[{i}] ignored)"))
                continue
            e = dict(m)
            e.pop("name")
            out[name] = _entry(e, name, idx, warns)
    else:
        raise ManifestError(f"MANIFEST.yaml modules is a {type(mods).__name__}, expected a mapping or a list")
    doc["modules"] = out
    cwd = raw.get("check_cwd")
    if cwd not in (None, "repo", "/tmp"):
        warns.append((None, f"MANIFEST.yaml check_cwd must be repo or /tmp, found {cwd!r}: using the layout default"))
        cwd = None
    doc["check_cwd"] = cwd or ("repo" if doc["_layout"] == "list" else "/tmp")
    return doc, warns


def load(repo, path=None):
    """(doc, warns) for <repo>/MANIFEST.yaml (or `path`). Raises ManifestError; a missing file raises OSError."""
    p = path or os.path.join(repo, "MANIFEST.yaml")
    if not os.path.isfile(p):
        raise FileNotFoundError(p)
    return normalize(parse_yaml(p), repo)


def modules(repo, path=None):
    """Just the normalised modules mapping ({} when MANIFEST.yaml is absent). Raises ManifestError."""
    try:
        return load(repo, path)[0]["modules"]
    except FileNotFoundError:
        return {}


def depmap_key(rel):
    """depmap key of a repo-relative module file (`script:<basename>` for scripts), else None."""
    parts = rel.split("/")
    if parts[0] in SCRIPT_DIRS and len(parts) >= 2:
        return "script:" + parts[-1]
    return None


def module_keys(m):
    """depmap keys owned by a normalised module: its scripts and its skills."""
    keys = [k for k in (depmap_key(f) for f in m.get("files") or []) if k]
    keys += ["skill:" + s for s in m.get("skills") or []]
    return sorted(set(keys))


def used_by_drift(m, fresh):
    """For a list-layout module (used_by_flat): (missing, extra) against the union of `fresh` depmap entries of the
    module's files and skills. The module's own files and skills are neutral on both sides (references between them
    are not users, and a module may list them). Only depmap kinds are
    compared (agent:<id> and other hand-written kinds are kept as is). None when nothing can be compared."""
    if "used_by_flat" not in m:
        return None
    own = module_keys(m)
    known = [k for k in own if k in fresh]
    if not known:
        return None
    union = set()
    for k in known:
        union.update(fresh[k])
    union -= set(own)
    declared = {u for u in m["used_by_flat"] if u.split(":", 1)[0] in DEPMAP_KINDS} - set(own)
    return sorted(union - declared), sorted(declared - union)


if __name__ == "__main__":
    import sys
    sys.dont_write_bytecode = True
    d, w = load(sys.argv[1] if len(sys.argv) > 1 else ".")
    print(json.dumps({"layout": d["_layout"], "modules": d["modules"], "warns": w}, indent=1, ensure_ascii=False,
                     default=str))
