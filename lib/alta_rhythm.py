"""Rhythms (lifecycle v2 section 7): the system's maintenance calendar, computed on the Mac.

Tech first. A 24 h clock of jobs, a weekly cadence, a ~29.5-day cycle of four checkpoints (Planning, Check-in,
Scorecard, Cleanup), a quarterly review and a yearly charter review. Each checkpoint is a ritual: a skill of the workflow
`rhythms`, run by the Daemon when `alta-rhythm due` says it falls today. The dates come from the sky: the four
principal lunar phases, the equinoxes and the solstices. The traditional correspondences (the Chinese organ clock and
five phases, the lunar month, Holling's adaptive cycle) are an explanatory layer, never a requirement (lifecycle.md).

Astronomy: J. Meeus, Astronomical Algorithms (2nd ed.), chapter 49 (phases of the Moon, with the planetary arguments)
and chapter 27 (equinoxes and solstices, 24 periodic terms). Accuracy about one minute for 1950-2100, checked against
an independent ephemeris in tests/test_alta_rhythm.py. Delta T from the Espenak-Meeus polynomials (NASA, 2006).
No network, no clock other than the machine's, no owner value. Stdlib only, Python 3.9 safe.

Config (optional): key "rhythm" of ~/.config/alta/lifecycle.json ($ALTA_LIFECYCLE_CONFIG), falling back to the pulse's
"hemisphere":  {"hemisphere": "north"|"south", "earth_days": 18, "catchup_hours": 36, "weekdays": [...]}.
"""
import json
import math
import os
import time
from datetime import datetime, timedelta, timezone

CONFIG_PATH = os.environ.get("ALTA_LIFECYCLE_CONFIG") or os.path.join(os.path.expanduser("~"), ".config/alta/lifecycle.json")
SYNODIC = 29.530588861
UNIX_JD = 2440587.5
TAU = 2 * math.pi

# ---------------------------------------------------------------- vocabulary (owner plan 2026-11-24, lifecycle.md)
# Tech first: every entry leads with what the system does. The traditional correspondence (organ clock, five-phase
# element, lunar phase, Holling's adaptive cycle) follows as an explanatory layer for the curious.
ELEMENTS = {"Wood": "#7CC58A", "Fire": "#E0705A", "Earth": "#D2A35C", "Metal": "#E6E8EE", "Water": "#6FA8DC"}

# 24 h clock of jobs: start hour, slot, organ, element, job. The job is the tech; organ and element are the
# correspondence (the Chinese organ clock). Same table as scripts/run/pulse.py MERIDIAN.
MERIDIAN = [
    (23, "23-01", "Gall bladder", "Wood", "decide and repair"),
    (1, "01-03", "Liver", "Wood", "plan tomorrow, heavy queue"),
    (3, "03-05", "Lung", "Metal", "consolidate"),
    (5, "05-07", "Large intestine", "Metal", "clean"),
    (7, "07-09", "Stomach", "Earth", "ingest"),
    (9, "09-11", "Spleen", "Earth", "index, distribute"),
    (11, "11-13", "Heart", "Fire", "peak execution"),
    (13, "13-15", "Small intestine", "Fire", "quality of outputs"),
    (15, "15-17", "Bladder", "Water", "queues, disk"),
    (17, "17-19", "Kidney", "Water", "reserves"),
    (19, "19-21", "Pericardium", "Fire", "security"),
    (21, "21-23", "Triple burner", "Fire", "coordinate"),
]

# Weekly cadence (lifecycle plan v2 section 3.3), Monday = 0: the focus, what it means, then the element.
WEEKDAYS = [
    {"day": "Monday", "focus": "build", "emphasis": "building slots open: ideas become plans", "element": "Wood"},
    {"day": "Tuesday", "focus": "execute", "emphasis": "ship what is planned, no structural change", "element": "Fire"},
    {"day": "Wednesday", "focus": "memory", "emphasis": "sort, link and check what the system knows", "element": "Earth"},
    {"day": "Thursday", "focus": "audit", "emphasis": "find what is dormant, duplicated or in debt", "element": "Metal"},
    {"day": "Friday", "focus": "restore test", "emphasis": "backups, the restore test, free resources", "element": "Water"},
    {"day": "Saturday", "focus": "low load", "emphasis": "no heavy work unless a backlog is late", "element": None},
    {"day": "Sunday", "focus": "weekly review", "emphasis": "no autonomous building; the weekly review at night",
     "element": None},
]

# Quarters: the system mode each one suggests (lib/alta_mode.py) and its work; then the season and its element.
# A stability window (mode prod) closes every quarter: the Earth interlude of the Chinese five-phase calendar.
SEASONS = {
    "spring": {"mode": "build", "work": "new modules and features: the building slots are open",
               "element": "Wood", "says": "growth: new things take root"},
    "summer": {"mode": "launch", "work": "ship and show: user-facing work first, no risky infrastructure change",
               "element": "Fire", "says": "outward: what grew meets the world"},
    "autumn": {"mode": "debug", "work": "repair and simplify: fix what broke, cut what is unused",
               "element": "Metal", "says": "cut and sort: keep what works"},
    "winter": {"mode": "rest", "work": "low load: consolidate, back up, prepare the next builds",
               "element": "Water", "says": "reserve: rest and prepare the seeds"},
}
EARTH = {"name": "Stability window", "mode": "prod", "work": "stability: run and monitor, nothing new before the turn",
         "element": "Earth", "says": "the Earth interlude, the centre between two seasons"}

# The ~29.5-day cycle: one checkpoint on each principal lunar phase (Holling's adaptive cycle: alpha r K omega).
PHASES = {
    "new": {"label": "New moon", "holling": "alpha", "ritual": "planning", "glyph": "\U0001F311"},
    "first-quarter": {"label": "First quarter", "holling": "r", "ritual": "checkin", "glyph": "\U0001F313"},
    "full": {"label": "Full moon", "holling": "K", "ritual": "scorecard", "glyph": "\U0001F315"},
    "last-quarter": {"label": "Last quarter", "holling": "omega", "ritual": "cleanup", "glyph": "\U0001F317"},
}
PHASE_ORDER = ["new", "first-quarter", "full", "last-quarter"]

