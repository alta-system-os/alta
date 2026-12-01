#!/usr/bin/env -S /usr/bin/python3 -I
"""attend-owner block: Workboard cards labelled wait:<owner> that are not done (read-only `openclaw workboard list`)."""
import argparse, json, re, shutil, subprocess, sys

a = argparse.ArgumentParser()
a.add_argument("--date", required=True); a.add_argument("--owner", required=True); a.add_argument("--params-json", default="{}")
o = a.parse_args()
p = json.loads(o.params_json or "{}")
if not re.match(r"^[a-z0-9]+$", o.owner):
    print("bad owner slug", file=sys.stderr); sys.exit(1)
oc = shutil.which("openclaw")
if not oc:
    print("openclaw not installed", file=sys.stderr); sys.exit(1)
r = subprocess.run([oc, "workboard", "list", "--json"], capture_output=True, text=True, timeout=40,
                   stdin=subprocess.DEVNULL, cwd="/tmp")
raw = r.stdout
if r.returncode != 0 or "{" not in raw:
    print((r.stderr.strip().splitlines() or ["workboard list failed"])[-1], file=sys.stderr); sys.exit(1)
cards = json.loads(raw[raw.index("{"):]).get("cards") or []
label = f"wait:{o.owner}"
PRI = {"urgent": "P0", "high": "P1", "normal": "P2", "low": "P3"}
sel = [c for c in cards if label in (c.get("labels") or []) and c.get("status") not in ("done",)]
sel.sort(key=lambda c: (PRI.get(c.get("priority"), "P2"), -int(c.get("updatedAt") or 0)))
items = []
for c in sel[: int(p.get("max_items", 15))]:
    pr = PRI.get(c.get("priority"), "P2")
    t = (c.get("title") or "").strip()
    items.append({"text": f"[{pr}] {t} ({c.get('status')})", "id": c.get("id", ""), "status": c.get("status", ""),
                  "priority": pr, "title": t})
print(json.dumps({"label": label, "items": items, "more": max(0, len(sel) - len(items))}, ensure_ascii=False))
sys.exit(0 if items else 2)
