#!/bin/zsh
# briefing-annot-watch.sh : cheap check for new handwriting on today's briefing. Prints one marker:
#   ASK_SCORE                  it is past 11:00, no score logged for yesterday in the owner's score log, not asked yet today
#                              (param score_log: a CSV whose lines start with "<YYYY-MM-DD>,"; empty = never asks)
#   IDLE
# Time zone from `alta-hook param briefing timezone` (empty: machine local time).
HK="${ALTA_HOOK:-${ALTA_ENGINE:+$ALTA_ENGINE/scripts/run/alta-hook}}"; HK="${HK:-$HOME/.local/bin/alta-hook}"
TZV=$("$HK" param briefing timezone 2>/dev/null)
tzdate() { if [ -n "$TZV" ]; then TZ="$TZV" date "$@"; else date "$@"; fi; }
D=$(tzdate +%Y-%m-%d); Y=$(tzdate -v-1d +%Y-%m-%d); H=$(tzdate +%H)
S=~/.local/share/morning-briefing/watch-state; mkdir -p $S
L=$("$HK" param briefing score_log 2>/dev/null); L=${~L}
if [ -n "$L" ] && [ "$H" -ge 11 ] && ! grep -q "^$Y," "$L" 2>/dev/null && [ ! -f $S/$D.asked ]; then
  touch $S/$D.asked; echo ASK_SCORE; exit 0
fi
echo IDLE
