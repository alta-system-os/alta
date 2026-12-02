# rhythms (workflow)

Maintenance on a fixed calendar. Six checkpoints read the system, write a note and propose cards to the owner:
Planning, Check-in, Scorecard and Cleanup every ~29.5 days, a Quarterly review at each equinox and solstice, and a
Charter review once a year. Workflow `rhythms` of alta-system/workflows, MANIFEST module `rhythms`.

Nothing here acts on its own. A checkpoint proposes; the owner's yes is the go.

## How it fits

| Piece | Where | What it does |
|---|---|---|
| The clock | Engine: `lib/alta_rhythm.py`, `~/.local/bin/alta-rhythm` (S4) | computes the dates on the Mac (no model, no network), says what is due, records each run |
| The automation | Engine: `templates/automations/rhythms/ritual.*`, created disabled by `alta-bootstrap` M3 | "Daemon · rhythm": hourly 08:15 to 21:15, `alta-rhythm due --json`, an agent turn only when a checkpoint is due, has not run and its skill is installed |
| The skills | this workflow: `skills/<name>/SKILL.md`, copied to the main agent's workshop skills | what the Daemon does at each checkpoint |
| The pages | Engine: `views/rhythms/`, rendered by `alta-rhythm pages` | the live clock (`rhythms.html`) and the explainer (`universe.html`) next to the galaxy page |

Until this workflow is installed the automation stays quiet: `alta-rhythm due` lists the skills as missing and the
trigger never fires.

## The checkpoints, tech first

| Checkpoint | Skill | When | Reads | Proposes |
|---|---|---|---|---|
| Planning | `rhythm-planning` | day 0 of the cycle | last cycle's notes, the board, MANIFEST phases, the Architect's inbox | one to three goals, at most two build slots |
| Check-in | `rhythm-checkin` | ~day 7 | Planning cards, commits, `operator-act status`, the improve ledger | unblock a stuck goal, turn a clean pattern into a template |
| Scorecard | `rhythm-scorecard` | ~day 15 | `alta-rhythm measure`, `alta-backup status`, the Reviewer's reports | fixes for failing hypotheses (H1 to H9), missing measures |
| Cleanup | `rhythm-cleanup` | ~day 22 | 30 days of usage evidence, the Reviewer's retention proposals, the limits | up to three endings (archive or retire, never delete) |
| Quarterly review | `rhythm-quarterly` | each equinox and solstice | the quarter's notes, the invariants, `decision-cache.py due` | the mode for the next quarter (the owner chooses) |
| Charter review | `rhythm-charter` | winter solstice | the year's notes, the rules registry, the hypotheses | charter amendments, as exact text in the note |

The compass skill `rhythms` holds the ground rules every checkpoint follows: propose, never act; at most one question;
private stays private; the board is the truth; no duplicate cards; read the core agents' work, never message them.

The dates come from the sky (the four principal phases of the Moon, the equinoxes and solstices), so every checkpoint
has a fixed, shared date that nobody schedules. The traditions behind the calendar (the lunar month, Holling's
adaptive cycle, the Chinese five phases, the Shmita) are explained in `alta-rhythm universe --open`, for the curious.

## Owner values

No params. Each skill reads the owner's overlays first, when they exist, in the core repo (`$ALTA_OS_REPO`):

```
overlays/rhythms/rhythms.md            every checkpoint: language, channel, limits
overlays/rhythms/rhythm-<checkpoint>.md one checkpoint: extra sources, own measures, autonomy
```

Only an overlay can allow veto cards (A1: `scheduled` with `veto:<deadline>`) for a checkpoint. The default is a
yes-card (`blocked`, `wait:<owner>`). A2 (user data deletion, money, third parties, publishing, secrets) is never
automatic.

## Install

It ships as the folder `rhythms/` of the client's clone of alta-system/workflows (`alta-bootstrap --with rhythms`).
From that folder:

```
scripts/install.sh --dry-run     # show what it would do
scripts/install.sh               # copy the skills, render the pages
scripts/check.sh                 # read-only, offline
```

Then enable "Daemon · rhythm" (the owner, or main on the owner's word). `install.sh` never deletes: a live skill that
differs is moved to `~/.local/share/archive/<date>/rhythms/skills/` first.

## Run one by hand

Ask the Daemon "run the scorecard now". It uses the skill with no event (`alta-rhythm context scorecard`: the period so
far, event id `manual-<date>`). A run on request never replaces the scheduled one.

## Tests

`tests/selftest.sh`: the skills' frontmatter and wording rules, install (copy, keep, archive, dry run, pages) in a temp
HOME, the clock with the skills (`due` pending, then done after `record`; `context` with a fake owner), `check.sh`, and
`alta-rhythm selftest` (dates against an independent ephemeris). No network.

## Traps

- The trigger fires on the local date of the event, from 08:15. A Mac asleep that day still gets the checkpoint for 36 h.
- A run that ends without `alta-rhythm record` is tried once more after 6 h, then left to the owner.
- The workshop skills dir must exist (an OpenClaw main agent). Without it the install copies nothing and the
  checkpoints cannot run; `check.sh` says so.

Patterns credit: the skill layout (frontmatter, start, read, decide, write, close) follows the Apache-2.0
anthropics/knowledge-work-plugins conventions.
