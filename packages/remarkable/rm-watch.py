#!/usr/bin/env python3
"""rm-watch.py : detect documents changed on the reMarkable cloud since the last run.
Refreshes rmapi's tree cache (cheap: one root-hash call when nothing changed), diffs per-document hashes
against ~/.local/share/rm-watch/snapshot.json and prints one line per change:
  CHANGED <path> | NEW <path> | DELETED <id>
First run only records a baseline. Paths come from an id->path map built with `rmapi find` + `stat`, refreshed for unknown ids."""
import json, os, subprocess, re
def find_rmapi():   # rmapi: config "rmapi" key, else PATH, else the XDG user bin dir
    import json as _j, shutil as _s
    try:
        p = _j.load(open(os.path.expanduser("~/.config/remarkable/config.json"))).get("rmapi")
    except (OSError, ValueError, AttributeError):
        p = None
    if isinstance(p, str) and p:
        return os.path.expanduser(p)
    # the XDG user bin dir ($XDG_BIN_HOME, default <home>/.local/bin) is where rmapi's own install puts it, and
    # launchd/cron PATHs miss it: checked after PATH (the 0.2.0 behaviour)
    xdg = os.path.join(os.environ.get("XDG_BIN_HOME") or os.path.join(os.path.expanduser("~"), ".local", "bin"), "rmapi")
    return _s.which("rmapi") or (xdg if os.access(xdg, os.X_OK) else "rmapi")
RM = find_rmapi(); C = os.path.expanduser("~/Library/Caches/rmapi/tree.cache")
S = os.path.expanduser("~/.local/share/rm-watch"); os.makedirs(S, exist_ok=True)
SNAP, MAP = os.path.join(S, "snapshot.json"), os.path.join(S, "idmap.json")
run = lambda *a: subprocess.run([RM, *a], capture_output=True, text=True, timeout=120).stdout
run("ls", "/")                                            # sync tree cache
tree = json.load(open(C)); cur = {d["DocumentID"]: d["Hash"] for d in tree.get("Docs", []) if d.get("DocumentID")}
old = json.load(open(SNAP)) if os.path.exists(SNAP) else None
json.dump(cur, open(SNAP, "w"))
if old is None: print("BASELINE", len(cur)); raise SystemExit
changed = [i for i in cur if i in old and cur[i] != old[i]]; new = [i for i in cur if i not in old]; gone = [i for i in old if i not in cur]
if not (changed or new or gone): raise SystemExit
idmap = json.load(open(MAP)) if os.path.exists(MAP) else {}
if any(i not in idmap for i in changed + new):
    known = set(idmap.values())
    for line in run("find", "/").splitlines():
        m = re.match(r"\[f\] (.+)$", line)
        if not m or m[1] in known: continue
        sid = re.search(r'"ID":\s*"([^"]+)"', run("stat", m[1]))
        if sid: idmap[sid[1]] = m[1]
    json.dump(idmap, open(MAP, "w"))
own = lambda i: idmap.get(i, i).endswith("(propre)")   # agent redraws next to originals: never react to them
AW = os.path.join(S, "agent-writes.json")            # docs the agent itself wrote (rm-write-queue.py): skip once, within 30 min
import time
aw = json.load(open(AW)) if os.path.exists(AW) else {}
skip = {i for i, t in aw.items() if time.time() - t < 1800}
json.dump({i: t for i, t in aw.items() if i not in changed and time.time() - t < 1800}, open(AW, "w"))
for i in changed:
    if i in skip: continue
    print("CHANGED", idmap.get(i, i))   # the owner annotates redraws as feedback: keep CHANGED
for i in new:
    if not own(i): print("NEW", idmap.get(i, i))
for i in gone: print("DELETED", idmap.pop(i, i))
json.dump(idmap, open(MAP, "w"))
