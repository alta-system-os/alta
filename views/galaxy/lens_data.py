"""Lens data of the live Alta Map: the Body lens (who does what, the five phases) and the Cycles lens (when the
system beats), built from the same system-map.json as the galaxy page (alta.map/1) plus the rhythm clock.

- Body: the centre model (Hetu): the Daemon (Earth) at the centre, the four core agents on one orbit by their phase,
  every installed module placed in the phase of its `cycle.element` (architect/views.yaml), with its organ, slot and
  `why` as the explanatory layer. Links: sheng (generating) around the ring, ke (controlling) across it. The watch
  matrix (`holders` / `watched_by`) is checked against the ke and sheng cycles: a controller in the reversed direction
  is `wu`, any other phase is `mismatch`, a controller whose own automations fail is `weak` (control not running).
- Cycles: the 24 h clock in twelve two-hour slots (job first, organ second), every enabled automation at its daily
  times, the faster ones as background beats, module slots from views.yaml, and the rhythm (cycle day, next
  checkpoints). The moon only sets the review cadence; the adaptive-cycle phase is read from real events, not dates.
Stdlib only; no owner value lives here.
"""
import os
import re
import subprocess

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


def body(m, galaxy, daemon_name):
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
        checks.append(row)
    return {"daemon": {"name": daemon_name, "phase": "Earth", "function": "memory and state",
                       "automations": sum(1 for a in autos if a.get("enabled") and a.get("agent") in (None, "main")),
                       "failing": by_agent_err.get("main", 0) + by_agent_err.get(None, 0)},
            "forces": forces, "modules": modules, "checks": checks,
            "sheng": [[a, b] for a, b in SHENG.items()], "ke": [[a, b] for a, b in KE.items()],
            "earth_season": "the four 18-day windows before each turn of season (the stability window)",
            "branches": (m.get("activity") or {}).get("branches") or [], "disclaimer": DISCLAIMER}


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
        rh = {k: rhythm.get(k) for k in ("at", "tz", "hour", "day", "cycle", "quarter", "mode", "moon", "season")}
        rh["next"] = (rhythm.get("next") or [])[:5]
    return {"slots": slots, "timed": timed, "beats": sorted(beats, key=lambda b: b["period"]), "modules": mods,
            "rhythm": rh, "holling": "The moon sets the review cadence; the adaptive-cycle phase (α r K Ω) is placed by "
                                     "real events (builds opened, incidents, clean-ups), not by the calendar.",
            "disclaimer": DISCLAIMER}


def build(m, galaxy, rhythm=None, daemon_name="your Daemon"):
    return {"body": body(m, galaxy, daemon_name), "cycles": cycles(m, rhythm)}
