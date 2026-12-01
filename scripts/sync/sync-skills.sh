#!/bin/zsh
# sync-skills.sh : refresh skills/ (read-only mirror) from the live OpenClaw workshop skills.
# The live copies are owned by the skill_workshop tool: never edit skills/ in this repo and never symlink them.
# Usage: scripts/sync/sync-skills.sh [--check]   (--check: print drift, change nothing, exit 1 on drift)
# Skills shipped by an Engine workflow or a package are not mirrored: --check compares their live copy with the source.
set -euo pipefail
# Owner OS repo: ALTA_OS_REPO, then ~/.config/alta/system.toml os_repo, then this checkout (lib/alta_owner.py).
_res=$(/usr/bin/python3 -I "${0:A:h:h:h}/lib/alta_owner.py" "${0:A:h:h:h}") || exit 2
OS_REPO=${${(f)_res}[1]#os_repo$'\t'}
SRC="${ALTA_WORKSHOP_SKILLS:-$HOME/.openclaw/agents/main/agent/workshop-skills}"
DST="$OS_REPO/skills"
[ -d "$SRC" ] || { echo "FAIL source missing: $SRC"; exit 2; }
# Skills shipped by a workflow of alta-system/workflows (<checkout>/<id>/skills/<name>/, checkout
# ~/alta_system/alta-system/workflows or ALTA_WORKFLOWS_DIR) or a package clone (~/alta_system/alta-system/packages/<id>/
# skills/<name>/) are not the owner's: they are left out of the core mirror (removed from it on sync) and the live copy
# is compared with its source instead. Neither the Engine nor the owner core ships a workflow (R-058 amendment
# 2026-11-29), so neither is scanned.
typeset -A SHIPPED
for d in "${ALTA_WORKFLOWS_DIR:-$HOME/alta_system/alta-system/workflows}"/*/skills/*(N/) \
         "${ALTA_PACKAGES_DIR:-$HOME/alta_system/alta-system/packages}"/*/skills/*(N/); do
  SHIPPED[${d:t}]=$d
done
EXCL=(--exclude='.archive/' --exclude='.DS_Store')
for n in ${(k)SHIPPED}; do EXCL+=(--exclude="/$n/"); done
if [ "${1:-}" = "--check" ]; then
  out=$(rsync -rcn --delete --delete-excluded $EXCL --out-format='%n' "$SRC/" "$DST/" | grep -v '/$' || true)
  for n in ${(ko)SHIPPED}; do
    [ -d "$SRC/$n" ] || continue
    diff -rq -x .archive -x .DS_Store "${SHIPPED[$n]}" "$SRC/$n" >/dev/null 2>&1 || out+=$'\n'"$n/ (live copy differs from its source ${SHIPPED[$n]})"
  done
  out=${out#$'\n'}
  [ -z "$out" ] && { echo "OK skills mirror up to date (${#SHIPPED} shipped skills checked against their source)"; exit 0; }
  echo "DRIFT skills mirror differs from live workshop skills:"; echo "$out" | sed 's/^/  /'; exit 1
fi
mkdir -p "$DST"
# Mirror every live skill directory the owner owns; the workshop's .archive/ version history is not mirrored.
rsync -rc --delete --delete-excluded $EXCL "$SRC/" "$DST/"
echo "SYNCED $(find "$DST" -name SKILL.md | wc -l | tr -d ' ') skills into $DST (${#SHIPPED} shipped by a workflow or package left out)"
