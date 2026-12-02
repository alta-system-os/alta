---
name: rhythm-checkin
description: Check-in checkpoint, about day 7 of each ~29.5-day cycle. Compares the Planning goals with what actually moved (commits, cards, the improve loop), flags what is stuck, and proposes turning what ran clean into a template. Proposes only.
---

# Check-in (workflow rhythms)

When: about day 7 of the cycle (the automation sends `rhythm-checkin for moon-first-quarter-<date>`), or when the owner asks how the cycle is going. Function: BUILD, keep what took root growing. It reads the Operator's written state and never messages the Operator. Ground rules: skill `rhythms`.

## 0. Start
- `~/.local/bin/alta-rhythm context checkin --event <event id> --json` (on request: no `--event`).
- Read the overlays that exist, in order.

## 1. Read (the period `since` .. `until`: the cycle so far)
- The Planning goals: the cards labelled `rhythm:planning` of this cycle (`last.planning`), and their status on the board.
- What moved: `git -C <repo> log --since <since> --oneline --no-merges` for each of `repos` (timeout 60 s). Count per module; read titles, not diffs.
- Runtime health: `~/.local/bin/operator-act status` (pulse age, anomalies, holds). Skip it when the command is missing.
- The improve loop: the decisions of the period in `sources.improve_ledger` (accepted, refused, demoted), and `~/.local/bin/alta-improve status`.
- Cards stuck: open cards with no change for 7 days or more, and cards `blocked` on someone other than the owner.

## 2. Decide
- Per goal: moving, stuck or not started, with the evidence in one line.
- Stuck: name the single missing input. When only the owner can give it, that is the question of this run.
- Memory channel (H8): a pattern that ran clean through the whole period (same fix applied twice, a manual step repeated) is a candidate playbook page or template. One card at most.
- A goal that clearly will not happen this cycle: propose to drop it or move it to the next Planning. Never drop it yourself.

## 3. Write
- The note: Period, Goals (moving, stuck, not started), What moved, Health, Template candidate, Question.
- At most two cards: `Check-in · unblock <goal>` and `Check-in · make <pattern> a template`. Dedupe against open `src:rhythms` cards.

## 4. Close
- `~/.local/bin/alta-rhythm record checkin <event_id> --note <note> --summary "<n> moving, <n> stuck"`.
- Reply for the owner: one line per goal, the card ids, the question. The sky name may follow in brackets (first quarter).

## Where it comes from
At the first quarter the Moon grows toward full. Holling's r phase is growth: exploit what took root. Its element is Wood.
