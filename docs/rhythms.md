# Rhythms: the system's maintenance calendar

The system keeps time with fixed checkpoints, so maintenance happens on a calendar instead of when something breaks.
Every ~29.5 days the Daemon plans, checks, measures and cleans up. Every quarter it looks back and proposes a mode.
Once a year it reviews the charter. Each checkpoint reads the system, writes a note and proposes cards. Nothing changes
without the owner's yes.

This page is tech first. Where the calendar comes from is at the end, for the curious.

## The clock

| Rhythm | What the system does | Who |
|---|---|---|
| 24 h | one job per two-hour slot: ingest 07-09, index 09-11, peak execution 11-13, quality 13-15, queues and disk 15-17, reserves 17-19, security 19-21, coordinate 21-23, then the night window (decide and repair, plan tomorrow, consolidate, clean) | the pulse and the automations |
| Week | one focus per day: Monday build, Tuesday execute, Wednesday memory, Thursday audit, Friday restore test, Saturday low load, Sunday weekly review | the dispatcher and the agents |
| Cycle, ~29.5 days | four checkpoints: Planning (day 0), Check-in (~day 7), Scorecard (~day 15), Cleanup (~day 22) | the Daemon, workflow `rhythms` |
| Quarter | a suggested mode: build (spring), launch (summer), debug (autumn), rest (winter); the last 18 days are a stability window (mode prod); a Quarterly review at the turn | the Daemon; the owner chooses the mode |
| Year | the Charter review, at the start of winter | the Daemon; the owner accepts or not |

The dates come from the sky. The four checkpoints fall on the four principal phases of the Moon; the quarters turn on
the equinoxes and solstices. That gives every checkpoint a fixed, shared date that nobody has to schedule, a cycle
long enough to finish real work, and a calendar the owner can also see in the sky.

## The checkpoints

| Checkpoint | Skill | Reads | Proposes | Function |
|---|---|---|---|---|
| Planning | `rhythm-planning` | the last Scorecard and Cleanup notes, the board, MANIFEST phases, the Architect's inbox, the mode | one to three goals for the cycle, at most two build slots (H2) | RESERVE to BUILD |
| Check-in | `rhythm-checkin` | the Planning cards, the commits of the cycle, `operator-act status`, the improve ledger | unblock a stuck goal; turn a clean pattern into a template (H8) | BUILD |
| Scorecard | `rhythm-scorecard` | `alta-rhythm measure`, `alta-backup status --all`, `operator-act status`, the Reviewer's reports | a fix for each failing hypothesis (H1 to H9), a missing measure | STATE |
| Cleanup | `rhythm-cleanup` | 30 days of usage evidence, the Reviewer's retention proposals, the limits | up to three endings: archive or retire, never delete (H5, H6) | AUDIT |
| Quarterly review | `rhythm-quarterly` | the quarter's notes, the invariants, `decision-cache.py due` | the mode for the next quarter, decisions coming due | STATE |
| Charter review | `rhythm-charter` | the year's notes, the rules registry, the hypotheses | charter amendments, as exact text in the note | AUDIT to STATE |

Every checkpoint follows the ground rules of the compass skill `rhythms`: propose, never act; at most one question;
private stays private; the board is the truth; no duplicate cards; read the core agents' written work, never message
them.

## How a checkpoint runs

1. The automation "Daemon · rhythm" (Engine template `templates/automations/rhythms/ritual.*`, created disabled by
   `alta-bootstrap` M3) wakes every hour from 08:15 to 21:15 local time. Its trigger runs `alta-rhythm due --json`: no
   model, no network.
2. It fires only when a checkpoint falls today (or in the last 36 hours, for a Mac that slept), has no record yet, and
   its skill is installed. A run that left no record is tried once more after 6 hours, then left to the owner.
3. The Daemon reads the skill. The skill starts with `alta-rhythm context <checkpoint> --event <id> --json`: the period
   to read, the note path, the owner's card label, the owner's overlays, the sources on this machine.
4. It writes its note (`~/.local/share/rhythms/<date>-<checkpoint>.md`) and its proposal cards: status `blocked`,
   labels `wait:<owner>`, `src:rhythms`, `rhythm:<checkpoint>`, `module:<id>`.
