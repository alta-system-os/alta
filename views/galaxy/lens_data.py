"""Lens data of the live Alta Map: the Body lens (who does what, the five phases) and the Cycles lens (when the
system beats), built from the same system-map.json as the galaxy page (alta.map/1) plus the rhythm clock.

- Body: the centre model (Hetu): the Daemon (Earth) at the centre, the four core agents on one orbit by their phase,
  every installed module placed in the phase of its `cycle.element` (architect/views.yaml), with its organ, slot and
  `why` as the explanatory layer. Links: sheng (generating) around the ring, ke (controlling) across it. The watch
  matrix (`holders` / `watched_by`) is checked against the ke and sheng cycles: a controller in the reversed direction
  is `wu`, any other phase is `mismatch`, a controller whose own automations fail is `weak` (control not running),
  and a measured control that overacts is `cheng` (control_signals: the controller holds a lot AND the controlled
  phase stalls, both over 7 days, from the local journals; no journal = not measured, nothing is guessed).
- Cycles: the 24 h clock in twelve two-hour slots (job first, organ second), every enabled automation at its daily
  times, the faster ones as background beats, module slots from views.yaml, and the rhythm (cycle day, next
  checkpoints). The moon only sets the review cadence; the adaptive-cycle phase is read from real events, not dates.
Stdlib only; no owner value lives here.
"""
import json
import os
import re
import subprocess
import time
from datetime import datetime, timedelta

PHASES = ("Wood", "Fire", "Earth", "Metal", "Water")
SHENG = {"Wood": "Fire", "Fire": "Earth", "Earth": "Metal", "Metal": "Water", "Water": "Wood"}     # mother -> child
KE = {"Wood": "Earth", "Earth": "Water", "Water": "Fire", "Fire": "Metal", "Metal": "Wood"}       # controller -> controlled
SLOTS = ((7, "ingest"), (9, "index"), (11, "peak execution"), (13, "quality"), (15, "queues and disk"),
         (17, "reserves"), (19, "security"), (21, "coordinate"), (23, "decide and repair"), (1, "plan and consolidate"),
         (3, "consolidate"), (5, "clean"))
ORGANS = {7: ("Stomach", "Earth"), 9: ("Spleen", "Earth"), 11: ("Heart", "Fire"), 13: ("Small intestine", "Fire"),
          15: ("Bladder", "Water"), 17: ("Kidney", "Water"), 19: ("Pericardium", "Fire"), 21: ("Triple burner", "Fire"),
          23: ("Gall bladder", "Wood"), 1: ("Liver", "Wood"), 3: ("Lung", "Metal"), 5: ("Large intestine", "Metal")}
DISCLAIMER = "A metaphor for system tasks, not health advice."


def controller_of(e):
    return next((k for k, v in KE.items() if v == e), None)


def mother_of(e):
    return next((k for k, v in SHENG.items() if v == e), None)


def git(repo, *args, timeout=10):
    try:
        r = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, timeout=timeout,
                           stdin=subprocess.DEVNULL)
        return r.stdout.strip() if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def activity(repo, mods):
    """Git activity of the OS repo: HEAD, build/* branches (name, last commit time, subject) and the last commit
    time of each MANIFEST module's files. Read only; {} when the folder is not a git checkout."""
    if not repo or git(repo, "rev-parse", "--is-inside-work-tree") != "true":
        return {}
    out = {"head": git(repo, "rev-parse", "--short", "HEAD"), "branches": [], "modules": {}}
    # every ref, remote-tracking included: an engine install is a detached checkout that never merges locally
    n = git(repo, "rev-list", "--count", "--merges", "--since=7.days.ago", "--all")
    out["merges_7d"] = int(n) if n and n.isdigit() else None
    refs = git(repo, "for-each-ref", "--sort=-committerdate", "--format=%(refname:short)\t%(committerdate:iso-strict)\t%(subject)",
               "refs/heads/build/") or ""
    for line in refs.splitlines()[:12]:
        parts = line.split("\t", 2)
        if len(parts) == 3:
            out["branches"].append({"name": parts[0], "at": parts[1], "subject": parts[2][:120]})
    for mid, mm in (mods or {}).items():
        files = [f for f in (mm or {}).get("files") or [] if isinstance(f, str) and not f.startswith(("~", "/"))]
        if files:
            at = git(repo, "log", "-1", "--format=%cI", "--", *files)
            if at:
                out["modules"][mid] = at
    return out


