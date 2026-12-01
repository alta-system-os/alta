#!/usr/bin/env -S /usr/bin/python3 -I
"""ai-news block: runs the tool's ai-news.py (unchanged) and parses its lines. Read-only, public feeds only."""
import argparse, json, os, re, subprocess, sys

a = argparse.ArgumentParser()
a.add_argument("--date", required=True); a.add_argument("--owner", default=""); a.add_argument("--params-json", default="{}")
o = a.parse_args()
p = json.loads(o.params_json or "{}")
news = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))), "ai-news.py")
r = subprocess.run([sys.executable, "-I", news, str(int(p.get("hours", 30)))], capture_output=True, text=True,
                   timeout=55, stdin=subprocess.DEVNULL)
if r.returncode != 0:
    print((r.stderr.strip().splitlines() or ["ai-news.py failed"])[-1], file=sys.stderr); sys.exit(1)
items, unavailable = [], []
LINE = re.compile(r"^- \[(?P<when>[^\]]*)\] \((?P<src>[^)]*)\) (?P<title>.*?)(?: \| (?P<link>\S*))?$")
for l in r.stdout.splitlines()[: int(p.get("max_lines", 40))]:
    if l.startswith("# "):
        unavailable.append(l[2:].strip()); continue
    m = LINE.match(l)
    if m:
        items.append({"text": l[2:], "when": m["when"], "source": m["src"], "title": m["title"], "link": m["link"] or ""})
print(json.dumps({"items": items, "unavailable": unavailable}, ensure_ascii=False))
sys.exit(0 if items else 2)
