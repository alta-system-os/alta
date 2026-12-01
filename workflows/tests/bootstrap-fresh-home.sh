#!/bin/zsh
# tests/bootstrap-fresh-home.sh ENGINE COMMIT [ID]: end-to-end proof in a fresh temporary HOME (INTERFACE.md section 3).
# A minimal owner core pins alta-system/workflows at COMMIT in its alta.lock; then, with the Engine checkout ENGINE:
#   plan writes nothing; apply clones this repo from GitLab at the pin and installs ID (default sunrise); a second apply
#   keeps the links (same inode); check passes; an unknown id exits 64; a draft workflow exits 69.
# Network: clones https://gitlab.com/alta-system/workflows.git. A fresh HOME has no glab login: set
# ALTA_BOOTSTRAP_GLAB to a glab wrapper that runs with your own HOME, or ALTA_BOOTSTRAP_GIT_BASE=file://<mirror base>.
# Exit 0 = every expectation held. The temporary HOME is left for inspection (path printed).
set -u
E=${1:?usage: bootstrap-fresh-home.sh ENGINE COMMIT [ID]} PIN=${2:?commit} ID=${3:-sunrise}
PY=${ALTA_PYTHON:-$(command -v python3.13 || command -v python3.12 || command -v python3.11 || command -v python3)}
H=$(mktemp -d /private/tmp/althome.XXXX)
print "HOME=$H engine=$E pin=$PIN id=$ID"
mkdir -p $H/.config/alta $H/core
print -r -- "schema = 1
owner = \"testowner\"
os_repo = \"~/core\"
engine = \"$E\"" > $H/.config/alta/system.toml
print -r -- "schema = 1

[[repo]]
name = \"alta-system/workflows\"
path = \"~/alta_system/alta-system/workflows\"
mode = \"pinned\"
commit = \"$PIN\"
used_by = [\"workflows\"]" > $H/core/alta.lock
BS=(env HOME=$H PATH=${PY:h}:/usr/bin:/bin $PY $E/scripts/install/alta-bootstrap)
fails=0
expect() {  # label, wanted exit, command args...
  local label=$1 want=$2; shift 2
  local out rc; out=$("${BS[@]}" "$@" 2>&1); rc=$?
  print -r -- "$out" | sed 's/^/    /'
  if [[ $rc == $want ]]; then print "OK   $label (exit $rc)"; else print "FAIL $label (exit $rc, wanted $want)"; fails=$((fails+1)); fi
}
expect "plan" 0 plan --with $ID --workflows-only
n=$(find $H -mindepth 1 -not -path "$H/core*" -not -path "$H/.config*" | wc -l | tr -d ' ')
[[ $n == 0 ]] && print "OK   plan wrote nothing" || { print "FAIL plan wrote $n entries"; fails=$((fails+1)); }
expect "apply (clone at the pin, install, check)" 0 apply --with $ID --workflows-only --yes --non-interactive
head=$(git -C $H/alta_system/alta-system/workflows rev-parse HEAD 2>/dev/null)
[[ $head == $PIN ]] && print "OK   checkout detached at the pin" || { print "FAIL checkout HEAD $head"; fails=$((fails+1)); }
links=($H/.local/bin/*(N@)); ino1=$(stat -f %i $links 2>/dev/null)
expect "second apply (idempotent)" 0 apply --with $ID --workflows-only --yes --non-interactive
[[ -n $ino1 && $ino1 == $(stat -f %i $links 2>/dev/null) ]] && print "OK   links kept (${#links} links)" || { print "FAIL links changed"; fails=$((fails+1)); }
expect "check" 0 check --with $ID --workflows-only
expect "unknown id" 64 plan --with no-such-workflow --workflows-only
draft=$(sed -nE '/^\[workflows\.([a-z0-9-]+)\]/{s//\1/;h;};/^status *= *"draft"/{x;p;}' $H/alta_system/alta-system/workflows/workflows.toml | head -1)
[[ -n $draft ]] && expect "draft workflow $draft" 69 plan --with $draft --workflows-only
print "END fail=$fails home=$H"
(( fails == 0 ))