CHENG_WINDOW_S = 7 * 86400
CHENG_DEFAULTS = {"gate_wait_days": 3, "gate_waiting": 2,          # Metal > Wood: build branches held at the gate
                  "over_budget_share": 0.25, "guardian_holds": 3,   # Water > Fire: Operator suppressed or held back
                  "busy_share": 0.3, "reviews_missed": 2,           # Fire > Metal: firefighting while reviews are missed
                  "heavy_low_ram": 3}                               # Wood > Earth: builds starving the memory
CHENG_PAIRS = (("Metal", "Wood", "Reviewer over Architect"), ("Water", "Fire", "Guardian over Operator"),
               ("Fire", "Metal", "Operator over Reviewer"), ("Wood", "Earth", "builds over the Daemon's memory"),
               ("Earth", "Water", "Daemon over Guardian"))


def read_jsonl(path, since_s, tail_bytes=4 << 20):
    """Records of a JSON-lines journal newer than since_s (ts_s, else an ISO ts), from the file's tail only. None when
    the file does not exist (not measured), [] when it has nothing in the window."""
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - tail_bytes))
            raw = f.read().decode("utf-8", "replace")
    except OSError:
        return None
    out = []
    for line in raw.splitlines()[1 if size > tail_bytes else 0:]:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if not isinstance(r, dict):
            continue
        t = r.get("ts_s")
        if not isinstance(t, (int, float)) and isinstance(r.get("ts"), str):
            try:
                t = datetime.strptime(r["ts"], "%Y-%m-%dT%H:%M:%S%z").timestamp()
            except ValueError:
                t = None
        if isinstance(t, (int, float)) and t >= since_s:
            out.append(r)
    return out


