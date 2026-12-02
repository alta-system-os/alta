---
name: rhythms
description: The system's maintenance calendar and the ground rules of every rhythm checkpoint. Use when the owner asks where the system stands in its cycle, what checkpoint comes next, how the rhythm works, or to run a checkpoint now.
---

# Rhythms (workflow rhythms)

The system keeps time with fixed checkpoints, so maintenance happens on a calendar instead of when something breaks. The Engine computes the dates on the Mac (`~/.local/bin/alta-rhythm`: no model, no network). This workflow ships one skill per checkpoint. The automation "Daemon · rhythm" runs them when they fall due; you lead every one of them.

## The clock, tech first

| Rhythm | What the system does | Skill |
|---|---|---|
| 24 h | one job per two-hour slot: ingest, build, audit, the night window | none (pulse and automations) |
| Week | one focus per day: build, execute, memory, audit, restore test, low load, weekly review | none |
| Cycle, ~29.5 days | Planning (day 0), Check-in (~day 7), Scorecard (~day 15), Cleanup (~day 22) | `rhythm-planning`, `rhythm-checkin`, `rhythm-scorecard`, `rhythm-cleanup` |
| Quarter | a suggested mode (build, launch, debug, rest); an 18-day stability window (mode prod) closes it | `rhythm-quarterly` |
| Year | the charter review, at the start of winter | `rhythm-charter` |

The dates come from the sky: the four checkpoints fall on the four principal phases of the Moon, the quarters turn on the equinoxes and solstices. Every checkpoint gets a fixed, shared date that nobody has to schedule. The traditions behind it are an explanatory layer (end of this file): never lead with them.

## Read the clock

- `alta-rhythm now` (one block), `line` (one line for a status), `next` (the coming checkpoints), `rituals` (what each one does), `records` (what ran), `due` (what falls today).
- `alta-rhythm pages --open` renders the live clock and the explainer page next to the galaxy (`~/.local/share/galaxy/site/`).
- `alta-rhythm ics --out <file>` exports the checkpoints as a calendar file for the owner.
- Answer tech first: "Cycle day 23 of 29.7, next: Planning on Tuesday". Add the sky name in brackets only when it helps ("new moon").

## Ground rules of every checkpoint

1. **Propose, never act.** A checkpoint reads, writes its own note, creates proposal cards and asks at most one question. Nothing is archived, deleted, merged, sent, enabled, disabled or reconfigured without the owner's yes. A yes the owner gives later in conversation is the go: then do it as a normal task, with its proof.
2. **Autonomy.** Default: every proposal is a yes-card (`blocked`, label `wait:<owner>`). An owner overlay may allow A1 for a checkpoint: a veto card (`scheduled`, label `veto:<now + 72 h>`), done when the window ends without a no (ARCHITECT.md L1). A2 is never automatic: user data deletion, money, third parties, publishing, secrets.
3. **One question.** At most one question per run, the one that matters most. Everything else is a card or a line in the note.
4. **Light.** Read only the sources the skill names. Each exec gets a timeout (60 s). No network beyond the Workboard, no build, no install, no git write. A checkpoint takes minutes.
5. **Private stays private.** Journal, health, mail and people are never quoted in a note or a card: point to the path. Nothing goes to gbrain, MEMORY.md or any shared surface.
6. **The board is the truth.** Status comes from the Workboard (`workboard_list`), never from memory or from the last note.
7. **No duplicates.** Before creating a card, list the open cards labelled `src:rhythms`. Same subject already open: add the new evidence with `workboard_comment` instead.
8. **Read, never message.** A checkpoint reads the core agents' written work (reports, inbox, ledgers). It never sends them a message and never wakes them.

## Start of every run

`~/.local/bin/alta-rhythm context <checkpoint> --event <event id> --json` (the automation gives the event id; for a run on request leave `--event` out). It returns the period to read (`since`, `until`), the `note` path, the owner's card label (`wait_label`), the owner `overlays`, the `repos`, the `sources` that exist on this machine and the `last` run of each checkpoint. Read every overlay that exists, in order (`overlays/rhythms/rhythms.md`, then `overlays/rhythms/<skill>.md` of the owner's core repo): they win on language, limits, sources and autonomy. These ground rules always hold. A `warnings` line (no owner repo, unknown event) goes into the note.

## Cards

- Title `<Checkpoint> · <proposal>`, for example `Cleanup · retire the old export job`.
- Status `blocked`. Labels: the `wait_label`, `src:rhythms`, `rhythm:<checkpoint>`, `module:<MANIFEST id>` (the module it is about, else `rhythms`), and `private` when it touches private data. Priority P2, or P3 for a nice-to-have.
- Notes: the evidence (numbers, paths, command output), what yes does, what no does, the event id and the note path.
- The morning brief lists them from the board (`wait:<owner>`, `veto:*`).

## Notes and records

- One note per run, at the `note` path (`~/.local/share/rhythms/<date>-<checkpoint>.md`). Sections: Period, What I read, What I found, Proposals (card ids), Question. Plain English, short sentences, no em dashes.
- Close every run with `~/.local/bin/alta-rhythm record <checkpoint> <event_id> --note <note> --summary "<one line>"`. A run you could not finish gets no record: the automation tries once more after 6 h. Say why in the reply.

## Run a checkpoint on request

When the owner asks "run the scorecard now", follow that skill without an event: the context gives the period so far and the event id `manual-<date>`. Record it with that id. A run on request never replaces the scheduled one.

## Where it comes from (for the curious)

Only when the owner asks. The 24 h slots follow the Chinese organ clock; the weekly focus and the quarter modes follow the five phases (Wood, Fire, Earth, Metal, Water), with Earth as the stability window between two seasons. The cycle follows the lunar month and Holling's adaptive cycle: alpha (reorganise: Planning), r (grow: Check-in), K (conserve: Scorecard), omega (release: Cleanup). The quarterly review is a small Shmita, a pause to check the invariants. The full story, with its sources, is the explainer page (`alta-rhythm universe --open`).
