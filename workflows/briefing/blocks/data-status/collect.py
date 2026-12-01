#!/usr/bin/env -S /usr/bin/python3 -I
"""data-status block: Syncthing folder state (folders from `alta-hook param briefing syncthing_folders`) and new
recordings listed by the plaud CLI. Read-only; a missing tool leaves its part out."""
import argparse, json, os, re, shutil, subprocess, sys, urllib.request

a = argparse.ArgumentParser()
a.add_argument("--date", required=True); a.add_argument("--owner", default=""); a.add_argument("--params-json", default="{}")
o = a.parse_args()
p = json.loads(o.params_json or "{}")
items, missing = [], []


def out(argv, timeout=15):
    return subprocess.run(argv, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL, cwd="/tmp").stdout


hk = os.environ.get("ALTA_HOOK") or "alta-hook"
try:
    folders = [f for f in out([hk, "param", "briefing", "syncthing_folders"]).split() if re.match(r"^[a-z0-9-]+$", f)]
except Exception:
    folders = []
st = shutil.which("syncthing")
if folders and not st:
    missing.append("sync: syncthing not installed")
elif folders:
    key = out([st, "cli", "config", "gui", "apikey", "get"]).strip()
    for f in folders:
        try:
            req = urllib.request.Request(f"http://127.0.0.1:8384/rest/db/status?folder={f}", headers={"X-API-Key": key})
            d = json.load(urllib.request.urlopen(req, timeout=10))
            items.append({"kind": "sync", "text": f"sync {f} {d['state']} {d['localFiles']} / {d['globalFiles']} files, "
                                                  f"remaining {round(d['needBytes'] / 1e9, 1)} GB"})
        except Exception as e:
            missing.append(f"sync {f}: {e.__class__.__name__}")
pl = shutil.which("plaud")
if not pl:
    missing.append("recordings: plaud CLI not installed")
else:
    try:
        lines = [l.strip() for l in out([pl, "recent", "--days", str(int(p.get("plaud_days", 1)))], 30).splitlines()
                 if re.match(r"^\s+of_", l)]
        items += [{"kind": "recording", "text": l} for l in lines[: int(p.get("plaud_max", 10))]]
    except Exception as e:
        missing.append(f"recordings: {e.__class__.__name__}")
print(json.dumps({"items": items, "missing": missing}, ensure_ascii=False))
sys.exit(0 if items else 2)