# The rituals: one OpenClaw skill each (workflow rhythms: workflows/rhythms/skills/<skill>/SKILL.md), led by the
# Daemon (main agent). "with": the core agents whose written work the ritual reads (reports, inbox, ledgers); a ritual
# never messages them. Tech first (name, does, function, cadence), then the correspondence (sky, element, holling,
# inspiration). Owner-facing copy is English.
RITUALS = {
    "planning": {
        "name": "Planning", "skill": "rhythm-planning", "agent": "Daemon", "with": ["Architect"],
        "function": "RESERVE to BUILD", "cadence": "every ~29.5 days, at the start of the cycle",
        "does": "Plan the cycle: one to three goals, the building slots to open, what waits. Proposed to you, "
                "never decided alone.",
        "sky": "new moon", "element": "Water", "holling": "alpha",
        "inspiration": "The new moon is the dark start of the lunar month. In Holling's adaptive cycle this is alpha, "
                       "reorganisation: what the last cycle freed is recombined into a plan."},
    "checkin": {
        "name": "Check-in", "skill": "rhythm-checkin", "agent": "Daemon", "with": ["Operator"],
        "function": "BUILD", "cadence": "every ~29.5 days, day 7 of the cycle",
        "does": "Halfway check: what is moving, what is stuck, and what has run clean long enough to become a "
                "template.",
        "sky": "first quarter", "element": "Wood", "holling": "r",
        "inspiration": "At the first quarter the Moon grows toward full. Holling's r phase is growth: exploit what "
                       "took root."},
    "scorecard": {
        "name": "Scorecard", "skill": "rhythm-scorecard", "agent": "Daemon", "with": ["Reviewer"],
        "function": "STATE", "cadence": "every ~29.5 days, day 15 of the cycle",
        "does": "Measure the cycle: the lifecycle hypotheses H1-H9, what shipped, what the system did on its own, "
                "read to you in plain language.",
        "sky": "full moon", "element": "Earth", "holling": "K",
        "inspiration": "The full moon is the cycle at its fullest. Holling's K phase is conservation: the moment to "
                       "gather and measure what the cycle built."},
    "cleanup": {
        "name": "Cleanup", "skill": "rhythm-cleanup", "agent": "Daemon", "with": ["Guardian", "Operator"],
        "function": "AUDIT", "cadence": "every ~29.5 days, day 22 of the cycle",
        "does": "Chosen endings: up to three things to archive or retire, and the limits reviewed. Archived only on "
                "your yes, never deleted.",
        "sky": "last quarter", "element": "Metal", "holling": "omega",
        "inspiration": "At the last quarter the Moon wanes. Holling's omega is release: endings you choose cost less "
                       "than endings you suffer."},
    "quarterly": {
        "name": "Quarterly review", "skill": "rhythm-quarterly", "agent": "Daemon", "with": ["Architect", "Guardian"],
        "function": "STATE", "cadence": "every quarter",
        "does": "Look back over the quarter, review budgets, limits and retirement dates, and propose the mode for "
                "the next quarter. You choose.",
        "sky": "equinox or solstice", "element": "Earth", "holling": "season",
        "inspiration": "Equinoxes and solstices turn the seasons. The Chinese five phases give each season an element "
                       "and put Earth, the centre, between them. The review is also a small Shmita: a pause to check "
                       "the invariants."},
    "charter": {
        "name": "Charter review", "skill": "rhythm-charter", "agent": "Daemon", "with": ["Reviewer", "Architect"],
        "function": "AUDIT to STATE", "cadence": "every year",
        "does": "The rules that held all year are proposed into the charter; the hypotheses that failed are proposed "
                "for removal.",
        "sky": "winter solstice", "element": "Water", "holling": "year",
        "inspiration": "The winter solstice is the longest night, when the year turns. Water is rest, and the seed of "
                       "the next year."},
}
RITUAL_ORDER = ["planning", "checkin", "scorecard", "cleanup", "quarterly", "charter"]

