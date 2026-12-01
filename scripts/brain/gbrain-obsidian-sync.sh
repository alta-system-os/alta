#!/bin/zsh
# Refresh a read-only Obsidian view of gbrain (pages + memory facts).
# gbrain stays the source of truth (Postgres). This vault is a snapshot.
# Usage: gbrain-obsidian-sync.sh [vault_dir]   (default ~/gbrain-vault)
set -euo pipefail
export PATH="/opt/homebrew/bin:$HOME/.local/bin:$HOME/.bun/bin:$PATH"
VAULT="${1:-$HOME/gbrain-vault}"

# G1 tool side (ruling 2026-11-26): export and recall open the brain; on PGLite (single process) they would fight
# the shared serve. `gbrain engine status --json` never opens the brain. Stop before touching the vault.
engine=$(gbrain engine status --json 2>/dev/null | python3 -I -c 'import json,sys
try: d=json.loads(sys.stdin.read())
except ValueError: d={}
print(d.get("effective_engine") or "" if isinstance(d,dict) else "")' 2>/dev/null || true)
if [[ "$engine" != postgres ]]; then
  echo "G1: gbrain engine ${engine:-unknown}, not postgres; vault not refreshed (PGLite is unsupported next to the shared serve)" >&2
  exit 1
fi
mkdir -p "$VAULT"
VAULT="$(cd "$VAULT" && pwd -P)"
# Staging must be a real path (no symlinks): macOS mktemp lives under /var -> /private/var.
TMP="$VAULT/.staging-$$"
rm -rf "$TMP"; mkdir -p "$TMP"

# gbrain export refuses to overwrite: export into a fresh dir, then swap.
gbrain export --dir "$TMP/pages" >/dev/null
{
  echo "# gbrain facts"
  echo
  echo "_Snapshot $(date '+%Y-%m-%d %H:%M %Z'). Read-only view; edit through gbrain (remember/forget)._"
  echo
  gbrain recall --since "100 years ago" --limit 5000 2>/dev/null | sed 's/^/- /'
} > "$TMP/facts.md"

rm -rf "$VAULT/pages.old"
[ -d "$VAULT/pages" ] && mv "$VAULT/pages" "$VAULT/pages.old"
mv "$TMP/pages" "$VAULT/pages"
mv "$TMP/facts.md" "$VAULT/facts.md"
rm -rf "$VAULT/pages.old" "$TMP"

PAGES=$(find "$VAULT/pages" -name '*.md' | wc -l | tr -d ' ')
FACTS=$(grep -c '^- .*id=' "$VAULT/facts.md" || true)
cat > "$VAULT/README.md" <<EOF
# gbrain vault (snapshot)

- Refreshed: $(date '+%Y-%m-%d %H:%M %Z')
- Pages: $PAGES (folder \`pages/\`)
- Facts: $FACTS ([[facts]])
- Source of truth: gbrain Postgres. Changes made here are NOT synced back.
- Refresh: \`~/.local/bin/gbrain-obsidian-sync.sh\`
EOF
echo "vault=$VAULT pages=$PAGES facts=$FACTS"
