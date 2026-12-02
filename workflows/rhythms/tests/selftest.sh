#!/bin/zsh
# tests/selftest.sh (workflow rhythms of alta-system/workflows): offline, temp HOME, temp skills dir. Exit 1 on any failure.
#   1. the skills: frontmatter name and description only, name = folder, no em dash, no {{placeholder}}; each checkpoint
#      skill starts with `alta-rhythm context <id>` and ends with `alta-rhythm record <id>`
#   2. scripts/install.sh: COPY, then KEEP (idempotent), a changed live copy is archived (never deleted), --dry-run
#      writes nothing, the pages are rendered into the temp HOME
#   3. the Engine's clock with the skills: due lists the checkpoint as pending once its skill is installed and as done
#      after `alta-rhythm record`; context gives the owner's card label from a fake owner config
#   4. scripts/check.sh --no-selftest: no FAIL on the installed temp HOME; alta-rhythm selftest
# The Engine (alta-rhythm) is found through ALTA_ENGINE, else `engine` in ~/.config/alta/system.toml, else the Engine
# checkout that holds this folder.
set -u
ROOT=${0:A:h:h}; f=0
E=${ALTA_ENGINE:-$(sed -nE 's/^engine[[:space:]]*=[[:space:]]*"([^"]+)".*/\1/p' $HOME/.config/alta/system.toml 2>/dev/null | head -1)}; E=${~E}
[[ -x $E/scripts/run/alta-rhythm ]] || E=${ROOT:h:h}
say() { print -r -- "$1 $2"; [[ $1 == FAIL ]] && f=$((f+1)); return 0; }
if [[ ! -x $E/scripts/run/alta-rhythm ]]; then say FAIL "no Engine with scripts/run/alta-rhythm (set ALTA_ENGINE)"; print "END selftest fail=$f"; exit 1; fi
T=$(mktemp -d -t rhythms-selftest.XXXXXX); trap 'rm -rf "$T"' EXIT
H=$T/home; S=$T/skills
mkdir -p $H/.local/bin $H/.config/alta $S $T/core/overlays/rhythms
ln -s $E/scripts/run/alta-rhythm $H/.local/bin/alta-rhythm
print -r -- $'owner = "fakeowner"\nos_repo = "'$T/core$'"' > $H/.config/alta/system.toml
envr() { env -u ALTA_WORKSHOP_SKILLS -u ALTA_RHYTHM_DIR -u ALTA_OS_REPO -u ALTA_OWNER -u ALTA_SYSTEM_TOML -u ALTA_LIFECYCLE_CONFIG \
         -u ALTA_LIFECYCLE_DIR HOME=$H "$@"; }
SKILLS=(rhythms rhythm-planning rhythm-checkin rhythm-scorecard rhythm-cleanup rhythm-quarterly rhythm-charter)

