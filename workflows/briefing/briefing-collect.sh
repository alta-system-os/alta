#!/bin/zsh
# briefing-collect.sh [--dry-run [--offline]] : gather raw inputs for the morning briefing into ~/.local/share/morning-briefing/<date>/inputs.md
# --dry-run (off by default): write to a new temp dir instead, never touch today's inputs; prints the path.
# --offline (with --dry-run): skip the network sections (weather, AI news, Gmail/Calendar, Plaud); local sections only.
# Owner parts come through hooks (`alta-hook run briefing <point>`, module.toml of this workflow) and owner values through
# `alta-hook param briefing <name>`; a missing or failing hook leaves its section out and never fails the collect.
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
D=$(tzdate +%Y-%m-%d); O=~/.local/share/morning-briefing/$D
[ $DRY = 1 ] && O=$(mktemp -d -t morning-briefing-dry)
mkdir -p $O; F=$O/inputs.md
{
echo "# Inputs $D"
LOC=$(python3 -I -c "import json,os;d=json.load(open(os.path.expanduser('~/.local/share/bedtime-briefing/location.json')));print('%s,%s'%(d['lat'],d['lon']))" 2>/dev/null)
echo "\n## Sunrise today"; if [ -e ~/.local/bin/sunrise.py ]; then python3 -I ~/.local/bin/sunrise.py; else echo SUNRISE_UNKNOWN; skiplog sunrise "sunrise.py not installed"; fi
echo "\n## Weather (current location)"; net curl -s -m 15 "https://wttr.in/$LOC?format=%C+%t+(ressenti+%f),+humidité+%h,+pluie+%p&lang=$(param weather_lang)" || echo unavailable
echo "\n\n## AI news (last 30h)"; net python3 -I "${0:A:h}/ai-news.py" 30 | head -40
# All calendars, not only the primary one: events on secondary calendars were missed (idea from alta-brain-setup PR #11).
AG=${commands[alta-google]:-$HOME/.local/bin/alta-google}
if [ -x $AG ] && $AG status >/dev/null 2>&1; then   # package google: direct to Google, any model
echo "\n## Gmail + Calendar (alta-google, direct)"
echo "### Calendar today (every shown calendar)"; net timeout 60 $AG events --days 1 2>&1 | head -40
echo "### Unread mail (last 2 days)"; net timeout 60 $AG mail --query "is:unread newer_than:2d" --max 8 2>&1 | head -20
else
echo "\n## Gmail + Calendar (via Claude Code connectors)"
cd /tmp && net timeout 240 claude -p "Using only the Gmail connector and, if available, a Google Calendar connector: (1) list today's calendar events in ${TZV:-local} time, across every calendar the account can read, not only the primary one (or the single word NO_CALENDAR if no calendar tool exists); (2) list the up to 8 most important unread emails from the last 36 hours: sender, subject, one line on why it matters and whether action is needed. Classify from sender/subject/snippet; do not send, archive or modify anything. Plain text, $LANGV, no preamble." --allowedTools "mcp__claude_ai_Gmail__*" "mcp__claude_ai_Google_Calendar__*" 2>&1 | head -60
fi
SYNC=$(param syncthing_folders)
echo "\n## Data collection status"
if [ -n "$SYNC" ]; then
  K=$(syncthing cli config gui apikey get 2>/dev/null)
  for f in ${(z)SYNC}; do curl -s -H "X-API-Key: $K" "http://127.0.0.1:8384/rest/db/status?folder=$f" | python3 -I -c 'import json,sys;d=json.load(sys.stdin);print("- sync",sys.argv[1],d["state"],d["localFiles"],"/",d["globalFiles"],"files, remaining",round(d["needBytes"]/1e9,1),"GB")' $f 2>/dev/null; done
fi
if command -v plaud >/dev/null; then echo "- new Plaud recordings (24h):"; net plaud recent --days 1 2>&1 | grep -E '^\s+of_' | head -10; else skiplog plaud-pull "plaud CLI not installed"; fi
S=$(hook passion-status "$D"); [ -n "$S" ] && print -rl -- "" "$S"
echo "\n## Open loops"; cat ~/.openclaw/workspace/memory/open-loops.md 2>/dev/null
} > $F 2>&1
echo $F
