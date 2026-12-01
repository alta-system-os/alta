#!/usr/bin/env -S /usr/bin/python3 -I
"""state-watch.py [check|watch|selftest] [--json] [--dry-run] : main watches the STATE holder (rule R-043).

Watch matrix (architect/views.yaml holders.state): the STATE holder (Memory (core), element Earth) is controlled by
Wood = main. Memory's own automation checks the collections; this script checks Memory from the outside, so the
holder never only watches itself.

check (default, read-only):
  schema         `state-act check` exits 0 (state/collections.toml schema, source guard, backup scope).   FAIL if not
  memory-verify  the Memory agent's automation ("Memory · state verify") is installed, enabled, was evaluated or run
                 within max_age_h (default 26 h), its last run did not fail and it has no consecutive errors.   FAIL if not
  memory-index   the memory index job of the OpenClaw memory plugin (name prefix "Memory Dreaming") is enabled, ran
                 within max_age_h and its last run did not fail. Not installed = WARN (optional plugin).
  Automation list unreadable = FAIL automations-unreadable.
  Prints `OK|WARN|FAIL state-watch <name>: <detail>` per line, then `STATUS state-watch ok|warn|fail`. Exit 1 on FAIL.
watch (acting, run by main from the morning briefing): runs check; on any FAIL opens ONE Workboard card for main
  (P1, labels module:state,src:state-watch) unless a not-done card with label src:state-watch is open (unreadable
  board -> create: a duplicate is cheaper than a missed watch). --dry-run prints the card instead. Prints the check
  lines, then `CARD <id>|CARD open <id>|CARD dry-run|CARD none|CARD failed(<why>)`.
selftest: simulated misses of each line (no Gateway, no board).

Config (optional) ~/.config/alta/lifecycle.json key state_watch: {verify_job, index_job_prefix, max_age_h}.
Never sends messages, never edits state; the only write is `openclaw workboard create` in watch mode."""
import json, os, subprocess, sys, time

sys.dont_write_bytecode = True
HOME = os.path.expanduser("~")
ENV = dict(os.environ, PATH=f"{HOME}/.local/bin:{HOME}/.openclaw/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin")
DEFAULTS = {"verify_job": "Memory · state verify", "index_job_prefix": "Memory Dreaming", "max_age_h": 26}
LABEL = "src:state-watch"


def cfg(path=None):
    c = dict(DEFAULTS)
    try:
        c.update((json.load(open(path or os.path.join(HOME, ".config/alta/lifecycle.json"))) or {}).get("state_watch") or {})
    except (OSError, ValueError, AttributeError):
        pass
    return c


def js(out):
    if not out:
        return None
    i = min([x for x in (out.find("{"), out.find("[")) if x >= 0] or [-1])
    try:
        return json.loads(out[i:]) if i >= 0 else None
    except ValueError:
        return None


def run(cmd, timeout=30):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=ENV)
        return r.returncode, r.stdout + r.stderr
    except (OSError, subprocess.TimeoutExpired) as e:
        return 127, e.__class__.__name__


def state_act_path():
    p = os.path.join(HOME, ".local/bin/state-act")
    if os.path.exists(p):
        return p
    return os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))), "tools", "daemon-memory", "state-act")


def job_line(name, job, now_ms, max_age_h, missing_level):
    """(level, detail) for one automation. Activity = latest of last run and last trigger evaluation."""
    if not job:
        return missing_level, "automation not installed"
    if not job.get("enabled"):
        return "FAIL", "automation disabled"
    st = job.get("state") or {}
    last = max(st.get("lastRunAtMs") or job.get("lastRunAtMs") or 0, st.get("lastTriggerEvalAtMs") or 0)
    status = st.get("lastRunStatus") or job.get("lastRunStatus") or "-"
    errs = st.get("consecutiveErrors") or 0
    if status == "error" or errs:
        return "FAIL", f"last run {status}, {errs} consecutive errors"
    if not last:
        return "FAIL", "never ran"
    age_h = (now_ms - last) / 3.6e6
    if age_h > max_age_h:
        return "FAIL", f"no run or trigger evaluation for {age_h:.0f} h (max {max_age_h} h)"
    return "OK", f"last activity {age_h:.1f} h ago, last run {status}"


