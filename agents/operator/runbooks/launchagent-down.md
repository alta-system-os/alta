# Runbook: LaunchAgent not running
Anomaly: `launchagent_down <label>` (label matches `ai.altasystem.*`).
1. `operator-act launchagent-status <label>` → exit code and last exit status.
2. `operator-act launchagent-kickstart <label>` (runs `launchctl kickstart`, never `bootout` or `unload`).
3. Wait for the next pulse line or run `operator-act status`; healthy → card comment, stop.
4. Still down after 2 kickstarts → incident card for main (P1), tell the owner: which job, since when, last exit code.
Never: edit the plist, load a LaunchAgent that is not already installed.
