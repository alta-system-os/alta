---
name: rhythm-scorecard
description: Scorecard checkpoint, about day 15 of each ~29.5-day cycle. Measures the cycle with numbers (lifecycle hypotheses H1-H9, the Planning goals, backups, what the system did on its own) and reads them to the owner in plain language. Proposes only.
---

# Scorecard (workflow rhythms)

When: about day 15 of the cycle (the automation sends `rhythm-scorecard for moon-full-<date>`), or when the owner asks how the system is doing. Function: STATE, measure what the cycle built. It reads the Reviewer's reports and never messages the Reviewer. Ground rules: skill `rhythms`.

## 0. Start
- `~/.local/bin/alta-rhythm context scorecard --event <event id> --json` (on request: no `--event`).
- Read the overlays that exist, in order. An overlay may add the owner's own measures.

## 1. Measure (the period `since` .. `until`: the cycle so far)
- `~/.local/bin/alta-rhythm measure --since <since> --until <until> --json`: pulses, gaps over 2 h, failed pulses, RAM-low samples, heavy-job overlaps, Gateway down, lowest free memory and disk, build modules, anomalies by kind.
- Backups: `~/.local/bin/alta-backup status --all` (last snapshot age, last verify and restore test).
- Runtime errors: `~/.local/bin/operator-act status` (skip when missing).
- The Reviewer's view: the `reviewer-report-<date>.md` files of the period in `sources.reviewer_reports`. Their findings and counts, not their full text.
- The Planning goals: the `rhythm:planning` cards of this cycle and their status on the board.
- On its own: cards the agents closed in the period without the owner (labels `src:improve`, `src:reviewer`, the dispatcher), and A1 veto cards that went through.

## 2. Score the hypotheses (`sources.lifecycle`, section 6)
One row each: hypothesis, measure, value, verdict (holds, fails, no data).
- H1 resources prevent freezes: `ram_low`, `heavy_overlap`, `gaps_over_2h` (asleep or frozen: check the night window), `failed`.
- H2 limited BUILD ships more: `build_modules_max` (at most 2), what moved from build to run in the period.
- H3 an untested backup does not exist: restore test green this week; RUN modules without `backup:` in `sources.manifest`.
- H4 visible phase prevents orphans: modules with no commit and no run for 30 days; automation errors found within 24 h.
- H5 to H9 when data exists, else "no data" (never invent a number).
A hypothesis that fails three Scorecards in a row (read the earlier Scorecard notes in `sources.notes`) is proposed for removal at the next Charter review: say so in the note.

## 3. Write
- The note: Period, The numbers (the table), Goals (done, partly, not), What the system did on its own, What I propose, Question.
- At most two cards: a failing hypothesis becomes `Scorecard · fix <what fails>`; a missing measure becomes `Scorecard · measure <what>`.
- After the second Scorecard (`alta-rhythm records`), compare with the Architect's monthly improve pass (`~/.local/share/improve/<date>/monthly.md`). If they overlap, propose once, as a card, to fold the monthly pass into the Scorecard. Never change that automation yourself.

## 4. Close
- `~/.local/bin/alta-rhythm record scorecard <event_id> --note <note> --summary "<n> hold, <n> fail, <n> no data; goals <done>/<total>"`.
- Reply for the owner in plain language: three lines of numbers that matter, the goals, the card ids, the question. The sky name may follow in brackets (full moon).

## Where it comes from
The full moon is the cycle at its fullest. Holling's K phase is conservation: the moment to gather and measure what the cycle built. Its element is Earth, the centre that holds the state.