def control_signals(life, reviewer_dir, act, autos, now_s=None, cfg=None):
    """Cheng (a control that overacts), per ke pair, over the last 7 days. A pair is `cheng` only when BOTH signals
    pass their limit: the controller's pressure (it holds a lot) and the controlled phase's stagnation (it stalls),
    so a strict but useful control is not flagged. `unmeasured` when a journal is missing: nothing is guessed.
    Journals (read only, counts only, never a message): <life>/pulse.jsonl (the pulse, every 15 min),
    <life>/guardian/actions.jsonl (Guardian ledger), <life>/operator/actions.jsonl, <reviewer_dir>/<date>/ (one per
    daily review), the OS repo's build/* branches and merges (git). Limits: CHENG_DEFAULTS, overridden by the
    "cheng" key of lifecycle.json."""
    now_s = now_s or time.time()
    lim = dict(CHENG_DEFAULTS, **{k: v for k, v in (cfg or {}).items() if k in CHENG_DEFAULTS and isinstance(v, (int, float))})
    since = now_s - CHENG_WINDOW_S
    pulse_p = os.path.join(life, "pulse.jsonl")
    pulses = read_jsonl(pulse_p, since)
    autos = [a for a in autos or [] if a.get("enabled")]
    stalled = lambda pred: [a for a in autos if pred(a) and a.get("state") in ("error", "warn")]
    out = []

    def sig(value, limit, text, src):
        return {"value": value, "limit": limit, "text": text, "src": src, "unit": "share" if text.startswith("share") else "count",
                "over": None if value is None else value >= limit}

    for ctl, ctd, who in CHENG_PAIRS:
        pr = st = None
        if (ctl, ctd) == ("Metal", "Wood"):
            br, merges = (act or {}).get("branches"), (act or {}).get("merges_7d")
            if br is not None and act:
                old = 0
                for b in br:
                    try:
                        if now_s - datetime.fromisoformat(b["at"]).timestamp() > lim["gate_wait_days"] * 86400:
                            old += 1
                    except (KeyError, ValueError, TypeError):
                        pass
                pr = sig(old, lim["gate_waiting"], "build branches waiting at the merge gate for more than %d days"
                         % lim["gate_wait_days"], "git: refs/heads/build/*")
            # stalls only when work is waiting and none passes: no build branch = nothing held, not a stall
            waiting = bool(br)
            st = sig(None if merges is None else (1 if merges == 0 and waiting else 0), 1,
                     "merges not readable (no git checkout)" if merges is None
                     else "no merge in 7 days while build branches wait" if merges == 0 and waiting
                     else "no build branch waiting" if not waiting else "%d merges in 7 days" % merges,
                     "git: rev-list --merges --all")
        elif (ctl, ctd) == ("Water", "Fire"):
            g = read_jsonl(os.path.join(life, "guardian", "actions.jsonl"), since)
            over = sum(1 for r in pulses or [] if ((r.get("escalation") or {}).get("budget") or {}).get("over"))
            holds = None if g is None else sum(1 for r in g if (r.get("verb") == "set-budget" and r.get("marker") == "DONE")
                                               or r.get("verb") == "defer" or (r.get("verb") == "veto-delete" and r.get("marker") == "REFUSE"))
            if pulses:
                share = round(over / len(pulses), 2)
                pr = sig(share, lim["over_budget_share"], "share of pulses with the Operator over budget (suppressed)"
                         + ("" if holds is None else "; %d Guardian holds (budget lowered, card deferred, delete refused)" % holds),
                         "lifecycle/pulse.jsonl, lifecycle/guardian/actions.jsonl")
                if holds is not None and holds >= lim["guardian_holds"]:
                    pr["over"] = True
            elif holds is not None:
                pr = sig(holds, lim["guardian_holds"], "Guardian holds (budget lowered, card deferred, delete refused)",
                         "lifecycle/guardian/actions.jsonl")
            bad = stalled(lambda a: a.get("agent") == "operator")
            st = sig(len(bad), 1, "Operator automations failing or overdue now", "automations")
        elif (ctl, ctd) == ("Fire", "Metal"):
            if pulses:
                busy = sum(1 for r in pulses if r.get("anomalies"))
                pr = sig(round(busy / len(pulses), 2), lim["busy_share"], "share of pulses with an open anomaly (the "
                         "Operator is firefighting)", "lifecycle/pulse.jsonl")
            if os.path.isdir(reviewer_dir):
                days = [(datetime.fromtimestamp(now_s) - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(1, 8)]
                missed = sum(1 for d in days if not os.path.isdir(os.path.join(reviewer_dir, d)))
                st = sig(missed, lim["reviews_missed"], "daily reviews missed in the last 7 days", "reviewer/<date>/")
        elif (ctl, ctd) == ("Wood", "Earth"):
            if pulses:
                hl = sum(1 for r in pulses if (r.get("vitals") or {}).get("heavy")
                         and any(str(x).startswith("ram-low") for x in r.get("anomalies") or []))
                pr = sig(hl, lim["heavy_low_ram"], "pulses with a heavy job running while RAM is low", "lifecycle/pulse.jsonl")
            bad = stalled(lambda a: a.get("agent") in (None, "main"))
            st = sig(len(bad), 1, "the Daemon's own automations (memory) failing or overdue now", "automations")
        state = "unmeasured" if not pr or not st or pr["over"] is None or st["over"] is None else \
            ("cheng" if pr["over"] and st["over"] else "ok")
        out.append({"controller": ctl, "controlled": ctd, "who": who, "state": state, "pressure": pr, "stagnation": st})
    return {"window_days": 7, "pulses": None if pulses is None else len(pulses), "pairs": out, "limits": lim}


def slot_ranges(slot):
    """Two-hour slot starts named in a views.yaml slot string ("05-07 + 21-23" -> [5, 21])."""
    out = []
    for a, b in re.findall(r"\b(\d{2})-(\d{2})\b", str(slot or "")):
        a, b = int(a), int(b)
        if 0 <= a < 24 and 0 <= b <= 24:
            h = a
            while True:
                out.append(h if h % 2 else (h - 1) % 24)
                h = (h + 2) % 24
                if h == b or len(out) > 12:
                    break
    return sorted(set(out))


def owner_installs(m):
    owner = (m.get("generated_on") or {}).get("owner")
    return [r for r in m.get("installs", []) if r.get("owner") == owner and r.get("state") != "available"]


def core_modules(galaxy):
    """{agent id: [module ids]} as the galaxy page folds them into each core agent's star."""
    out = {}
    for g in (galaxy or {}).get("galaxies") or []:
        for ca in ((g.get("brain") or {}).get("core") or []):
            out[ca.get("agent")] = [x["id"] for x in ((ca.get("map") or {}).get("modules") or [])
                                    if not str(x.get("id", "")).startswith("core ")]
        break
    return out


# The imbalance gauge (Body, at the centre): the open gaps of the system, weighted, each carried by a phase. A little
# remainder is normal (a system with no open gap at all is usually one that measures nothing), so the gauge shows a
# zone, not a target of zero. Weights and zone limits: IMBALANCE_DEFAULTS, overridden by the "imbalance" key of
# ~/.config/alta/lifecycle.json.
IMBALANCE_WEIGHTS = {"cheng": 3, "wu": 3, "weak": 2, "mismatch": 1, "unwatched": 1, "module": 2, "automation": 1,
                     "orphan": 2, "mock": 0.5}
IMBALANCE_DEFAULTS = {"calm": 6, "tense": 15, "mock_cap": 3}   # elements without a source weigh at most mock_cap
IMBALANCE_KINDS = {"cheng": "control overacts", "wu": "control runs backwards", "weak": "control not running",
                   "mismatch": "watched against the cycles", "unwatched": "nobody watches it",
                   "module": "module not healthy", "automation": "automation failing", "orphan": "runs with no module",
                   "mock": "shown without a source"}


def imbalance(forces, daemon, modules, checks, control, orphans, mocks, cfg=None):
    """The gauge: every open gap as {kind, phase, weight, text}, the total, its share per phase and its zone
    (calm / tense / out of balance). Counts only what the map already measured; nothing is guessed."""
    w = dict(IMBALANCE_WEIGHTS, **{k: v for k, v in ((cfg or {}).get("weights") or {}).items()
                                   if k in IMBALANCE_WEIGHTS and isinstance(v, (int, float))})
    lim = dict(IMBALANCE_DEFAULTS, **{k: v for k, v in (cfg or {}).items() if k in IMBALANCE_DEFAULTS and isinstance(v, (int, float))})
    items = []

    def add(kind, phase, text, n=1):
        items.append({"kind": kind, "label": IMBALANCE_KINDS[kind], "phase": phase if phase in PHASES else None,
                      "weight": round(w[kind] * n, 2), "text": text})

    for c in checks:
        for i in c["issues"]:
            if i["kind"] == "cheng":
                continue                 # counted once per pair below
            add(i["kind"], c["phase"], "%s (%s): %s" % (c["function"], c.get("holder") or c["phase"], i["text"]))
    for p in (control or {}).get("pairs") or []:
        if p.get("state") == "cheng":
            add("cheng", p["controller"], "%s → %s (%s): %s while %s" % (p["controller"], p["controlled"], p["who"],
                p["pressure"]["text"], p["stagnation"]["text"]))
    for md in modules:
        if md["state"] in ("degraded", "incomplete", "unknown"):
            add("module", md["phase"], "%s is %s" % (md["id"], md["state"]))
        if md["failing"]:
            add("automation", md["phase"], "%s: %d automation(s) failing" % (md["id"], md["failing"]), md["failing"])
    for f in forces:
        if f["failing"]:
            add("automation", f["phase"], "%s: %d of its own automation(s) failing" % (f["name"], f["failing"]), f["failing"])
    if daemon.get("failing"):
        add("automation", "Earth", "%s: %d of its own automation(s) failing" % (daemon["name"], daemon["failing"]),
            daemon["failing"])
    for o in orphans:
        add("orphan", o.get("phase"), "%s: %s" % (o["name"], o["orphan"]))
    if mocks:
        add("mock", None, "%d element(s) on the map have no source (MAQUETTE)" % mocks, mocks)
        items[-1]["weight"] = min(items[-1]["weight"], lim["mock_cap"])
    total = round(sum(i["weight"] for i in items), 1)
    share = {}
    for i in items:
        k = i["phase"] or "none"
        share[k] = round(share.get(k, 0) + i["weight"], 2)
    zone = "calm" if total <= lim["calm"] else "tense" if total <= lim["tense"] else "out of balance"
    return {"total": total, "zone": zone, "limits": lim, "share": share, "items": items,
            "note": "A little remainder is normal: the aim is the calm zone, not zero."}


def body(m, galaxy, daemon_name, cfg=None):
    autos = m.get("automations") or []
    by_agent_err = {}
    for a in autos:
        if a.get("enabled") and a.get("state") == "error":
            by_agent_err[a.get("agent")] = by_agent_err.get(a.get("agent"), 0) + 1
    folded = core_modules(galaxy)
    holder_of = {mid: aid for aid, mids in folded.items() for mid in mids}
    act = (m.get("activity") or {}).get("modules") or {}
    forces = []
    for ca in m.get("core_agents", []):
        forces.append({"id": ca["id"], "name": ca["display_name"].replace(" (core)", ""), "phase": ca.get("element"),
                       "function": ca.get("function"), "prov": ca.get("prov"),
                       "state": "running" if ca.get("prov") == "measured" else ("missing" if ca.get("prov") == "mock" else "declared"),
                       "automations": sum(1 for a in autos if a.get("agent") == ca["id"] and a.get("enabled")),
                       "failing": by_agent_err.get(ca["id"], 0)})
    modules = []
    for r in owner_installs(m):
        mid = r["module"]
        v = (m.get("views") or {}).get(mid) or {}
        cyc = v.get("cycle") if isinstance(v.get("cycle"), dict) else {}
        el = cyc.get("element") if cyc.get("element") in PHASES else None
        mine = [a for a in autos if a.get("module") == mid and a.get("enabled")]
        modules.append({"id": mid, "state": r.get("state"), "prov": r.get("prov"), "phase": el,
                        "organ": v.get("organ"), "slot": cyc.get("slot"), "why": v.get("why"),
                        "galaxy": v.get("galaxy"), "holder": holder_of.get(mid),
                        "automations": len(mine), "failing": sum(1 for a in mine if a.get("state") == "error"),
                        "changed": act.get(mid), "src": (v.get("src") or r.get("src"))})
    checks = []
    agents_by_phase = {f["phase"]: f for f in forces}
    for fn, h in sorted((m.get("holders") or {}).items()):
        e = h.get("element")
        if e not in PHASES:
            continue
        w = h.get("watched_by") or {}
        c, mo = (w.get("controller") or {}), (w.get("mother") or {})
        want_c, want_m = controller_of(e), mother_of(e)
        row = {"function": fn, "holder": h.get("holder"), "phase": e, "controller": c.get("element"),
               "controller_who": c.get("who"), "mother": mo.get("element"), "mother_who": mo.get("who"),
               "expect_controller": want_c, "expect_mother": want_m, "issues": [], "src": h.get("src")}
        if not c.get("element"):
            row["issues"].append({"kind": "unwatched", "text": "no controller named in the watch matrix"})
        elif c["element"] == KE.get(e):
            row["issues"].append({"kind": "wu", "text": "reversed control (wu): %s is named to control %s, but %s controls %s"
                                  % (c["element"], e, e, c["element"])})
        elif c["element"] != want_c:
            row["issues"].append({"kind": "mismatch", "text": "controller is %s; the ke cycle says %s" % (c["element"], want_c)})
        if mo.get("element") and mo["element"] != want_m:
            row["issues"].append({"kind": "mismatch", "text": "mother is %s; the sheng cycle says %s" % (mo["element"], want_m)})
        ctl = agents_by_phase.get(c.get("element"))
        if ctl and ctl["failing"]:
            row["issues"].append({"kind": "weak", "text": "the controller's own automations are failing (%d): control is not running"
                                  % ctl["failing"]})
        cp = next((p for p in ((m.get("control") or {}).get("pairs") or []) if p["controlled"] == e
                   and p["controller"] == c.get("element") and p["state"] == "cheng"), None)
        if cp:
            row["issues"].append({"kind": "cheng", "text": "control overacts (cheng): %s while %s"
                                  % (cp["pressure"]["text"], cp["stagnation"]["text"])})
        checks.append(row)
    daemon = {"name": daemon_name, "phase": "Earth", "function": "memory and state",
              "automations": sum(1 for a in autos if a.get("enabled") and a.get("agent") in (None, "main")),
              "failing": by_agent_err.get("main", 0) + by_agent_err.get(None, 0)}
    # orphans carry the phase of their agent when it is a known force, else none
    ph_of = {f["id"]: f["phase"] for f in forces}
    orphans = [{"name": a.get("name"), "orphan": a["orphan"], "phase": ph_of.get(a.get("agent"))}
               for a in autos if a.get("enabled") and a.get("orphan")]
    gcnt = ((galaxy or {}).get("meta") or {}).get("counts") or {}
    mocks = gcnt.get("page_mock") if isinstance(gcnt.get("page_mock"), int) else ((m.get("counts") or {}).get("mock") or 0)
    gauge = imbalance(forces, daemon, modules, checks, m.get("control") or {}, orphans, mocks, cfg)
    return {"daemon": daemon, "imbalance": gauge,
            "forces": forces, "modules": modules, "checks": checks,
            "sheng": [[a, b] for a, b in SHENG.items()], "ke": [[a, b] for a, b in KE.items()],
            "earth_season": "the four 18-day windows before each turn of season (the stability window)",
            "branches": (m.get("activity") or {}).get("branches") or [], "control": m.get("control") or {},
            "disclaimer": DISCLAIMER}


def cycles(m, rhythm=None):
    autos = [a for a in m.get("automations") or [] if a.get("enabled") and a.get("period_s")]
    timed = [{"id": a["id"], "name": a["name"], "times": a["times"], "state": a.get("state"), "module": a.get("module"),
              "agent": a.get("agent"), "period": a["period_s"], "src": a.get("src")} for a in autos if a.get("times")]
    beats = [{"id": a["id"], "name": a["name"], "period": a["period_s"], "state": a.get("state"), "module": a.get("module"),
              "agent": a.get("agent"), "src": a.get("src")}
             for a in autos if not a.get("times")]
    slots = []
    for start, job in SLOTS:
        organ, el = ORGANS[start]
        slots.append({"start": start, "label": "%02d-%02d" % (start, (start + 2) % 24), "job": job, "organ": organ,
                      "phase": el})
    mods = []
    for r in owner_installs(m):
        v = (m.get("views") or {}).get(r["module"]) or {}
        cyc = v.get("cycle") if isinstance(v.get("cycle"), dict) else {}
        hs = slot_ranges(cyc.get("slot"))
        if hs or cyc.get("slot"):
            mods.append({"id": r["module"], "slots": hs, "slot": cyc.get("slot"), "phase": cyc.get("element"),
                         "state": r.get("state")})
    rh = None
    if isinstance(rhythm, dict):
        rh = {k: rhythm.get(k) for k in ("at", "tz", "hour", "day", "cycle", "quarter", "mode", "moon", "season",
                                         "versions")}
        rh["next"] = (rhythm.get("next") or [])[:5]
    return {"slots": slots, "timed": timed, "beats": sorted(beats, key=lambda b: b["period"]), "modules": mods,
            "rhythm": rh, "holling": "The moon sets the review cadence; the adaptive-cycle phase (α r K Ω) is placed by "
                                     "real events (builds opened, incidents, clean-ups), not by the calendar.",
            "disclaimer": DISCLAIMER}


def build(m, galaxy, rhythm=None, daemon_name="your Daemon", imbalance_cfg=None):
    return {"body": body(m, galaxy, daemon_name, imbalance_cfg), "cycles": cycles(m, rhythm)}
