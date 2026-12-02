#!/bin/zsh
# bedtime-collect.sh [--dry-run [--offline]] : gather raw inputs for the bedtime briefing into ~/.local/share/bedtime-briefing/<date>/inputs.md
# --dry-run (off by default): write to a new temp dir instead, never touch today's inputs; prints the path.
# --offline (with --dry-run): skip the network sections (Gmail/Calendar, Plaud).
# Owner parts come through hooks (`alta-hook run briefing <point>`: evening-trend, evening-routine), owner values through
# `alta-hook param briefing <name>`; a missing or failing hook or optional tool leaves its section out, never fails.
# ALTA_HOOK (tests only): alta-hook binary to call, default the alta-hook of the checkout that holds this workflow
# (<checkout>/scripts/run/alta-hook).
DRY=0 OFF=0; for a in "$@"; do case "$a" in --dry-run) DRY=1 ;; --offline) OFF=1 ;; *) echo "unknown option $a" >&2; exit 64 ;; esac; done
[ $OFF = 1 ] && [ $DRY = 0 ] && { echo "--offline needs --dry-run" >&2; exit 64; }
export PATH="/opt/homebrew/bin:$HOME/.local/bin:$PATH"
HK="${ALTA_HOOK:-${ALTA_ENGINE:+$ALTA_ENGINE/scripts/run/alta-hook}}"; HK="${HK:-$HOME/.local/bin/alta-hook}"
net() { [ $OFF = 1 ] && { echo "(skipped: --offline)"; return 0; }; "$@"; }
hook() { "$HK" run briefing "$@" 2>/dev/null; }
param() { "$HK" param briefing "$1" 2>/dev/null; }
skiplog() { mkdir -p ~/.local/share/briefing; print -r -- "$(date +%Y-%m-%dT%H:%M:%S%z) briefing.tool:$1 missing $2" >> ~/.local/share/briefing/hooks.log; }
TZV=$(param timezone); LANGV=$(param language); LANGV=${LANGV:-English}
tzdate() { if [ -n "$TZV" ]; then TZ="$TZV" date "$@"; else date "$@"; fi; }
D=$(tzdate +%Y-%m-%d); T=$(tzdate -v+1d +%Y-%m-%d)
O=~/.local/share/bedtime-briefing/$D
[ $DRY = 1 ] && O=$(mktemp -d -t bedtime-briefing-dry)
mkdir -p $O; F=$O/inputs.md
{
echo "# Bedtime inputs $D"
AG=${commands[alta-google]:-$HOME/.local/bin/alta-google}
if [ -x $AG ] && $AG status >/dev/null 2>&1; then   # package google: direct to Google, any model
echo "\n## Calendar today + tomorrow (alta-google, direct; keep tomorrow before 13:00)"; net timeout 60 $AG events --days 2 2>&1 | head -50
echo "\n## Unread mail today (alta-google)"; net timeout 60 $AG mail --query "is:unread newer_than:1d" --max 5 2>&1 | head -10
else
echo "\n## Calendar today + tomorrow morning (via Claude Code connector)"
cd /tmp && net timeout 180 claude -p "Using only the Google Calendar connector (read-only): across every calendar the account can read, not only the primary one, list (1) today's events in ${TZV:-local} time and (2) tomorrow's events before 13:00. Title and time only. Then, using the Gmail connector read-only, list up to 5 unread emails from today that need a reply or a decision from the user (sender name, subject, the decision needed). Do not send, archive or modify anything. Plain text, $LANGV, no preamble." --allowedTools "mcp__claude_ai_Gmail__*" "mcp__claude_ai_Google_Calendar__*" 2>&1 | head -50
fi
echo "\n## Git activity today"
for r in ${(z)$(param git_repos)}; do r=${~r}; [ -d $r/.git ] && { echo "### $r"; git -C $r log --since="$D 00:00" --pretty='- %h %s' 2>/dev/null | head -25; }; done
if command -v plaud >/dev/null; then echo "\n## Plaud recordings today"; net plaud recent --days 1 2>&1 | head -15; else skiplog plaud-pull "plaud CLI not installed"; fi
if [ -e ~/.local/bin/health-receiver.py ]; then
  echo "\n## Health today (watch)"; /usr/bin/python3 -I ~/.local/bin/health-receiver.py brief $T 2>&1 | grep -E '^(Activité|Dernière|SANTE)' | sed 's/Activité hier/Activité aujourd hui/'
else skiplog health-watch "health-receiver.py not installed"; fi
echo "\n## Sunrise tomorrow"; if [ -e ~/.local/bin/sunrise.py ]; then python3 -I ~/.local/bin/sunrise.py; else echo SUNRISE_UNKNOWN; skiplog sunrise "sunrise.py not installed"; fi
S=$(hook evening-trend "$D"); [ -n "$S" ] && print -rl -- "" "$S"
S=$(hook evening-routine); [ -n "$S" ] && print -rl -- "" "$S"
echo "\n## Daily note"; cat ~/.openclaw/workspace/memory/$D.md 2>/dev/null || echo none
echo "\n## Open loops"; cat ~/.openclaw/workspace/memory/open-loops.md 2>/dev/null
} > $F 2>&1
echo $F