def check(c=None, now_ms=None, jobs=None, state_rc=None):
    """List of (level, name, detail). jobs/state_rc are injected by the selftest."""
    c = c or cfg()
    now_ms = now_ms or int(time.time() * 1000)
    rows = []
    if state_rc is None:
        state_rc, out = run([state_act_path(), "check"])
        tail = (out.strip().splitlines() or ["-"])[-1][:160]
    else:
        tail = "simulated"
    rows.append(("OK" if state_rc == 0 else "FAIL", "schema", f"state-act check exit {state_rc}: {tail}"))
    if jobs is None:
        rc, out = run(["openclaw", "automations", "list", "--all", "--json"])
        d = js(out) if rc == 0 else None
        jobs = d.get("jobs") if isinstance(d, dict) else None
    if not isinstance(jobs, list):
        rows.append(("FAIL", "automations-unreadable", "openclaw automations list --all --json gave no job list"))
        return rows
    verify = next((j for j in jobs if j.get("name") == c["verify_job"]), None)
    lvl, det = job_line(c["verify_job"], verify, now_ms, c["max_age_h"], "FAIL")
    rows.append((lvl, "memory-verify", f"\"{c['verify_job']}\": {det}"))
    index = next((j for j in jobs if (j.get("name") or "").startswith(c["index_job_prefix"])), None)
    lvl, det = job_line(c["index_job_prefix"], index, now_ms, c["max_age_h"], "WARN")
    rows.append((lvl, "memory-index", f"\"{(index or {}).get('name') or c['index_job_prefix']}\": {det}"))
    return rows


def verdict(rows):
    lv = {r[0] for r in rows}
    return "fail" if "FAIL" in lv else ("warn" if "WARN" in lv else "ok")


def open_card(lister=None):
    """Id of a not-done src:state-watch card, None when none, "?" when the board is unreadable."""
    cmd = ["openclaw", "workboard", "list", "--json"]
    out = lister(cmd) if lister else (lambda r: r[1] if r[0] == 0 else None)(run(cmd))
    d = js(out)
    cards = d.get("cards") if isinstance(d, dict) else d
    if not isinstance(cards, list):
        return "?"
    for k in cards:
        if k.get("status") != "done" and not k.get("archivedAt") and LABEL in (k.get("labels") or []):
            return k.get("id") or "?"
    return None


def watch(rows, dry=False, lister=None, runner=None):
    fails = [r for r in rows if r[0] == "FAIL"]
    if not fails:
        return "CARD none"
    existing = open_card(lister)
    if existing and existing != "?":
        return f"CARD open {existing}"
    title = "State watch: " + ", ".join(r[1] for r in fails) + " (Memory holder, R-043)"
    notes = ("Source: state-watch.py watch (watch matrix R-043: main is the controller of the STATE holder, Memory "
             "(core)). Failing lines: " + "; ".join(f"{r[1]}: {r[2]}" for r in fails) + ". Check the Memory agent "
             "(`openclaw automations runs <Memory · state verify id>`, `state-act verify`), fix or re-enable it, then "
             "close this card; later failures add no card while it is open.")
    cmd = ["openclaw", "workboard", "create", title, "--agent", "main", "--priority", "high",
           "--labels", f"module:state,{LABEL}", "--notes", notes, "--json"]
    if dry:
        return "CARD dry-run " + title
    out = runner(cmd) if runner else (lambda r: r[1] if r[0] == 0 else None)(run(cmd))
    if out is None:
        return "CARD failed(workboard create)"
    d = js(out) or {}
    cid = (d.get("card") or d).get("id") if isinstance(d, dict) else None
    return f"CARD {cid}" if cid else "CARD created(no id)"


def show(rows, as_json, extra=None):
    if as_json:
        print(json.dumps({"status": verdict(rows), "lines": [{"level": a, "name": b, "detail": c} for a, b, c in rows],
                          "card": extra}))
        return
    for a, b, c in rows:
        print(f"{a:<4} state-watch {b}: {c}")
    if extra:
        print(extra)
    print(f"STATUS state-watch {verdict(rows)}")