# 1. the skills
for s in $SKILLS; do
  m=$ROOT/skills/$s/SKILL.md
  [[ -f $m ]] || { say FAIL "skills/$s/SKILL.md missing"; continue; }
  head=$(awk 'NR == 1 && $0 == "---" { f = 1; next } f && $0 == "---" { exit } f' $m)   # frontmatter; BSD and GNU awk
  keys=$(print -r -- $head | sed -nE 's/^([a-z_]+):.*/\1/p' | tr '\n' ' ')
  [[ $keys == "name description " ]] && say OK "$s: frontmatter name, description" || say FAIL "$s: frontmatter keys '$keys'"
  [[ $(print -r -- $head | sed -n 's/^name: *//p') == $s ]] || say FAIL "$s: name is not the folder name"
  grep -q $'\xe2\x80\x94' $m && say FAIL "$s: em dash in the skill text"
  grep -q '{{' $m && say FAIL "$s: unrendered {{placeholder}} (skills are copied as they are)"
  if [[ $s != rhythms ]]; then
    id=${s#rhythm-}
    grep -q "alta-rhythm context $id" $m && grep -q "alta-rhythm record $id" $m \
      && say OK "$s: starts with context $id, ends with record $id" || say FAIL "$s: context/record $id missing"
  fi
done

# 2. the installer
out=$(envr zsh $ROOT/scripts/install.sh --skills-dir $S 2>&1); rc=$?
n=$(print -r -- $out | grep -c '^COPY skill')
(( rc == 0 && n == ${#SKILLS} )) && say OK "install: $n skills copied" || { say FAIL "install rc=$rc, $n copied"; print -r -- $out | tail -5; }
diff -rq $ROOT/skills $S >/dev/null && say OK "installed skills identical to the source" || say FAIL "installed skills differ"
[[ -f $H/.local/share/galaxy/site/rhythms.html && -f $H/.local/share/galaxy/site/universe.html ]] \
  && say OK "install: pages rendered next to the galaxy page" || say FAIL "install: pages missing ($(print -r -- $out | tail -2 | tr '\n' ' '))"
out=$(envr zsh $ROOT/scripts/install.sh --skills-dir $S --no-pages 2>&1)
n=$(print -r -- $out | grep -c '^KEEP skill')
(( n == ${#SKILLS} )) && say OK "install again: $n KEEP (idempotent)" || say FAIL "install again: $n KEEP"
print -r -- "owner edit" >> $S/rhythm-cleanup/SKILL.md
out=$(envr zsh $ROOT/scripts/install.sh --skills-dir $S --no-pages --dry-run 2>&1)
grep -q "owner edit" $S/rhythm-cleanup/SKILL.md && [[ ! -d $H/.local/share/archive ]] \
  && say OK "install --dry-run writes nothing" || say FAIL "install --dry-run changed something"
out=$(envr zsh $ROOT/scripts/install.sh --skills-dir $S --no-pages 2>&1)
arch=($H/.local/share/archive/*/rhythms/skills/rhythm-cleanup.*(N))
print -r -- $out | grep -q '^ARCHIVE skill rhythm-cleanup' && (( ${#arch} == 1 )) && grep -q "owner edit" $arch[1]/SKILL.md \
  && ! grep -q "owner edit" $S/rhythm-cleanup/SKILL.md && say OK "a changed live skill is archived, then copied" \
  || say FAIL "archive of a changed skill: $(print -r -- $out | grep rhythm-cleanup)"
out=$(envr ALTA_RHYTHM_BIN=$T/none zsh $ROOT/scripts/install.sh --skills-dir $S 2>&1); rc=$?
(( rc == 1 )) && print -r -- $out | grep -q '^FAIL .*alta-rhythm' && say OK "install without alta-rhythm: FAIL, exit 1" || say FAIL "install without alta-rhythm: rc=$rc"

# 3. the clock with the skills (new moon of 2026-12-09 00:51 UTC, an hour later)
AT=1796781106
js=$(envr $H/.local/bin/alta-rhythm due --json --tz UTC --at $AT --skills-dir $S)
v=$(print -r -- $js | python3 -I -c 'import json,sys; d=json.load(sys.stdin); e=[x for x in d["due"] if x["id"]=="moon-new-2026-12-09"][0]; print(",".join(e["pending"]), ",".join(e["missing"]))')
[[ $v == "rhythm-planning " ]] && say OK "due: Planning pending once its skill is installed" || say FAIL "due with skills: '$v'"
v=$(envr $H/.local/bin/alta-rhythm due --json --tz UTC --at $AT --skills-dir $T/empty | python3 -I -c 'import json,sys; d=json.load(sys.stdin); print(",".join(d["due"][0]["missing"]))')
[[ $v == rhythm-planning ]] && say OK "due: Planning missing without its skill (the automation stays quiet)" || say FAIL "due without skills: '$v'"
envr $H/.local/bin/alta-rhythm record planning moon-new-2026-12-09 --note $T/n.md --summary "selftest" >/dev/null
v=$(envr $H/.local/bin/alta-rhythm due --json --tz UTC --at $AT --skills-dir $S | python3 -I -c 'import json,sys; d=json.load(sys.stdin); r=d["due"][0]; print(len(r["pending"]), r["rituals"][0]["done"])')
[[ $v == "0 True" ]] && say OK "due: done after alta-rhythm record" || say FAIL "due after record: '$v'"
v=$(envr $H/.local/bin/alta-rhythm context planning --json --tz UTC --at $AT --event moon-new-2026-12-09 | python3 -I -c 'import json,sys; d=json.load(sys.stdin); print(d["wait_label"], d["event_id"], d["since"][:10], d["overlays"][1]["path"].endswith("overlays/rhythms/rhythm-planning.md"), d["last"]["planning"]["summary"])')
[[ $v == "wait:fakeowner moon-new-2026-12-09 2026-11-09 True selftest" ]] && say OK "context: card label, event, period, overlay, last run" || say FAIL "context: '$v'"

# 4. check and the Engine's own selftest
out=$(envr zsh $ROOT/scripts/check.sh --skills-dir $S --no-selftest 2>&1); rc=$?
(( rc == 0 )) && say OK "check.sh: $(print -r -- $out | tail -1)" || { say FAIL "check.sh rc=$rc"; print -r -- $out | grep FAIL | head -5; }
out=$(envr $H/.local/bin/alta-rhythm selftest 2>&1); rc=$?
(( rc == 0 )) && say OK "alta-rhythm selftest ($(print -r -- $out | tail -1))" || say FAIL "alta-rhythm selftest: $(print -r -- $out | grep -m3 FAIL | tr '\n' ' ')"
print "END selftest fail=$f"
(( f == 0 ))