# Inside each checkpoint: what its skill reads, how it decides, what it gives (workflows/rhythms/skills/<skill>/SKILL.md
# is the procedure; this is its summary for the pages and `alta-rhythm rituals`). `example` is an illustrative run with
# generic content, always shown as an example, never as the owner's data.
RUNBOOK = {
    "planning": {
        "reads": ["the last Scorecard and Cleanup notes", "the board: open, waiting on you, closed",
                  "MANIFEST: the modules in build", "the Architect's inbox: ideas and questions", "the mode and the quarter"],
        "rules": ["one to three goals, each measurable at the Scorecard", "at most two modules in build at once (H2)",
                  "what you refused stays refused, unless something changed"],
        "gives": "a note, one card per goal, build-slot proposals",
        "example": {"note": ["The last cycle in three lines", "Proposed goals: 3", "Build slots: 1 of 2 in use",
                             "What waits: 4 ideas, named"],
                    "cards": ["Planning · finish the notes sync before a new build", "Planning · ship the weekly digest",
                              "Planning · open a build slot for the reader app"],
                    "question": "Which goal comes first?"}},
    "checkin": {
        "reads": ["the Planning cards of this cycle", "the commits since the cycle started",
                  "operator-act status: pulse and anomalies", "the improve loop's ledger", "cards with no move for 7 days"],
        "rules": ["each goal: moving, stuck or not started, with its evidence", "a stuck goal names its one missing input",
                  "a pattern that ran clean all period can become a template (H8)"],
        "gives": "a note, up to two cards: unblock a goal, make a template",
        "example": {"note": ["Goals: 2 moving, 1 stuck", "What moved: 23 commits in 4 modules",
                             "Health: pulse green, 1 anomaly cleared", "Template candidate: 1"],
                    "cards": ["Check-in · unblock the weekly digest (needs your sources)",
                              "Check-in · make the restore check a template"],
                    "question": "Can you send the sources for the digest?"}},
    "scorecard": {
        "reads": ["alta-rhythm measure: the pulse log in numbers", "alta-backup status: snapshots, restore test",
                  "operator-act status: runtime errors", "the Reviewer's reports", "the Planning goals on the board"],
        "rules": ["each hypothesis H1 to H9: holds, fails or no data", "never invent a number",
                  "three failing Scorecards in a row: proposed for removal at the Charter review"],
        "gives": "a note with the numbers table, up to two cards: a fix, a missing measure",
        "example": {"note": ["H1 resources: 2 RAM-low samples, 1 overlap", "H2 build: 2 of 2 slots, 1 module shipped",
                             "H3 backups: restore test green", "Goals: 2 of 3 done"],
                    "cards": ["Scorecard · fix two heavy jobs that overlapped at night (H1)",
                              "Scorecard · measure the lead time from build to run (H2)"],
                    "question": "Space the night jobs 30 minutes apart?"}},
    "cleanup": {
        "reads": ["30 days of usage: commits, runs, readers", "automations that failed every run",
                  "cards idle for 30 days", "the Reviewer's retention proposals", "the limits, next to the last Scorecard"],
        "rules": ["no proposal without 30 days of evidence (H5)", "something depends on it: not proposed",
                  "at most three endings, all reversible: archive, never delete"],
        "gives": "a note, up to three ending cards with their evidence and how to undo",
        "example": {"note": ["Considered: 9 candidates", "Proposed: 3 endings, with evidence",
                             "How to undo: listed for each", "Limits: the RAM threshold was never hit"],
                    "cards": ["Cleanup · archive the old export job (no run in 41 days)",
                              "Cleanup · retire the duplicate calendar sync", "Cleanup · close 6 idle cards"],
                    "question": "Archive the old export job?"}},
    "quarterly": {
        "reads": ["the quarter's checkpoint notes", "alta-rhythm measure over the quarter",
                  "the invariants (lifecycle.md section 4)", "decision-cache.py due: decisions expiring",
                  "alta-mode get: the current mode"],
        "rules": ["each invariant: holds or not, with its evidence", "a mode proposed with one line of why: you choose",
                  "never changes the mode itself"],
        "gives": "a note, up to three cards: the mode, the decisions due, an invariant to fix",
        "example": {"note": ["The quarter: 3 cycles, 7 of 9 goals", "Invariants: all hold", "Decisions due: 2",
                             "Proposed mode: rest"],
                    "cards": ["Quarterly review · mode rest for the next quarter",
                              "Quarterly review · 2 decisions expire next quarter"],
                    "question": "Mode rest for the next quarter?"}},
    "charter": {
        "reads": ["every checkpoint note of the year", "the rules registry", "the hypotheses H1 to H9",
                  "the charter and its addendum"],
        "rules": ["in: a rule that held all year, never excepted", "out: a hypothesis that failed three Scorecards",
                  "the exact amendment text in the note: no edit, no branch"],
        "gives": "a note with the exact amendment text, one card",
        "example": {"note": ["The year: 12 cycles, 4 quarters", "Hypotheses: 6 hold, 1 fails, 2 no data",
                             "In: 2 rules", "Out: 1 hypothesis"],
                    "cards": ["Charter review · amendments for the year (2 in, 1 out)"],
                    "question": "Do you accept these amendments?"}},
}
for _rid, _run in RUNBOOK.items():
    RITUALS[_rid].update(_run)


# ---------------------------------------------------------------- time helpers
def jd_from_unix(t):
    return t / 86400.0 + UNIX_JD


def unix_from_jd(jd):
    return (jd - UNIX_JD) * 86400.0


def delta_t(year):
    """TT - UT in seconds (Espenak and Meeus 2006 polynomials; good to a few seconds for 1950-2100)."""
    if year < 1986:
        t = year - 1975
        return 45.45 + 1.067 * t - t * t / 260 - t ** 3 / 718
    if year < 2005:
        t = year - 2000
        return 63.86 + 0.3345 * t - 0.060374 * t * t + 0.0017275 * t ** 3 + 0.000651814 * t ** 4 + 0.00002373599 * t ** 5
    if year < 2050:
        t = year - 2000
        return 62.92 + 0.32217 * t + 0.005589 * t * t
    if year < 2150:
        return -20 + 32 * ((year - 1820) / 100.0) ** 2 - 0.5628 * (2150 - year)
    u = (year - 1820) / 100.0
    return -20 + 32 * u * u


def ut_unix_from_jde(jde):
    year = 2000 + (jde - 2451545.0) / 365.25
    return unix_from_jd(jde) - delta_t(year)


def _sin(deg):
    return math.sin(math.radians(deg))


def _cos(deg):
    return math.cos(math.radians(deg))


# ---------------------------------------------------------------- Moon (Meeus chapter 49)
_NEW = [(-0.40720, "Mp", 0), (0.17241, "M", 1), (0.01608, "2Mp", 0), (0.01039, "2F", 0), (0.00739, "Mp-M", 1),
        (-0.00514, "Mp+M", 1), (0.00208, "2M", 2), (-0.00111, "Mp-2F", 0), (-0.00057, "Mp+2F", 0),
        (0.00056, "2Mp+M", 1), (-0.00042, "3Mp", 0), (0.00042, "M+2F", 1), (0.00038, "M-2F", 1),
        (-0.00024, "2Mp-M", 1), (-0.00017, "O", 0), (-0.00007, "Mp+2M", 0), (0.00004, "2Mp-2F", 0),
        (0.00004, "3M", 0), (0.00003, "Mp+M-2F", 0), (0.00003, "2Mp+2F", 0), (-0.00003, "Mp+M+2F", 0),
        (0.00003, "Mp-M+2F", 0), (-0.00002, "Mp-M-2F", 0), (-0.00002, "3Mp+M", 0), (0.00002, "4Mp", 0)]
