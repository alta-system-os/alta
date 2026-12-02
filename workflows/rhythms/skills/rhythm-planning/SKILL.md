---
name: rhythm-planning
description: Planning checkpoint at the start of each ~29.5-day cycle. Reads what the last cycle shipped, measured and released, then proposes one to three goals and at most two build slots as cards for the owner. Proposes only.
---

# Planning (workflow rhythms)

When: day 0 of the cycle (the automation "Daemon · rhythm" sends `rhythm-planning for moon-new-<date>`), or when the owner asks for a plan for the cycle. Function: RESERVE to BUILD, what the last cycle freed becomes the plan for this one. It reads the Architect's written work and never messages the Architect. Ground rules: skill `rhythms`.

## 0. Start
- `~/.local/bin/alta-rhythm context planning --event <event id> --json` (on request: no `--event`).
- Read the overlays that exist, in order. They win on language, limits, sources and autonomy.

## 1. Read (the period `since` .. `until`: the cycle that just closed)
- The last cycle's notes: `last.scorecard.note` and `last.cleanup.note`. What was measured, what was released, which proposals the owner refused.
- The board (`workboard_list`): open cards, oldest first; cards with the `wait_label` or `veto:*`; what closed in the period.
- `sources.manifest`: modules by `phase:`. Count those in `phase: build` (control Metal to Wood, H2: at most 2).
- `sources.inbox`: `ideas.md`, `questions.md` and the last `weekly-<date>.md`. Undecided ideas are candidates, never promises.
- The mode: `~/.local/bin/alta-mode get` and the quarter line of `alta-rhythm now`. A debug or rest quarter asks for repair or low load, not for new builds.

## 2. Decide
- One to three goals for the cycle, each measurable at the Scorecard: what done looks like, in one line.
- Build slots: at most two modules in `phase: build` at once (H2). Two already: propose finishing one first, never a third.
- What waits: name it in the note, so the owner sees it was considered.
- What the owner refused last cycle stays refused unless something changed. Say what changed.

## 3. Write
- The note: Period, What I read, The last cycle in three lines, Proposed goals, Build slots, What waits, Question.
- One card per goal, `Planning · <goal>`, with the measure and the evidence in its notes. A build slot is a card `Planning · open a build slot for <module>`.
- At most one question, usually "Which goal comes first?".

## 4. Close
- `~/.local/bin/alta-rhythm record planning <event_id> --note <note> --summary "<the goals in one line>"`.
- Reply for the owner: "Cycle <number>, Planning", the goals with their card ids, the question. The sky name may follow in brackets (new moon).

## Where it comes from
The new moon is the dark start of the lunar month. In Holling's adaptive cycle it is alpha, reorganisation: what the last cycle released is recombined into a plan. Its element is Water, the reserve that feeds the next growth.
