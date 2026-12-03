---
name: rhythm-cleanup
description: Cleanup checkpoint, about day 22 of each ~29.5-day cycle. Proposes up to three chosen endings (modules, automations, cards or files to archive or retire), each backed by 30 days of usage evidence, and reviews the limits. Archives only on the owner's yes, never deletes.
---

# Cleanup (workflow rhythms)

When: about day 22 of the cycle (the automation sends `rhythm-cleanup for moon-last-quarter-<date>`), or when the owner asks what can go. Function: AUDIT, chosen endings cost less than endings you suffer (H6). It reads the Guardian's and the Operator's written state and never messages them. Ground rules: skill `rhythms`.

## 0. Start
- `~/.local/bin/alta-rhythm context cleanup --event <event id> --json` (on request: no `--event`).
- Read the overlays that exist, in order. Only an overlay can allow veto cards (A1) for this checkpoint.

## 1. Find candidates
- Modules in `sources.manifest` with no commit in 30 days (`git -C <repo> log --since "30 days ago" -- <module files>`) and no run of their automations in 30 days (`openclaw automations list --all --json`: last run).
- Automations that failed every run of the period, or were disabled more than 30 days ago.
- Open cards with no activity for 30 days (board), and proposals the owner never answered.
- The retention and pruning proposals of the Reviewer's last weekly report (`sources.reviewer_reports`).

## 2. Keep only what the evidence supports (H5: never archive what is used)
- Each candidate needs 30 days of usage evidence: last commit, last run, last read by another module (`sources.manifest`, the owner's DEPENDENCIES.md). Less than 30 days of telemetry: not proposed, say so in the note.
- Something else depends on it: not proposed.
- At most three endings per cycle. Rank by what they free (load, attention, risk), not by count.
- Every ending is reversible: archive to `~/.local/share/archive/<date>/`, disable an automation, close a card. Deleting user data is A2: never proposed as automatic, and never part of this checkpoint.

## 3. Review the limits (`sources.lifecycle`, section 2)
- Put the limits next to the last Scorecard (`last.scorecard.note`): RAM threshold, at most two modules in build, backups declared, 30 days before an archive.
- A limit hit every week, or never hit at all, is a candidate change: one line in the note and at most one card. Never edit a limit.

## 4. Write
- The note: Period, Candidates considered, Proposed endings (what, evidence, what depends on it, how to undo), Limits, Question.
- One card per ending, `Cleanup · archive <what>` or `Cleanup · retire <what>`: `blocked` with the `wait_label` (default). With A1 allowed by the overlay: `scheduled` with `veto:<now + 72 h>` instead, listed in the morning brief.
- The owner's yes (or a veto window that ends) is the go: then archive or disable as a normal task, with proof on the card.

## 5. Close
- `~/.local/bin/alta-rhythm record cleanup <event_id> --note <note> --summary "<n> endings proposed"`.
- This record closes the minor version (v1.2 becomes v1.3). Pass what the next version must keep as `--seed "<text>"`, one per seed, at most 7: an ending still waiting for a yes, a limit that keeps being hit, a lesson from what was let go. Fewer is better; none is allowed. `alta-rhythm versions` shows the current version and its seeds.
- Reply for the owner: the endings with their evidence in one line each, the card ids, the question. The sky name may follow in brackets (last quarter).

## Where it comes from
At the last quarter the Moon wanes. Holling's omega is release: what is let go frees resources for the next cycle. Its element is Metal, which cuts and sorts.