_FULL = [(-0.40614, "Mp", 0), (0.17302, "M", 1), (0.01614, "2Mp", 0), (0.01043, "2F", 0), (0.00734, "Mp-M", 1),
         (-0.00515, "Mp+M", 1), (0.00209, "2M", 2), (-0.00111, "Mp-2F", 0), (-0.00057, "Mp+2F", 0),
         (0.00056, "2Mp+M", 1), (-0.00042, "3Mp", 0), (0.00042, "M+2F", 1), (0.00038, "M-2F", 1),
         (-0.00024, "2Mp-M", 1), (-0.00017, "O", 0), (-0.00007, "Mp+2M", 0), (0.00004, "2Mp-2F", 0),
         (0.00004, "3M", 0), (0.00003, "Mp+M-2F", 0), (0.00003, "2Mp+2F", 0), (-0.00003, "Mp+M+2F", 0),
         (0.00003, "Mp-M+2F", 0), (-0.00002, "Mp-M-2F", 0), (-0.00002, "3Mp+M", 0), (0.00002, "4Mp", 0)]
_QUARTER = [(-0.62801, "Mp", 0), (0.17172, "M", 1), (-0.01183, "Mp+M", 1), (0.00862, "2Mp", 0), (0.00804, "2F", 0),
            (0.00454, "Mp-M", 1), (0.00204, "2M", 2), (-0.00180, "Mp-2F", 0), (-0.00070, "Mp+2F", 0),
            (-0.00040, "3Mp", 0), (-0.00034, "2Mp-M", 1), (0.00032, "M+2F", 1), (0.00032, "M-2F", 1),
            (-0.00028, "Mp+2M", 2), (0.00027, "2Mp+M", 1), (-0.00017, "O", 0), (-0.00005, "Mp-M-2F", 0),
            (0.00004, "2Mp+2F", 0), (-0.00004, "Mp+M+2F", 0), (0.00004, "Mp-2M", 0), (0.00003, "Mp+M-2F", 0),
            (0.00003, "3M", 0), (0.00002, "2Mp-2F", 0), (0.00002, "Mp-M+2F", 0), (-0.00002, "3Mp+M", 0)]
_PLANETARY = [(299.77, 0.107408, 0.000325), (251.88, 0.016321, 0.000165), (251.83, 26.651886, 0.000164),
              (349.42, 36.412478, 0.000126), (84.66, 18.206239, 0.000110), (141.74, 53.303771, 0.000062),
              (207.14, 2.453732, 0.000060), (154.84, 7.306860, 0.000056), (34.52, 27.261239, 0.000047),
              (207.19, 0.121824, 0.000042), (291.34, 1.844379, 0.000040), (161.72, 24.198154, 0.000037),
              (239.56, 25.513099, 0.000035), (331.55, 3.592518, 0.000023)]


def _arg(expr, a):
    """Value in degrees of a term argument such as '2Mp+M-2F' with a = {'M':.., 'Mp':.., 'F':.., 'O':..}."""
    total, num, sign, i = 0.0, "", 1, 0
    while i < len(expr):
        ch = expr[i]
        if ch in "+-":
            sign = 1 if ch == "+" else -1
            i += 1
            continue
        if ch.isdigit():
            num += ch
            i += 1
            continue
        name = "Mp" if expr[i:i + 2] == "Mp" else ch
        i += len(name)
        total += sign * (int(num) if num else 1) * a[name]
        num, sign = "", 1
    return total


def moon_phase_jde(k):
    """JDE (TT) of the lunar phase k: integer = new moon, +0.25 first quarter, +0.5 full, +0.75 last quarter."""
    T = k / 1236.85
    jde = (2451550.09766 + 29.530588861 * k + 0.00015437 * T * T - 0.000000150 * T ** 3 + 0.00000000073 * T ** 4)
    E = 1 - 0.002516 * T - 0.0000074 * T * T
    a = {"M": 2.5534 + 29.10535670 * k - 0.0000014 * T * T - 0.00000011 * T ** 3,
         "Mp": 201.5643 + 385.81693528 * k + 0.0107582 * T * T + 0.00001238 * T ** 3 - 0.000000058 * T ** 4,
         "F": 160.7108 + 390.67050284 * k - 0.0016118 * T * T - 0.00000227 * T ** 3 + 0.000000011 * T ** 4,
         "O": 124.7746 - 1.56375588 * k + 0.0020672 * T * T + 0.00000215 * T ** 3}
    frac = round((k - math.floor(k)) * 4) % 4
    terms = _NEW if frac == 0 else _FULL if frac == 2 else _QUARTER
    jde += sum(c * (E ** e) * _sin(_arg(x, a)) for c, x, e in terms)
    if frac in (1, 3):
        w = (0.00306 - 0.00038 * E * _cos(a["M"]) + 0.00026 * _cos(a["Mp"]) - 0.00002 * _cos(a["Mp"] - a["M"])
             + 0.00002 * _cos(a["Mp"] + a["M"]) + 0.00002 * _cos(2 * a["F"]))
        jde += w if frac == 1 else -w
    a1 = 299.77 + 0.107408 * k - 0.009173 * T * T
    jde += 0.000325 * _sin(a1) + sum(c * _sin(b + r * k) for b, r, c in _PLANETARY[1:])
    return jde


def illumination(t):
    """Illuminated fraction of the Moon's disk at unix time t (Meeus 48.4 phase angle from chapter 47 arguments)."""
    T = (jd_from_unix(t) + delta_t(1970 + t / 31557600.0) / 86400.0 - 2451545.0) / 36525
    D = 297.8501921 + 445267.1114034 * T - 0.0018819 * T * T + T ** 3 / 545868 - T ** 4 / 113065000
    M = 357.5291092 + 35999.0502909 * T - 0.0001536 * T * T + T ** 3 / 24490000
    Mp = 134.9633964 + 477198.8675055 * T + 0.0087414 * T * T + T ** 3 / 69699 - T ** 4 / 14712000
    i = (180 - D - 6.289 * _sin(Mp) + 2.100 * _sin(M) - 1.274 * _sin(2 * D - Mp) - 0.658 * _sin(2 * D)
         - 0.214 * _sin(2 * Mp) - 0.110 * _sin(D))
    return (1 + _cos(i)) / 2


def moon_events(start_s, end_s):
    """Principal lunar phases between two unix times: [{kind, at (unix UT), k}] in time order."""
    year = 1970 + start_s / 31557600.0
    k = math.floor((year - 2000) * 12.3685) - 2
    out = []
    while True:
        for q in range(4):
            kk = k + q / 4.0
            t = ut_unix_from_jde(moon_phase_jde(kk))
            if t > end_s:
                return out
            if t >= start_s:
                out.append({"kind": PHASE_ORDER[q], "at": t, "k": kk})
        k += 1


