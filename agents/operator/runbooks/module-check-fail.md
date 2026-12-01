# Runbook: a module check fails
Anomaly: `check_fail <module id>`.
1. `operator-act status --checks` (runs `alta-os-check --live`) once more: a single FAIL can be a transient probe.
2. Still FAIL: read the module's playbook page "Traps" section (path from MANIFEST `playbook`).
3. If the module has a LaunchAgent that is down → runbook launchagent-down. Otherwise no repair of mine applies.
4. Incident card for the module's `owner` agent (P1, `module:<id>`), with the FAIL lines.
5. Third FAIL of the same module in 7 days: tell the Architect (candidate for `phase: paused`, an A0 decision of the Architect).