def selftest():
    bad = []

    def expect(what, got, want):
        if got != want:
            bad.append(f"{what}: got {got!r}, want {want!r}")
    now = 10_000 * 3600_000
    c = dict(DEFAULTS)
    fresh = {"enabled": True, "state": {"lastRunAtMs": now - 3600_000, "lastRunStatus": "ok", "consecutiveErrors": 0}}
    good = [dict(fresh, name=c["verify_job"]), dict(fresh, name="Memory Dreaming Promotion")]
    lv = lambda rows, n: next(r[0] for r in rows if r[1] == n)
    expect("all ok", verdict(check(c, now, good, 0)), "ok")
    # simulated misses, one per line
    expect("schema miss", lv(check(c, now, good, 2), "schema"), "FAIL")
    expect("verify missing", lv(check(c, now, good[1:], 0), "memory-verify"), "FAIL")
    expect("verify disabled", lv(check(c, now, [dict(good[0], enabled=False), good[1]], 0), "memory-verify"), "FAIL")
    stale = dict(good[0], state={"lastRunAtMs": now - 30 * 3600_000, "lastRunStatus": "ok"})
    expect("verify stale", lv(check(c, now, [stale, good[1]], 0), "memory-verify"), "FAIL")
    evald = dict(stale, state=dict(stale["state"], lastTriggerEvalAtMs=now - 3600_000))
    expect("verify quiet trigger eval counts", lv(check(c, now, [evald, good[1]], 0), "memory-verify"), "OK")
    err = dict(good[0], state={"lastRunAtMs": now, "lastRunStatus": "error", "consecutiveErrors": 2})
    expect("verify error", lv(check(c, now, [err, good[1]], 0), "memory-verify"), "FAIL")
    expect("index absent warn", lv(check(c, now, good[:1], 0), "memory-index"), "WARN")
    expect("index stale", lv(check(c, now, [good[0], dict(stale, name="Memory Dreaming Promotion")], 0), "memory-index"), "FAIL")
    expect("unreadable", check(c, now, "x", 0)[-1][1], "automations-unreadable")
    # watch: card made, deduped, dry-run, board unreadable -> create
    made = []
    runner = lambda cmd: (made.append(cmd), '{"card": {"id": "c-1"}}')[1]
    rows = check(c, now, good[1:], 0)
    expect("card made", watch(rows, lister=lambda _: '{"cards": []}', runner=runner), "CARD c-1")
    expect("card labels", made[-1][made[-1].index("--labels") + 1], "module:state,src:state-watch")
    expect("card agent", made[-1][made[-1].index("--agent") + 1], "main")
    open_b = json.dumps({"cards": [{"id": "c-0", "status": "todo", "labels": [LABEL]}]})
    expect("card dedup", watch(rows, lister=lambda _: open_b, runner=runner), "CARD open c-0")
    done_b = json.dumps({"cards": [{"id": "c-0", "status": "done", "labels": [LABEL]}]})
    expect("done card ignored", watch(rows, lister=lambda _: done_b, runner=runner), "CARD c-1")
    expect("unreadable board creates", watch(rows, lister=lambda _: "garbage", runner=runner), "CARD c-1")
    expect("dry-run", watch(rows, dry=True, lister=lambda _: '{"cards": []}').startswith("CARD dry-run"), True)
    expect("no fail no card", watch(check(c, now, good, 0), runner=runner), "CARD none")
    if bad:
        print("FAIL state-watch selftest: " + "; ".join(bad))
        return 1
    print("OK state-watch selftest (8 simulated misses, card dedup)")
    return 0


def main(argv):
    if "-h" in argv or "--help" in argv:
        print(__doc__)
        return 0
    verb = next((a for a in argv if not a.startswith("-")), "check")
    as_json, dry = "--json" in argv, "--dry-run" in argv
    if verb == "selftest":
        return selftest()
    if verb not in ("check", "watch"):
        print(f"unknown verb {verb} (check|watch|selftest)", file=sys.stderr)
        return 64
    rows = check()
    show(rows, as_json, watch(rows, dry=dry) if verb == "watch" else None)
    return 1 if verdict(rows) == "fail" else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