def moon_at(t):
    """The Moon at unix time t: phase name, lunation fraction, age, illumination, waxing, previous and next phases."""
    ev = moon_events(t - 40 * 86400, t + 40 * 86400)
    prev_new = max((e for e in ev if e["kind"] == "new" and e["at"] <= t), key=lambda e: e["at"])
    next_new = min((e for e in ev if e["kind"] == "new" and e["at"] > t), key=lambda e: e["at"])
    frac = (t - prev_new["at"]) / (next_new["at"] - prev_new["at"])
    prev = max((e for e in ev if e["at"] <= t), key=lambda e: e["at"])
    nxt = min((e for e in ev if e["at"] > t), key=lambda e: e["at"])
    near = min(ev, key=lambda e: abs(e["at"] - t))
    if abs(near["at"] - t) < 0.75 * 86400:  # within 18 h of an exact principal phase: that phase's name
        name = near["kind"]
    else:
        name = {"new": "waxing-crescent", "first-quarter": "waxing-gibbous", "full": "waning-gibbous",
                "last-quarter": "waning-crescent"}[prev["kind"]]
    # lunation: Brown's lunation number (lunation 1 began on 1923-01-17; Meeus k = 0 is lunation 953)
    return {"phase": name, "label": name.replace("-", " "), "lunation": int(round(prev_new["k"])) + 953,
            "fraction": round(frac, 4),
            "age_days": round((t - prev_new["at"]) / 86400, 2),
            "illumination": round(illumination(t), 3), "waxing": frac < 0.5,
            "prev": prev, "next": nxt, "new": prev_new, "next_new": next_new}


# ---------------------------------------------------------------- Sun (Meeus chapter 27)
_SEASON_TERMS = [(485, 324.96, 1934.136), (203, 337.23, 32964.467), (199, 342.08, 20.186), (182, 27.85, 445267.112),
                 (156, 73.14, 45036.886), (136, 171.52, 22518.443), (77, 222.54, 65928.934), (74, 296.72, 3034.906),
                 (70, 243.58, 9037.513), (58, 119.81, 33718.147), (52, 297.17, 150.678), (50, 21.02, 2281.226),
                 (45, 247.54, 29929.562), (44, 325.15, 31555.956), (29, 60.93, 4443.417), (18, 155.12, 67555.328),
                 (17, 288.79, 4562.452), (16, 198.04, 62894.029), (14, 199.76, 31436.921), (12, 95.39, 14577.848),
                 (12, 287.11, 31931.756), (12, 320.81, 34777.259), (9, 227.73, 1222.114), (8, 15.45, 16859.074)]
_SEASON_MEAN = {  # Meeus table 27.B (years 1000-3000)
    "march": (2451623.80984, 365242.37404, 0.05169, -0.00411, -0.00057),
    "june": (2451716.56767, 365241.62603, 0.00325, 0.00888, -0.00030),
    "september": (2451810.21715, 365242.01767, -0.11575, 0.00337, 0.00078),
    "december": (2451900.05952, 365242.74049, -0.06223, -0.00823, 0.00032),
}
SOLAR_ORDER = ["march", "june", "september", "december"]


def solar_event_jde(year, which):
    y = (year - 2000) / 1000.0
    c = _SEASON_MEAN[which]
    jde0 = c[0] + c[1] * y + c[2] * y * y + c[3] * y ** 3 + c[4] * y ** 4
    T = (jde0 - 2451545.0) / 36525
    W = 35999.373 * T - 2.47
    dl = 1 + 0.0334 * _cos(W) + 0.0007 * _cos(2 * W)
    S = sum(A * _cos(B + C * T) for A, B, C in _SEASON_TERMS)
    return jde0 + 0.00001 * S / dl


def season_name(which, hemisphere="north"):
    north = {"march": "spring", "june": "summer", "september": "autumn", "december": "winter"}[which]
    if hemisphere == "south":
        return {"spring": "autumn", "summer": "winter", "autumn": "spring", "winter": "summer"}[north]
    return north


def solar_events(start_s, end_s, hemisphere="north"):
    """Equinoxes and solstices between two unix times: [{kind: march|june|september|december, season, at}]."""
    y0 = time.gmtime(start_s).tm_year - 1
    y1 = time.gmtime(end_s).tm_year + 1
    out = []
    for y in range(y0, y1 + 1):
        for w in SOLAR_ORDER:
            t = ut_unix_from_jde(solar_event_jde(y, w))
            if start_s <= t <= end_s:
                out.append({"kind": w, "season": season_name(w, hemisphere), "at": t,
                            "winter_solstice": season_name(w, hemisphere) == "winter"})
    return sorted(out, key=lambda e: e["at"])


def season_at(t, hemisphere="north", earth_days=18):
    """The quarter at t: its season, the mode it suggests, its progress, and the stability window that closes it."""
    ev = solar_events(t - 200 * 86400, t + 200 * 86400, hemisphere)
    start = max((e for e in ev if e["at"] <= t), key=lambda e: e["at"])
    end = min((e for e in ev if e["at"] > t), key=lambda e: e["at"])
    earth_from = end["at"] - earth_days * 86400
    info = SEASONS[start["season"]]
    in_earth = t >= earth_from
    return {"name": start["season"], "mode": info["mode"], "work": info["work"], "element": info["element"],
            "says": info["says"], "mode_hint": EARTH["mode"] if in_earth else info["mode"], "start": start, "end": end,
            "progress": round((t - start["at"]) / (end["at"] - start["at"]), 4),
            "earth": {"from": earth_from, "until": end["at"], "active": in_earth, "days": earth_days},
            "next_name": end["season"]}


# ---------------------------------------------------------------- config and local time
def load_config(path=None):
    try:
        raw = json.load(open(path or CONFIG_PATH, encoding="utf-8")) or {}
    except (OSError, ValueError):
        raw = {}
    c = {"hemisphere": (raw.get("pulse") or {}).get("hemisphere", "north"), "earth_days": 18, "catchup_hours": 36,
         "weekdays": None, "timezone": None}
    c.update({k: v for k, v in (raw.get("rhythm") or {}).items() if k in c})
    if c["hemisphere"] not in ("north", "south"):
        c["hemisphere"] = "north"
    return c


