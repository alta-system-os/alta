#!/usr/bin/env python3
"""tests/index-check.py [REPO]: read-only check of workflows.toml against the workflow folders (INTERFACE.md section 2).

FAIL: bad schema, a listed folder missing, module.toml id/kind/version not matching, dependencies in module.toml not
matching the index, a cycle, an install/check script missing, not executable or outside its folder, a package entry
incomplete, a folder at the root that looks like a workflow but is not listed. WARN: a package pin outside the version
range a workflow declares. Exit 0 = no FAIL. Python 3.11+ (tomllib), standard library only.
"""
import os
import re
import sys
import tomllib

ID_RE = re.compile(r"^[a-z][a-z0-9-]{0,40}$")
RESERVED = {"tests", "docs"}
fails = warns = 0


def fail(msg):
    global fails
    fails += 1
    print(f"FAIL {msg}")


def warn(msg):
    global warns
    warns += 1
    print(f"WARN {msg}")


def in_range(version, spec):
    """'>=0.1, <0.2' style range; True when unparsable (not this check's job)."""
    def key(v):
        return tuple(int(x) for x in v.split("."))
    try:
        v = key(version.lstrip("v"))
        for part in spec.split(","):
            m = re.fullmatch(r"\s*(>=|<=|<|>|==)\s*([0-9.]+)\s*", part)
            if not m:
                return True
            op, ref = m.group(1), key(m.group(2))
            ok = {">=": v >= ref, "<=": v <= ref, "<": v < ref, ">": v > ref, "==": v == ref}[op]
            if not ok:
                return False
        return True
    except ValueError:
        return True


def main(repo):
    index = tomllib.load(open(os.path.join(repo, "workflows.toml"), "rb"))
    if index.get("schema") != 1:
        fail("workflows.toml schema is not 1")
    wfs = index.get("workflows") or {}
    pkgs = index.get("packages") or {}
    if not isinstance(wfs, dict) or not wfs:
        fail("workflows.toml has no [workflows.<id>]")
        return
    for pid, p in pkgs.items():
        if not ID_RE.match(pid):
            fail(f"package id {pid!r} is not a valid id")
        for k in ("repo", "tag", "commit", "install", "check"):
            if not isinstance(p.get(k), str) or not p.get(k):
                fail(f"[packages.{pid}] {k} missing")
        if p.get("repo") and p["repo"] != f"alta-system/packages/{pid}":
            fail(f"[packages.{pid}] repo must be alta-system/packages/{pid}")
        if p.get("commit") and not re.fullmatch(r"[0-9a-f]{40}", p["commit"]):
            fail(f"[packages.{pid}] commit must be a full 40-hex SHA")
    for wid, w in wfs.items():
        if not ID_RE.match(wid) or wid in RESERVED:
            fail(f"workflow id {wid!r} is invalid or reserved")
            continue
        root = os.path.join(repo, wid)
        mt = os.path.join(root, "module.toml")
        if not os.path.isfile(mt):
            fail(f"{wid}: {wid}/module.toml missing")
            continue
        m = tomllib.load(open(mt, "rb"))
        if m.get("id") != wid or m.get("kind") != "workflow":
            fail(f"{wid}: module.toml id/kind must be {wid!r}/'workflow'")
        if m.get("version") != w.get("version"):
            fail(f"{wid}: index version {w.get('version')} != module.toml {m.get('version')}")
        if w.get("status") not in ("ready", "draft"):
            fail(f"{wid}: status must be ready or draft")
        if not isinstance(w.get("summary"), str) or not w["summary"]:
            fail(f"{wid}: summary missing")
        for key in ("requires", "packages", "apps", "agents"):
            if not isinstance(w.get(key), list) or not all(isinstance(x, str) for x in w[key]):
                fail(f"{wid}: {key} must be a list of ids")
        if sorted((m.get("workflows") or {}).keys()) != sorted(w.get("requires") or []):
            fail(f"{wid}: index requires {w.get('requires')} != module.toml [workflows] {sorted((m.get('workflows') or {}))}")
        if sorted((m.get("packages") or {}).keys()) != sorted(w.get("packages") or []):
            fail(f"{wid}: index packages {w.get('packages')} != module.toml [packages] {sorted((m.get('packages') or {}))}")
        for dep in w.get("requires") or []:
            if dep not in wfs:
                fail(f"{wid}: requires unknown workflow {dep}")
            elif w.get("status") == "ready" and wfs[dep].get("status") != "ready":
                fail(f"{wid}: ready but requires draft workflow {dep}")
        for pid in w.get("packages") or []:
            if pid not in pkgs:
                fail(f"{wid}: package {pid} has no [packages.{pid}] pin")
                continue
            spec = ((m.get("packages") or {}).get(pid) or {}).get("version", "")
            if spec and not in_range(pkgs[pid].get("tag", ""), spec):
                warn(f"{wid}: package {pid} pinned at {pkgs[pid].get('tag')}, module.toml wants {spec}")
        inst = m.get("install") or {}
        real_root = os.path.realpath(root)
        for action in ("script", "check"):
            rel = inst.get(action)
            target = os.path.realpath(os.path.join(root, rel)) if isinstance(rel, str) else ""
            if not target.startswith(real_root + os.sep) or not os.path.isfile(target) or not os.access(target, os.X_OK):
                fail(f"{wid}: [install] {action} missing, not executable or outside {wid}/")
        if not isinstance(inst.get("check_args", []), list):
            fail(f"{wid}: [install] check_args must be a list")
    # cycles
    state = {}

    def visit(n, path):
        if state.get(n) == 1:
            fail(f"dependency cycle: {' -> '.join(path + [n])}")
            return
        if state.get(n) == 2 or n not in wfs:
            return
        state[n] = 1
        for d in wfs[n].get("requires") or []:
            visit(d, path + [n])
        state[n] = 2

    for n in wfs:
        visit(n, [])
    # unlisted folders
    for name in sorted(os.listdir(repo)):
        if name.startswith(".") or name in RESERVED or name in wfs:
            continue
        if os.path.isfile(os.path.join(repo, name, "module.toml")):
            fail(f"folder {name}/ has a module.toml but is not listed in workflows.toml")
    print(f"OK index: {len(wfs)} workflows ({sum(1 for w in wfs.values() if w.get('status') == 'ready')} ready), "
          f"{len(pkgs)} packages")


if __name__ == "__main__":
    main(os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    print(f"END fail={fails} warn={warns}")
    sys.exit(1 if fails else 0)
