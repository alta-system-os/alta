---
name: rhythm-charter
description: Charter review once a year, at the start of winter. Proposes the rules that held all year for the charter and the hypotheses that failed for removal, with the exact amendment text. Never edits the charter, never opens a branch.
---

# Charter review (workflow rhythms)

When: once a year, on the winter solstice (December in the north, June in the south), right after the Quarterly review of the same day (the automation sends `rhythm-charter for season-winter-<date>`), or when the owner asks for it. Function: AUDIT to STATE, lessons climb into the charter (H8). It reads the Reviewer's and the Architect's written work and never messages them. Ground rules: skill `rhythms`.

## 0. Start
- `~/.local/bin/alta-rhythm context charter --event <event id> --json` (on request: no `--event`).
- Read the overlays that exist, in order. Finish the Quarterly review first when both are due.

## 1. Read (the period `since` .. `until`: the year)
- The year's checkpoint notes in `sources.notes`: every Scorecard table (which hypotheses held, failed, had no data), every Cleanup (endings done, limits changed), every Quarterly review (invariants, modes).
- `sources.rules_registry`: the rules, their why, their exceptions over the year.
- `sources.lifecycle`, sections 2, 4 and 6: the controls, the invariants and the hypotheses H1-H9.
- The charter: `ARCHITECT.md` of the Engine and the owner's charter addendum in the core repo (`agents/architect/addenda/charter-addendum.md`, or `architect/owner.md` in an older layout).

## 2. Decide
- Into the charter: a rule that held all year, was never excepted, and protected something real (an incident it prevented, a Scorecard number it kept). At most three.
- Out: a hypothesis that failed three Scorecards or more in the year, or a rule nobody needed. A principle that fails its test is dropped (lifecycle.md).
- Kept as is: everything else. Say so in one line, so the owner sees the whole review.
- Every proposal carries its evidence: the notes, the numbers, the incidents.

## 3. Write
- The note: The year in numbers, Hypotheses (held, failed, no data), Rules into the charter, Rules and hypotheses out, Exact amendment text, Question.
- The exact amendment text: the lines to add or remove, quoted as they would read in the charter, in the note only. No file edit, no branch, no commit.
- One card, `Charter review · <year> amendments`, with the note path. The owner's yes makes it a normal task (a branch, the review gate), done later and not by this run.

## 4. Close
- `~/.local/bin/alta-rhythm record charter <event_id> --note <note> --summary "<n> in, <n> out"`.
- Reply for the owner: the year in two lines, the amendments in one line each, the card id, the question (usually: "Do you accept these amendments?"). The sky name may follow in brackets (winter solstice).

## Where it comes from
The winter solstice is the longest night, when the year turns. Its element is Water: rest, and the seed of the next year. Holling's adaptive cycles nest (panarchy): the slow levels, the year and the charter, remember what the fast ones learned.