def tzinfo_for(name=None):
    """A tzinfo for an IANA name (zoneinfo, Python 3.9+), else the machine's local zone."""
    if name:
        try:
            from zoneinfo import ZoneInfo
            return ZoneInfo(name)
        except Exception:
            pass
    return datetime.now().astimezone().tzinfo


def local(t, tz):
    return datetime.fromtimestamp(t, tz)


def iso(t, tz):
    return local(t, tz).isoformat(timespec="minutes")


def slot_for(hour):
    for start, *rest in MERIDIAN:
        if start == 23 and hour in (23, 0):
            return (start, *rest)
        if start != 23 and start <= hour < start + 2:
            return (start, *rest)
    return MERIDIAN[0]


# ---------------------------------------------------------------- rituals
def events(start_s, end_s, hemisphere="north", earth_days=18):
    """Every rhythm event between two unix times, in time order. Each: {id, kind, at, rituals, title (tech), sky (the
    correspondence), label = "title · sky", glyph}. Ids carry the sky event and its UTC date (stable across zones)."""
    out = []
    for e in moon_events(start_s, end_s):
        p = PHASES[e["kind"]]
        day = time.strftime("%Y-%m-%d", time.gmtime(e["at"]))
        title, sky_ = RITUALS[p["ritual"]]["name"], p["label"].lower()
        out.append({"id": f"moon-{e['kind']}-{day}", "kind": "moon", "phase": e["kind"], "at": e["at"],
                    "title": title, "sky": sky_, "label": f"{title} · {sky_}", "glyph": p["glyph"],
                    "holling": p["holling"], "rituals": [p["ritual"]]})
    for e in solar_events(start_s - earth_days * 86400, end_s + earth_days * 86400, hemisphere):
        day = time.strftime("%Y-%m-%d", time.gmtime(e["at"]))
        name = {"march": "March equinox", "june": "June solstice", "september": "September equinox",
                "december": "December solstice"}[e["kind"]]
        if start_s <= e["at"] <= end_s:
            rituals = ["quarterly"] + (["charter"] if e["winter_solstice"] else [])
            title = " + ".join(RITUALS[r]["name"] for r in rituals)
            sky_ = f"{name}, {e['season']} begins"
            out.append({"id": f"season-{e['season']}-{day}", "kind": "season", "season": e["season"], "solar": e["kind"],
                        "at": e["at"], "title": title, "sky": sky_, "label": f"{title} · {sky_}",
                        "mode": SEASONS[e["season"]]["mode"], "rituals": rituals,
                        "glyph": {"spring": "\U0001F331", "summer": "\u2600\ufe0f", "autumn": "\U0001F342",
                                  "winter": "\u2744\ufe0f"}[e["season"]]})
        ef = e["at"] - earth_days * 86400
        if start_s <= ef <= end_s:
            prev = {"spring": "winter", "summer": "spring", "autumn": "summer", "winter": "autumn"}[e["season"]]
            sky_ = f"Earth interlude, end of {prev}"
            out.append({"id": f"earth-{prev}-{time.strftime('%Y-%m-%d', time.gmtime(ef))}", "kind": "earth",
                        "season": prev, "at": ef, "title": EARTH["name"], "sky": sky_,
                        "label": f"{EARTH['name']} · {sky_}", "mode": EARTH["mode"], "rituals": [], "glyph": "\u25C9"})
    return sorted(out, key=lambda e: e["at"])


def due(now_s, tz, hemisphere="north", earth_days=18, catchup_hours=36):
    """Rituals due at now_s: events on today's local date, plus events in the last catchup_hours (a machine asleep
    on the day still holds its ritual). The trigger keeps the ids it already fired."""
    d = local(now_s, tz)
    d0 = d.replace(hour=0, minute=0, second=0, microsecond=0)
    day0 = d0.timestamp()
    day1 = local((d0 + timedelta(days=1, hours=3)).timestamp(), tz).replace(hour=0, minute=0, second=0,
                                                                         microsecond=0).timestamp()
    lo = min(day0, now_s - catchup_hours * 3600)
    return [e for e in events(lo, day1, hemisphere, earth_days) if e["rituals"]]


def window(rid, now_s, tz, hemisphere="north", earth_days=18, event_id=None, catchup_hours=36):
    """The event a ritual run belongs to and the period it reads: {event, since, until, unknown} (unix seconds).
    event_id: from `alta-rhythm due` (any event of the ritual in the last 400 days is found). Without one, the event
    `due` would give now; manual-YYYY-MM-DD (or no event due) is a run on request. Planning reads the cycle its new moon
    closes, the Quarterly review the quarter its solstice or equinox closes, the Charter review the year; Check-in,
    Scorecard and Cleanup read the current cycle. A run on request reads the period so far."""
    ev, unknown = None, False
    if event_id and not event_id.startswith("manual-"):
        ev = next((e for e in events(now_s - 400 * 86400, now_s + 40 * 86400, hemisphere, earth_days)
                   if e["id"] == event_id and rid in e["rituals"]), None)
        unknown = ev is None
    elif not event_id:
        mine = [e for e in due(now_s, tz, hemisphere, earth_days, catchup_hours) if rid in e["rituals"]]
        ev = mine[-1] if mine else None
    until = ev["at"] if ev else now_s
    lim = until - 60 if ev and rid in ("planning", "quarterly", "charter") else until
    if rid in ("quarterly", "charter"):
        sol = [e for e in solar_events(lim - 400 * 86400, lim, hemisphere) if rid == "quarterly" or e["winter_solstice"]]
        since = sol[-1]["at"] if sol else lim - (91 if rid == "quarterly" else 365) * 86400
    else:
        new = [e for e in moon_events(lim - 35 * 86400, lim) if e["kind"] == "new"]
        since = new[-1]["at"] if new else lim - SYNODIC * 86400
    keep = ("id", "kind", "title", "sky", "label", "at")
    return {"event": {k: ev[k] for k in keep} if ev else None, "since": since, "until": until, "unknown": unknown}


