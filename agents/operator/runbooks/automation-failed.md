# Runbook: automation run failed or overdue
Anomaly: `automation_failed <job id> <reason class>` (classes: quota, account, network, timeout, other).
1. Class `network` or `timeout`: wait one pulse; if the job has its own retry automation, do nothing.
2. Class `quota` or `account`: do not retry now. `operator-act requeue-card <job id>` creates one Workboard card
   "Rerun <automation name>" for the job's agent (idempotent per job and day); the dispatcher hands it out after the
   reset. Exclusions of R-042 apply: a job that sends to a third party is created `blocked`, `wait:<owner>`.
3. Class `other`, or the same job failed 3 runs in a row: incident card for main (P1) with the reason class.
4. Tell the owner only for a job the owner reads the same day (briefs) that will not be recovered before its usual time.
Never: run the job's prompt myself, edit or disable the automation.
