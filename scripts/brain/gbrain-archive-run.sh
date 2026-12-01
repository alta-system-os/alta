#!/bin/zsh
# Refresh the Obsidian snapshot vault of gbrain every 30 min (LaunchAgent ai.altasystem.gbrain-archive).
# Conversation archiving, embedding and fact extraction are done by gbrain autopilot (com.gbrain.autopilot),
# which reads OpenClaw sessions because ~/.gbrain/env puts ~/.openclaw/bin on its PATH.
set -u
export PATH="$HOME/.openclaw/bin:$HOME/.bun/bin:$HOME/.local/bin:/opt/homebrew/bin:/usr/bin:/bin"
echo "== $(date '+%F %T')"
"$HOME/.local/bin/gbrain-obsidian-sync.sh" 2>&1 | tail -1