def now(now_s=None, tz=None, cfg=None, mode=None):
    """Where the system stands at now_s (default: now). Tech objects first (hour, day, cycle, quarter, year, mode,
    next); the correspondences after them (moon, season), for the explanatory layer."""
    cfg = cfg or load_config()
    tz = tz or tzinfo_for(cfg.get("timezone"))
    t = time.time() if now_s is None else now_s
    d = local(t, tz)
    hemi = cfg["hemisphere"]
    start_h, slot, organ, element, role = slot_for(d.hour)
    wd = (cfg.get("weekdays") or WEEKDAYS)[d.weekday()]
    m = moon_at(t)
    s = season_at(t, hemi, cfg["earth_days"])
    year_ev = solar_events(t - 400 * 86400, t + 400 * 86400, hemi)
    ws_prev = max((e for e in year_ev if e["winter_solstice"] and e["at"] <= t), key=lambda e: e["at"])
    ws_next = min((e for e in year_ev if e["winter_solstice"] and e["at"] > t), key=lambda e: e["at"])
    upcoming = [e for e in events(t, t + 120 * 86400, hemi, cfg["earth_days"])][:8]
    suggested = s["mode_hint"]
    nxt_rid = PHASES[m["next"]["kind"]]["ritual"]
    length = (m["next_new"]["at"] - m["new"]["at"]) / 86400
    nxt_mode = SEASONS[s["next_name"]]["mode"]
    out = {
        "at": iso(t, tz), "unix": int(t), "tz": str(tz), "hemisphere": hemi,
        "hour": {"slot": slot, "job": role, "progress": round(((d.hour - start_h) % 24 * 60 + d.minute) / 120.0, 3),
                 "organ": organ, "element": element, "role": role},
        "day": {"weekday": wd["day"], "focus": wd.get("focus"), "emphasis": wd["emphasis"],
                "progress": round((d.hour * 60 + d.minute) / 1440.0, 4), "element": wd.get("element")},
        "cycle": {"number": m["lunation"], "day": m["age_days"], "length": round(length, 2),
                  "progress": round(m["age_days"] / length, 4), "started": iso(m["new"]["at"], tz),
                  "ends": iso(m["next_new"]["at"], tz),
                  "next": {"ritual": nxt_rid, "name": RITUALS[nxt_rid]["name"], "at": iso(m["next"]["at"], tz),
                           "in_days": round((m["next"]["at"] - t) / 86400, 2),
                           "sky": PHASES[m["next"]["kind"]]["label"].lower()}},
        "quarter": {"mode": s["mode"], "work": s["work"], "progress": s["progress"],
                    "started": iso(s["start"]["at"], tz), "ends": iso(s["end"]["at"], tz),
                    "stability": {"active": s["earth"]["active"], "from": iso(s["earth"]["from"], tz),
                                  "in_days": round((s["earth"]["from"] - t) / 86400, 2), "mode": EARTH["mode"]},
                    "next": {"mode": nxt_mode, "at": iso(s["end"]["at"], tz),
                             "in_days": round((s["end"]["at"] - t) / 86400, 2)}},
        "year": {"started": iso(ws_prev["at"], tz), "progress": round((t - ws_prev["at"]) / (ws_next["at"] - ws_prev["at"]), 4),
                 "charter_review": {"at": iso(ws_next["at"], tz), "in_days": round((ws_next["at"] - t) / 86400, 2)}},
        "mode": {"suggested": suggested,
                 "why": (f"stability window before the {nxt_mode} quarter: {EARTH['work']}" if s["earth"]["active"]
                         else f"{s['mode']} quarter: {s['work']}")},
        "next": [{"id": e["id"], "kind": e["kind"], "title": e["title"], "sky": e["sky"], "label": e["label"],
                  "glyph": e["glyph"], "at": iso(e["at"], tz), "in_days": round((e["at"] - t) / 86400, 2),
                  "rituals": [{"id": r, "name": RITUALS[r]["name"], "skill": RITUALS[r]["skill"],
                               "agent": RITUALS[r]["agent"]} for r in e["rituals"]]}
                 for e in upcoming],
        # correspondences: the explanatory layer
        "moon": {"phase": m["phase"], "label": m["label"], "lunation": m["lunation"], "fraction": m["fraction"],
                 "age_days": m["age_days"],
                 "illumination": m["illumination"], "waxing": m["waxing"],
                 "new": iso(m["new"]["at"], tz), "next_new": iso(m["next_new"]["at"], tz),
                 "next": {"phase": m["next"]["kind"], "label": PHASES[m["next"]["kind"]]["label"],
                          "at": iso(m["next"]["at"], tz), "in_days": round((m["next"]["at"] - t) / 86400, 2),
                          "ritual": nxt_rid, "holling": PHASES[m["next"]["kind"]]["holling"]}},
        "season": {"name": s["name"], "element": s["element"], "says": s["says"],
                   "started": iso(s["start"]["at"], tz), "ends": iso(s["end"]["at"], tz), "progress": s["progress"],
                   "earth": {"active": s["earth"]["active"], "from": iso(s["earth"]["from"], tz),
                             "in_days": round((s["earth"]["from"] - t) / 86400, 2)},
                   "next": {"name": s["next_name"], "at": iso(s["end"]["at"], tz),
                            "in_days": round((s["end"]["at"] - t) / 86400, 2)}},
    }
    if mode:
        out["mode"].update(current=mode.get("mode"), element=mode.get("element"), since=mode.get("since"),
                           aligned=mode.get("mode") == suggested)
    return out


def line(n):
    """One line for a brief, tech first: the day's focus, the cycle, the quarter, the next checkpoint (its sky event
    in brackets)."""
    nx = n["next"][0] if n["next"] else None
    q = n["quarter"]
    parts = [f"{n['day']['weekday']} · {n['day']['focus'] or 'rest'}",
             f"cycle day {n['cycle']['day']:.0f} of {n['cycle']['length']:.1f}",
             f"{q['mode']} quarter" + (" · stability window" if q["stability"]["active"] else "")]
    if nx:
        when = "today" if nx["in_days"] < 1 else f"in {nx['in_days']:.0f} d"
        parts.append(f"next: {nx['title']} {when} ({nx['sky']})")
    return " · ".join(parts)


