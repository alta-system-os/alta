#!/usr/bin/env python3
"""rm-write-queue.py : queue agent handwriting additions to reMarkable docs during the day, apply them at night.

  add "<doc path>" "<line>" ["<line>" ...] [--color blue] [--reason "..."]   queue (never touches the tablet)
  list                                                                       show pending items
  apply [--quiet-min 45] [--report-dir DIR]                                  night run: apply pending items

apply skips a doc whose ModifiedClient is younger than --quiet-min minutes (the owner may be on it) and retries
next night. Each write goes through rm-append-lines.py --apply (backup, change check right before upload,
byte-for-byte verification). Written doc IDs go to ~/.local/share/rm-watch/agent-writes.json so the watcher
ignores the agent's own change. With --report-dir DIR (or $RM_REPORT_DIR), apply also appends its results to
DIR/night-report-<date>.md (the night of <date>, local time); without either, results are only printed.
Prints one line per item: APPLIED | DEFERRED <reason> | FAILED <reason>, or EMPTY."""
import sys, os, json, subprocess, datetime, argparse, time, fcntl
H = os.path.expanduser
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
Q = H("~/.local/share/rm-write-queue/queue.json"); RM = find_rmapi()
APPEND = os.path.join(os.path.dirname(os.path.realpath(__file__)), "rm-append-lines.py")   # sibling of this file
AW = H("~/.local/share/rm-watch/agent-writes.json")
now = lambda: datetime.datetime.now().astimezone()
def load(): return json.load(open(Q)) if os.path.exists(Q) else []
def save(q): json.dump(q, open(Q, "w"), ensure_ascii=False, indent=1)
def stat(doc):
    r = subprocess.run([RM, "stat", doc], capture_output=True, text=True, timeout=120)
    return json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip().startswith("{") else None
def report(lines, rdir):
    if not rdir:
        return
    d = now(); day = (d - datetime.timedelta(hours=12)).strftime("%Y-%m-%d")   # night of <day>
    os.makedirs(H(rdir), exist_ok=True)
    p = os.path.join(H(rdir), f"night-report-{day}.md")
    with open(p, "a") as f: f.write("\n## reMarkable writes (rm-write-queue)\n" + "\n".join(f"- {l}" for l in lines) + "\n")
ap = argparse.ArgumentParser(); ap.add_argument("cmd", choices=["add", "list", "apply"]); ap.add_argument("args", nargs="*")
ap.add_argument("--color", default="blue"); ap.add_argument("--reason", default=""); ap.add_argument("--quiet-min", type=int, default=45)
ap.add_argument("--report-dir", default=os.environ.get("RM_REPORT_DIR", ""))
a = ap.parse_args()
os.makedirs(os.path.dirname(Q), exist_ok=True)
lock = open(Q + ".lock", "w"); fcntl.flock(lock, fcntl.LOCK_EX)
q = load()
if a.cmd == "add":
    if len(a.args) < 2: sys.exit("usage: add <doc> <line> [...]")
    q.append({"doc": a.args[0], "lines": a.args[1:], "color": a.color, "reason": a.reason,
              "added": now().isoformat(timespec="minutes"), "status": "pending", "tries": 0})
    save(q); print("QUEUED", a.args[0], len(a.args) - 1, "line(s)")
elif a.cmd == "list":
    p = [i for i in q if i["status"] == "pending"]
    print("EMPTY" if not p else "\n".join(f'{i["added"]} {i["doc"]}: {" / ".join(i["lines"])}' for i in p))
else:
    pend = [i for i in q if i["status"] == "pending"]
    if not pend: print("EMPTY"); sys.exit(0)
    out = []; written = set()   # docs this run already wrote: their fresh ModifiedClient is our own edit, not the owner's
    for it in pend:
        it["tries"] += 1; st = stat(it["doc"])
        if not st: msg = f'FAILED {it["doc"]}: document not found'; it["status"] = "failed"
        else:
            mod = datetime.datetime.fromisoformat(st["ModifiedClient"].replace("Z", "+00:00"))
            age = (datetime.datetime.now(datetime.timezone.utc) - mod).total_seconds() / 60
            if age < a.quiet_min and it["doc"] not in written: msg = f'DEFERRED {it["doc"]}: edited {age:.0f} min ago'
            else:
                r = subprocess.run([APPEND, it["doc"], *it["lines"], "--color", it["color"], "--apply"],
                                   capture_output=True, text=True, timeout=900)
                if r.returncode == 0 and "VERIFIED" in r.stdout:
                    aw = json.load(open(AW)) if os.path.exists(AW) else {}
                    aw[st["ID"]] = time.time(); json.dump(aw, open(AW, "w"))
                    it["status"] = "applied"; it["applied"] = now().isoformat(timespec="minutes"); written.add(it["doc"])
                    msg = f'APPLIED {it["doc"]}: {" / ".join(it["lines"])}'
                else:
                    tail = (r.stdout + r.stderr).strip().splitlines()[-1:] or ["?"]
                    msg = f'FAILED {it["doc"]}: {tail[0]}'
                    if it["tries"] >= 3: it["status"] = "failed"
        print(msg); out.append(msg); save(q)
    report(out, a.report_dir)