5. It closes with `alta-rhythm record <checkpoint> <event id> --note <path> --summary "<one line>"` and replies to the
   owner: what it found, the card ids, at most one question.

Autonomy: by default every proposal is a yes-card. An owner overlay may allow veto cards for one checkpoint (A1:
`scheduled` with `veto:<now + 72 h>`). User data deletion, money, third parties, publishing and secrets (A2) are never
automatic.

## Commands

```
alta-rhythm now [--json]          where the system stands: slot, weekly focus, cycle day, quarter mode, year
alta-rhythm line                  the same in one line (briefs, status)
alta-rhythm next [--days N]       the coming checkpoints
alta-rhythm due [--json]          what falls today, per checkpoint: done, installed
alta-rhythm rituals               what each checkpoint does
alta-rhythm context <checkpoint>  what a run reads (the first call of every skill)
alta-rhythm measure [--since T]   the Scorecard's numbers from the pulse log
alta-rhythm record ... / records  write and list the runs
alta-rhythm pages [--open]        the live clock and the explainer next to the galaxy page
alta-rhythm ics --out FILE        the checkpoints as a calendar file
alta-rhythm selftest              the dates against an independent ephemeris
```

Every command takes `--tz NAME`, `--hemisphere north|south` and `--at T` (another instant, for replays and tests).

## Configuration

Optional, key `rhythm` of `~/.config/alta/lifecycle.json`:

```json
{"rhythm": {"hemisphere": "north", "timezone": "Europe/Paris", "earth_days": 18, "catchup_hours": 36}}
```

Without it: the pulse's hemisphere, the machine's time zone, an 18-day stability window and a 36-hour catch-up. The
owner's overlays (`overlays/rhythms/rhythms.md` and `overlays/rhythms/rhythm-<checkpoint>.md` in the core repo) change
the language, the limits, the sources and the autonomy of the checkpoints.

## Install

- Engine: `alta-rhythm` is linked at S4, the automation is created disabled at M3, the pages are rendered by
  `alta-map build`.
- Workflow: `alta-bootstrap --with rhythms` copies the seven skills into the main agent's workshop skills
  (`workflows/rhythms/`). Until then the automation stays quiet.
- Then the owner (or main on the owner's word) enables "Daemon · rhythm".

## Where it comes from (for the curious)

Alta borrows structures, not beliefs. Each rhythm is a schedule with a job; these traditions explain why the schedule
has that shape.

| Tech | Correspondence | Source |
|---|---|---|
| the 24 h slots | the Chinese organ clock: Stomach 07-09, Spleen 09-11, Heart 11-13, Small intestine 13-15, Bladder 15-17, Kidney 17-19, Pericardium 19-21, Triple burner 21-23, Gall bladder 23-01, Liver 01-03, Lung 03-05, Large intestine 05-07 | traditional Chinese medicine |
| the weekly focus | the five phases, one per weekday: Wood, Fire, Earth, Metal, Water, then two days without | Wu Xing |
| Planning, Check-in, Scorecard, Cleanup | new moon, first quarter, full moon, last quarter; Holling's adaptive cycle α (reorganise), r (grow), K (conserve), Ω (release) | Holling 1973; Gunderson and Holling, Panarchy, 2002 |
| the quarter modes | spring Wood (build), summer Fire (launch), autumn Metal (debug), winter Water (rest) | Wu Xing |
| the stability window | Earth, the centre, in the 18 days before each turn of season | Wu Xing (the Earth interlude) |
| the Quarterly review | a small Shmita, the sabbatical pause, kept every quarter to check the invariants | Leviticus 25 |
| the Charter review | the winter solstice, the longest night, when the year turns; Water is rest and the seed of the next year | |
| the five functions | BUILD (Wood), RUN (Fire), STATE (Earth), AUDIT (Metal), RESERVE (Water) | `agents/architect/lifecycle.md` |

The dates are computed on the Mac with the algorithms of Jean Meeus (Astronomical Algorithms, 2nd ed., chapters 27
and 49), checked against an independent ephemeris to about a minute (`tests/test_alta_rhythm.py`). The explainer page
(`alta-rhythm universe --open`) tells the whole story with the live clock.
