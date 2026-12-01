#!/bin/zsh
# remarkable-night-writes.sh [rm-write-queue.py apply options]   (workflow remarkable, alta-system/workflows)
# Night run of the agent's queued handwriting additions: rm-write-queue.py apply (package remarkable) with the night
# report in the OpenClaw workspace memory (read by the morning briefing). Called by the automation
# "reMarkable night writes". Workspace: $OPENCLAW_WORKSPACE, default ~/.openclaw/workspace.
WS=${OPENCLAW_WORKSPACE:-$HOME/.openclaw/workspace}
RWQ=${RM_WRITE_QUEUE:-$HOME/.local/bin/rm-write-queue.py}
[[ -x $RWQ ]] || { print "FAILED rm-write-queue.py missing at $RWQ (install the remarkable package)"; exit 1; }
exec $RWQ apply --report-dir $WS/memory "$@"
