"""System modes (five phases, Wu Xing). One mode at a time, in ~/.config/alta/mode.json; default prod (Earth, the
centre the system returns to). Read by task-dispatch (slots and which cards may start), guardian-act (status) and
every core agent on each wake (`alta-mode get`).

  build  Wood  (spring: growth)    build fast; no Reviewer (the author merges after its own checks), breaking changes allowed with every caller updated.
  launch Fire  (summer: outward)   what users see first (site, ads, conversions); only P0/P1 cards start; no risky
                                   infra change.
  prod   Earth (late summer: centre, harvest)  stability, backups, monitoring; normal gates. The default.
  debug  Metal (autumn: cut, sort) something is wrong: no building; only incident/bug cards or P0 start; Operator and
                                   Reviewer get the slots to read logs, find and fix.
  rest   Water (winter: reserve)   owner away or credits to save: no night work except P0, no offers, alerts for real
                                   problems only.
Shape: prod (Earth) is the centre; the four seasonal modes sit around it, build (Wood, east/spring), launch (Fire,
south/summer), debug (Metal, west/autumn), rest (Water, north/winter). Like Earth between the seasons, the system goes
back to prod between two phases; around the circle the natural order is build -> launch -> debug -> rest -> build.
"""
import json, os, pwd, time

HOME = os.environ.get("HOME") or pwd.getpwuid(os.getuid()).pw_dir
PATH = os.path.join(HOME, ".config", "alta", "mode.json")
DEFAULT = "prod"
MODES = {
    "build":  {"element": "Wood",  "max_night": 4, "max_day": 2, "start": "any",
               "says": "build fast, breaking changes allowed with every caller updated, no Reviewer: the author merges after its own checks"},
    "launch": {"element": "Fire",  "max_night": 2, "max_day": 1, "start": "p0p1",
               "says": "user-facing first (site, ads, conversions); only P0/P1 start; no risky infra change"},
    "prod":   {"element": "Earth", "max_night": None, "max_day": None, "start": "any",
               "says": "stability, backups, monitoring; normal gates"},
    "debug":  {"element": "Metal", "max_night": 2, "max_day": 1, "start": "incident",
               "says": "no building; only incident/bug cards or P0 start; logs, root cause, fix"},
    "rest":   {"element": "Water", "max_night": 1, "max_day": 0, "start": "p0",
               "says": "owner away or credits to save: P0 only, no offers, alerts for real problems only"},
}
INCIDENT_LABELS = {"incident", "bug", "debug"}


def get(path=PATH):
    try:
        d = json.load(open(path, encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    m = d.get("mode") if d.get("mode") in MODES else DEFAULT
    return dict({"mode": m, "since": d.get("since"), "by": d.get("by"), "reason": d.get("reason")}, **MODES[m])


def set_mode(mode, by="owner", reason="", path=PATH):
    if mode not in MODES:
        raise ValueError(f"unknown mode {mode!r} (known: {', '.join(MODES)})")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    json.dump({"mode": mode, "since": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "by": by, "reason": reason},
              open(tmp, "w", encoding="utf-8"))
    os.replace(tmp, path)
    return get(path)


def may_start(mode_info, card):
    """True when this mode lets the dispatcher start the card."""
    rule = mode_info["start"]
    pr = (card.get("priority") or "normal").lower()
    labels = {str(l).lower() for l in card.get("labels") or []}
    if rule == "any":
        return True
    if rule == "p0p1":
        return pr in ("urgent", "high")
    if rule == "p0":
        return pr == "urgent"
    if rule == "incident":
        return pr == "urgent" or bool(labels & INCIDENT_LABELS)
    return True
