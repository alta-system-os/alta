#!/bin/zsh
# briefing-selftest.sh : offline selftest of the briefing tool's hook points (plan section 5, R-053).
# Temp HOME, a fake owner core repo and fake owner hooks: good, failing, slow, out-of-contract and missing. Runs both
# collects with --dry-run --offline under each scenario: every run must exit 0, good sections in, the others left out,
# the title default used when the title hook breaks, one hooks.log line per skipped hook. No network, no upload, no
# real owner file read (HOME is the temp dir). Section D: the brief composer (contracts, config, a failing owner
# hook gives one "indisponible" entry and exit 0, a record hook is refused, shadow-diff). Exit 1 on any failed assertion. Run with zsh by path; not executable, so never linked.
set -u
REALHOME="$HOME"; TOOL="${0:A:h}"; ENGINE="${ALTA_ENGINE:-$(sed -nE 's/^engine[[:space:]]*=[[:space:]]*"([^"]+)".*/\1/p' $HOME/.config/alta/system.toml 2>/dev/null | head -1)}"; ENGINE="${~ENGINE}"
# alta-hook comes from the Engine checkout ($ALTA_ENGINE, else `engine` in ~/.config/alta/system.toml)
HOOKBIN="$ENGINE/scripts/run/alta-hook"
[ -x "$HOOKBIN" ] || { echo "FAIL alta-hook not found at $HOOKBIN (set ALTA_ENGINE)"; exit 2; }
T=$(mktemp -d -t briefing-selftest); T=${T:A}; if [ -n "${KEEP:-}" ]; then echo "kept $T"; else trap 'rm -rf "$T"' EXIT; fi
H="$T/home"; C="$T/core"; mkdir -p "$H/.local/bin" "$C/overlays/briefing/hooks"
print -r -- 'schema = 1
owner = "fakeowner"
display_name = "Fake Owner"' > "$T/system.toml"
export HOME="$H" ALTA_OS_REPO="$C" ALTA_SYSTEM_TOML="$T/system.toml" ALTA_TOOL_DIRS="${TOOL:h}" ALTA_HOOK="$HOOKBIN" ALTA_ENGINE="${ENGINE:A}"
export ALTA_EXEC_APPROVALS="$T/none.json"
P=0 F=0
ok() { P=$((P+1)); print -r -- "PASS $1"; }
ko() { F=$((F+1)); print -r -- "FAIL $1"; }
chk() { local n="$1"; shift; if "$@"; then ok "$n"; else ko "$n"; fi; }
not() { local n="$1"; shift; if "$@"; then ko "$n"; else ok "$n"; fi; }
mk() { print -r -- "#!/bin/sh
$2" > "$C/overlays/briefing/hooks/$1"; chmod +x "$C/overlays/briefing/hooks/$1"; ln -sf "$C/overlays/briefing/hooks/$1" "$H/.local/bin/$1"; }
mk good-status 'echo "STATUS days_logged=7/7 avg_passion=7.1 avg_day=6.9"'
mk good-trend 'echo "7d (5/7 soirs) : day 7.0"; echo "- $1 fine"'
mk good-routine 'echo "- Read for 10 minutes."'
mk good-title 'echo "Fake Title $1 $2"'
mk failing 'echo partial; exit 4'
mk slow 'sleep 30; echo late'
mk too-long 'i=0; while [ $i -lt 40 ]; do echo "line $i"; i=$((i+1)); done'
mk bad-title 'echo "a/b/c"'
mk good-record 'echo "OK logged $1"'
LOG="$H/.local/share/briefing/hooks.log"
nlog() { local n; n=$(grep -c " briefing\.$1 " "$LOG" 2>/dev/null); print -r -- "${n:-0}"; }
reg() {  # reg <passion-status> <evening-trend> <evening-routine> <title>: command names, "-" = not registered
  local s="schema = 1
tool = \"briefing\"
contract_checked = { title = 1, evening-trend = 1, evening-log = 1, passion-status = 1, passion-log = 1, evening-routine = 1 }
" p
  local pts=(passion-status evening-trend evening-routine title) i=1
  for p in "$@"; do [ "$p" != - ] && s+="
[hooks.${pts[$i]}]
command = [\"$p\"]
"; i=$((i+1)); done
  print -r -- "$s" > "$C/overlays/briefing/hooks.toml"
}
collect() {  # collect <script> -> path of inputs.md in $OUT, exit code in $RC
  OUT=$(zsh "$TOOL/$1" --dry-run --offline 2>/dev/null); RC=$?
}
D=$(date +%Y-%m-%d)

print "== A. all hooks good"
reg good-status good-trend good-routine good-title
collect briefing-collect.sh; M=$OUT; chk "A morning collect exits 0" [ $RC -eq 0 -a -s "$M" ]
chk "A passion-status section in" grep -q '^## Passion check, last 7 days' "$M"
chk "A passion-status body in" grep -q '^STATUS days_logged=7/7' "$M"
collect bedtime-collect.sh; B=$OUT; chk "A bedtime collect exits 0" [ $RC -eq 0 -a -s "$B" ]
chk "A evening-trend section in" grep -q '^## Evening check, last 7 days' "$B"
chk "A evening-routine section in" grep -q '^- Read for 10 minutes.' "$B"
chk "A title from the owner hook" [ "$("$HOOKBIN" run briefing title morning 2026-11-25)" = "Fake Title morning 2026-11-25" ]
chk "A record hook passes its markers" [ "$("$HOOKBIN" run briefing passion-log 2026-11-25 day=7 passion=6 2>/dev/null | head -1)" = "FAIL briefing.passion-log missing: no hook registered" ]
chk "A no hooks.log line for good hooks" [ "$(nlog passion-status)$(nlog evening-trend)$(nlog evening-routine)$(nlog title)" = "0000" ]
rm -rf "${M:h}" "${B:h}"

print "== B. failing, slow, out-of-contract hooks"
reg failing too-long slow bad-title
collect briefing-collect.sh; M=$OUT; chk "B morning collect exits 0" [ $RC -eq 0 -a -s "$M" ]
not "B failing passion-status left out" grep -q 'Passion check' "$M"
not "B failing hook's partial output not leaked" grep -q '^partial' "$M"
collect bedtime-collect.sh; B=$OUT; chk "B bedtime collect exits 0" [ $RC -eq 0 -a -s "$B" ]
not "B out-of-contract evening-trend (40 > 15 lines) left out" grep -q 'Evening check' "$B"
not "B slow evening-routine (timeout 10 s) left out" grep -qE 'Evening shutdown|late' "$B"
chk "B other bedtime sections still there" grep -q '^## Open loops' "$B"
chk "B out-of-contract title: default with display name" [ "$("$HOOKBIN" run briefing title bedtime 2026-11-25)" = "Fake Owner bedtime 2026-11-25" ]
chk "B one hooks.log line per skip" [ "$(nlog passion-status)$(nlog evening-trend)$(nlog evening-routine)$(nlog title)" = "1111" ]
rm -rf "${M:h}" "${B:h}"

print "== C. missing hooks (no registry at all) and a record hook"
rm -f "$C/overlays/briefing/hooks.toml"; : > "$LOG"
collect briefing-collect.sh; M=$OUT; chk "C morning collect exits 0" [ $RC -eq 0 -a -s "$M" ]
collect bedtime-collect.sh; B=$OUT; chk "C bedtime collect exits 0" [ $RC -eq 0 -a -s "$B" ]
not "C no owner section" grep -qE 'Passion check|Evening check|Evening shutdown' "$M" "$B"
chk "C title default" [ "$("$HOOKBIN" run briefing title morning 2026-11-25)" = "Fake Owner morning 2026-11-25" ]
chk "C one hooks.log line per missing hook" [ "$(nlog passion-status)$(nlog evening-trend)$(nlog evening-routine)$(nlog title)" = "1111" ]
reg - - - -; print -r -- '
[hooks.passion-log]
command = ["good-record"]' >> "$C/overlays/briefing/hooks.toml"
chk "C record hook: OK marker passed through" [ "$("$HOOKBIN" run briefing passion-log 2026-11-25 day=7 passion=6)" = "OK logged 2026-11-25" ]
chk "C record hook missing: FAIL marker, exit 0" [ "$("$HOOKBIN" run briefing evening-log 2026-11-25 day=7; echo rc=$?)" = "FAIL briefing.evening-log missing: no hook registered
rc=0" ]
chk "C params: tool default without owner value" [ "$("$HOOKBIN" param briefing journal_folder)" = "/Alta" ]
chk "C contract check of the fake registry exits 0" "$HOOKBIN" check briefing --no-approvals
not "C no real owner file read: inputs come from the temp HOME" grep -qF "$REALHOME/" "$M" "$B"
rm -rf "${M:h}" "${B:h}"
print "== D. brief composer (brief-compose.py): contracts, config, failing hook, refused record hook"
q() { "$@" >/dev/null 2>&1; }
CP="$TOOL/brief-compose.py"; KWR="$REALHOME/.config/alta/privacy-keywords.txt"
if [ -r "$KWR" ]; then export ALTA_PRIVACY_KEYWORDS="$KWR"; else print -r -- "zz-no-such-keyword" > "$T/kw.txt"; export ALTA_PRIVACY_KEYWORDS="$T/kw.txt"; fi
for b in "$TOOL"/blocks/*(/); do chk "D contract ${b:t}" q /usr/bin/python3 -I "$CP" contract "$b"; done
chk "D config parses, every block id resolves" q /usr/bin/python3 -I "$CP" check
mkdir -p "$T/bad/weather"; cp "$TOOL/blocks/weather/"* "$T/bad/weather/"; print -r -- "# runs good-status" >> "$T/bad/weather/collect.py"
not "D contract FAILs on an owner script name in a block" q /usr/bin/python3 -I "$CP" contract "$T/bad/weather"
reg failing - - -; : > "$LOG"
CO=$(/usr/bin/python3 -I "$CP" compose --slot morning --date 2026-11-25 --blocks hook:passion-status,hook:title); RC=$?
J="$H/.local/share/briefing/compose/out/2026-11-25-morning.json"
chk "D compose with a failing owner hook exits 0" [ $RC -eq 0 -a -s "$J" ]
chk "D exactly one indisponible line" [ "$(print -r -- "$CO" | grep -c indisponible)" = 1 ]
jb() { /usr/bin/python3 -I -c 'import json,sys
b={x["id"]: x for x in json.load(open(sys.argv[1]))["blocks"]}
sys.exit(0 if b["hook:passion-status"]["status"] == "indisponible"
         and b["hook:title"]["items"][0]["text"] == "Fake Owner morning 2026-11-25" else 1)' "$J"; }
chk "D failing hook is the indisponible entry, title hook still answers (default)" jb
CO=$(/usr/bin/python3 -I "$CP" compose --slot morning --date 2026-11-25 --blocks hook:passion-log,no-such-block); RC=$?
chk "D record hook and unknown block: exit 0" [ $RC -eq 0 ]
chk "D record hook refused, never run" [ "$(print -r -- "$CO" | grep -c 'hook:passion-log: indisponible (.*refused')" = 1 ]
chk "D unknown block: one indisponible entry" [ "$(print -r -- "$CO" | grep -c 'no-such-block: indisponible')" = 1 ]
mkdir -p "$T/live/2026-11-25"; print -r -- "# Inputs 2026-11-25

## Passion check, last 7 days
STATUS days_logged=7/7" > "$T/live/2026-11-25/inputs.md"
/usr/bin/python3 -I "$CP" compose --slot morning --date 2026-11-25 --blocks hook:passion-status >/dev/null
DO=$(BRIEF_LIVE_DIR="$T/live" /usr/bin/python3 -I "$CP" shadow-diff 2026-11-25); RC=$?
chk "D shadow-diff exits 0 and writes its report" [ $RC -eq 0 -a -s "$H/.local/share/briefing/compose/shadow/2026-11-25.md" ]
chk "D shadow-diff sees the live-only section" grep -q 'live only (compose indisponible)' "$H/.local/share/briefing/compose/shadow/2026-11-25.md"
print "briefing selftest: $P/$((P+F)) passed"
[ $F -eq 0 ]
