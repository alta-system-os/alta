---
name: rhythm-quarterly
description: Quarterly review at each equinox and solstice. Looks back over the quarter's Scorecards and Cleanups, checks the invariants and the decisions coming due, reviews budgets and limits, and proposes the system mode for the next quarter. The owner chooses; it never changes the mode itself.
---

# Quarterly review (workflow rhythms)

When: on each equinox and solstice (the automation sends `rhythm-quarterly for season-<season>-<date>`), or when the owner asks for a look back over the quarter. On the December solstice in the north (June in the south) the Charter review follows it in the same run: finish this one first. Function: STATE, a pause to check the system before the next quarter. It reads the Architect's and the Guardian's written work and never messages them. Ground rules: skill `rhythms`.

## 0. Start
- `~/.local/bin/alta-rhythm context quarterly --event <event id> --json` (on request: no `--event`).
- Read the overlays that exist, in order.

## 1. Look back (the period `since` .. `until`: the quarter that ends)
- The checkpoint notes of the quarter in `sources.notes` (Planning, Check-in, Scorecard, Cleanup): goals kept and missed, hypotheses that held or failed, endings done.
- `~/.local/bin/alta-rhythm measure --since <since> --until <until> --json`: the quarter in numbers.
- The board: what shipped, what is still open from the first cycle of the quarter.

## 2. Check the invariants (`sources.lifecycle`, section 4)
A short pass, one line each, holds or not, with the evidence:
- Budgets: RAM below 85 %, one heavy job at a time, at most two modules in build.
- The charter and each agent's write scope: no agent wrote outside its scope (the Reviewer's reports of the quarter).
- Nothing deleted without the owner; dissolutions planned, never automatic.
- Controls still in WARN, unless the owner made one blocking.

## 3. Look ahead
- Decisions coming due: `~/.local/bin/decision-cache.py due --within 100`. Each expiring decision is a line in the note; the ones that need the owner become one card.
- Modules with a review or retirement date in the next quarter (`sources.manifest`).
- The mode: `alta-rhythm now` gives the quarter that begins and the mode it suggests (`mode.suggested`, `quarter.mode`); `~/.local/bin/alta-mode get` gives the current one. Propose a mode for the quarter, with one line of why. The suggestion is a default, not a rule: say when the evidence points elsewhere (an incident-heavy quarter asks for debug, a launch planned asks for launch).

## 4. Write
- The note: Period, The quarter in numbers, Invariants, Decisions due, Proposed mode, Question.
- At most three cards: `Quarterly review · mode <mode> for <season>` (yes runs `alta-mode set <mode> --by owner --reason "quarterly review <event_id>"`, done by you only after the yes), one for the decisions due, one for an invariant that does not hold.
- Never run `alta-mode set` in this run.

## 5. Close
- `~/.local/bin/alta-rhythm record quarterly <event_id> --note <note> --summary "<quarter in one line>; proposed mode <mode>"`.
- This record closes the major version (v1.x becomes v2.0). Pass what the next version must keep as `--seed "<text>"`, one per seed, at most 7: an invariant that does not hold, a decision still due, a gap that came back every month. Fewer is better; none is allowed. `alta-rhythm versions` shows the current version and its seeds.
- Reply for the owner: the quarter in three lines, the proposed mode and why, the card ids, the question (usually: "Mode <mode> for the next quarter?"). The sky name may follow in brackets (winter solstice).

## Where it comes from
Equinoxes and solstices turn the seasons. The Chinese five phases give each season an element (spring Wood, summer Fire, autumn Metal, winter Water) and put Earth, the centre, in the 18 days between them: the stability window. The review itself is a small Shmita, the sabbatical pause of Leviticus 25, kept every quarter to check the invariants.