def ics(start_s, end_s, tz, hemisphere="north", earth_days=18, stamp=None):
    """iCalendar text of the rhythm events (rituals and Earth interludes), for a calendar subscription."""
    stamp = stamp or time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())

    def fmt(t):
        return time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(t))

    def esc(s):
        return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")

    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Alta System//alta-rhythm//EN", "CALSCALE:GREGORIAN",
             "X-WR-CALNAME:Alta rhythms", "X-WR-CALDESC:The checkpoints of your Alta System (dates from the lunar phases\\, equinoxes and solstices)"]
    for e in events(start_s, end_s, hemisphere, earth_days):
        rit = [RITUALS[r] for r in e["rituals"]]
        title = f"{e['title']} · {e['sky']}"
        desc = (" ".join(f"{r['name']}: {r['does']}" for r in rit) or f"{EARTH['work'].capitalize()}. Mode prod.")
        insp = " ".join(r["inspiration"] for r in rit) or "In the Chinese five-phase calendar, Earth, the centre, " \
            "closes each season."
        desc += "\n\nInspiration: " + insp
        lines += ["BEGIN:VEVENT", f"UID:{e['id']}@rhythms.alta", f"DTSTAMP:{stamp}", f"DTSTART:{fmt(e['at'])}",
                  f"DTEND:{fmt(e['at'] + 1800)}", f"SUMMARY:{esc(title)}", f"DESCRIPTION:{esc(desc)}",
                  "TRANSP:TRANSPARENT", "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(x) for x in lines) + "\r\n"


def _fold(s):
    """RFC 5545 line folding at 75 octets."""
    b = s.encode("utf-8")
    if len(b) <= 75:
        return s
    out, cur = [], b""
    for ch in s:
        e = ch.encode("utf-8")
        if len(cur) + len(e) > (75 if not out else 74):
            out.append(cur.decode("utf-8"))
            cur = b""
        cur += e
    out.append(cur.decode("utf-8"))
    return "\r\n ".join(out)


def sky(now_s, tz, cfg, days_back=380, days_ahead=400, mode=None, pulse=None, records=None):
    """Everything the Rhythms view draws, as one JSON-ready dict (inlined into the page by `alta-rhythm view`)."""
    hemi, ed = cfg["hemisphere"], cfg["earth_days"]
    ev = events(now_s - days_back * 86400, now_s + days_ahead * 86400, hemi, ed)
    for e in ev:
        e["iso"] = iso(e["at"], tz)
        e["at"] = int(e["at"])
        e.pop("k", None)
    sol = solar_events(now_s - 400 * 86400, now_s + 800 * 86400, hemi)
    return {"schema": "alta.rhythm/1", "now": now(now_s, tz, cfg, mode), "events": ev,
            "solar": [{"kind": e["kind"], "season": e["season"], "at": int(e["at"])} for e in sol],
            "meridian": [{"start": a, "slot": b, "organ": c, "element": d, "role": r} for a, b, c, d, r in MERIDIAN],
            "weekdays": cfg.get("weekdays") or WEEKDAYS, "seasons": SEASONS, "earth": EARTH, "rituals": RITUALS,
            "elements": ELEMENTS, "phases": PHASES, "earth_days": ed, "synodic": SYNODIC,
            "tz_offset_min": int(local(now_s, tz).utcoffset().total_seconds() // 60),
            "pulse": pulse or [], "records": records or []}


# Versions: the system lives in numbered versions. Each Cleanup closes a minor version (v1.3 -> v1.4), each Quarterly
# review a major one (v1.4 -> v2.0). Each closing ritual may carry its seeds: the few things kept for the next version
# (invariants, decisions still due, gaps that came back, a lesson), at most SEEDS_MAX. Read from the ritual records.
SEEDS_MAX = 7
CLOSES = {"cleanup": "minor", "quarterly": "major"}


def records_path():
    return os.path.join(os.environ.get("ALTA_RHYTHM_DIR") or os.path.join(os.path.expanduser("~"), ".local/share/rhythms"),
                        "records.jsonl")


def read_records(path=None):
    """Every ritual run of records.jsonl (alta-rhythm record), oldest first; [] when there is none."""
    out = []
    try:
        with open(path or records_path(), encoding="utf-8") as f:
            for ln in f:
                try:
                    r = json.loads(ln)
                except ValueError:
                    continue
                if isinstance(r, dict) and r.get("ritual"):
                    out.append(r)
    except OSError:
        return []
    return sorted(out, key=lambda r: r.get("unix") or 0)


def versions(records):
    """The current version, the seeds it started from, the adaptive-cycle phase placed by the last ritual that ran
    (planning alpha, check-in r, scorecard K, cleanup omega), and the history of closed versions, newest first."""
    major, minor, seeds, since, hist, phase = 1, 0, [], None, [], None
    for r in records or []:
        rid = r.get("ritual")
        h = (RITUALS.get(rid) or {}).get("holling")
        if h in ("alpha", "r", "K", "omega"):
            phase = {"holling": h, "ritual": rid, "at": r.get("at")}
        kind = CLOSES.get(rid)
        if not kind:
            continue
        closed = "v%d.%d" % (major, minor)
        major, minor = (major + 1, 0) if kind == "major" else (major, minor + 1)
        seeds = [str(x)[:160] for x in (r.get("seeds") or []) if str(x).strip()][:SEEDS_MAX]
        since = r.get("at")
        hist.append({"closed": closed, "opened": "v%d.%d" % (major, minor), "by": rid, "at": r.get("at"),
                     "summary": r.get("summary") or "", "seeds": seeds})
    return {"current": "v%d.%d" % (major, minor), "since": since, "seeds": seeds, "phase": phase,
            "reloads": len(hist), "history": list(reversed(hist))[:12], "seeds_max": SEEDS_MAX,
            "rule": "a Cleanup closes a minor version, a Quarterly review a major one; each passes on at most %d seeds"
                    % SEEDS_MAX}

