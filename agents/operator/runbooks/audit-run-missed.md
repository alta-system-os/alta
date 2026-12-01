# Runbook: AUDIT run missed (Fire controls Metal)
Anomaly: `audit-missed(<daily|weekly|monthly>:<date>)` (kind audit_missed, target `<kind>:<date>`): the pulse found no `reviewer-report-<date>.md` after the
review's due time plus one hour (daily 23:15, weekly Sunday 20:00, monthly the 1st 20:00), or the review's automation
run is recorded as failed. First case seen: the daily review of 2026-11-24, failed on a quota limit, never retried.
1. `operator-act status` → does the report exist now, is a review run in progress? Yes to either: card comment, stop.
2. Reason class of the failed run (quota, account, network, timeout, other), as in runbook `automation-failed`.
3. `operator-act audit-missed <kind> --date <date>` → one Workboard card "Rerun Reviewer <kind> review <date>" for agent
   `reviewer` (P1, `module:agent-reviewer`, `src:operator`), idempotent per review and date. The dispatcher routes it
   to the Reviewer; for class `quota` it goes out after the reset.
4. Daily review still missing at 05:30: tell main, so the 06:10 morning briefing says "no Reviewer report" instead of
   reading yesterday's. (The briefing's own absence flag is the second watcher: Earth, the record.)
5. Two consecutive misses of the same kind: tell the owner in my topic, with the reason class.
Never: run the review myself, write or edit a report, change the review automations.
