#!/bin/zsh
# inventory.sh            : print components installed/configured on this machine that the playbook has not documented yet ("NEW <kind>:<name>")
# inventory.sh --mark     : accept the current inventory as documented (run after updating the playbook)
# Baseline: ~/.local/share/alta-inventory/documented.txt
export PATH="/opt/homebrew/bin:$HOME/.bun/bin:$PATH"
S="$HOME/.local/share/alta-inventory"; mkdir -p "$S"
cur() {
  brew leaves 2>/dev/null | sed 's/^/brew:/'
  brew list --cask 2>/dev/null | sed 's/^/cask:/'
  ls /Applications 2>/dev/null | sed -n 's/\.app$//p' | sed 's/^/app:/'
  ls "$HOME/.local/bin" 2>/dev/null | sed 's/^/bin:/'
  ls "$HOME/Library/LaunchAgents" 2>/dev/null | grep -v -E '^com\.(google|apple)\.' | sed 's/^/launchagent:/'
  npm ls -g --depth=0 --parseable 2>/dev/null | tail -n +2 | sed 's|.*/node_modules/||;s/^/npm:/'
  ls "$HOME/.openclaw/skills" "$HOME/.openclaw/agents/main/agent/workshop-skills" 2>/dev/null | grep -v -E ':$|^$|^gstack-' | sed 's/^/skill:/'
  ls "$HOME/.openclaw/extensions" 2>/dev/null | sed 's/^/openclaw-plugin:/'
  python3 -I -c 'import json,os
for f,k in (("~/.openclaw/openclaw.json","mcp"),("~/.claude.json",None)):
  try: d=json.load(open(os.path.expanduser(f)))
  except Exception: continue
  s=(d.get("mcp",{}).get("servers",{}) if k else d.get("mcpServers",{}))
  [print(("openclaw-mcp:" if k else "claude-mcp:")+n) for n in s]' 2>/dev/null
} 
cur | sort -u > "$S/current.txt"
if [ "$1" = "--mark" ]; then cp "$S/current.txt" "$S/documented.txt"; echo "MARKED $(wc -l < "$S/documented.txt" | tr -d ' ') components"; exit 0; fi
[ -f "$S/documented.txt" ] || touch "$S/documented.txt"
comm -23 "$S/current.txt" "$S/documented.txt" | sed 's/^/NEW /'
comm -13 "$S/current.txt" "$S/documented.txt" | sed 's/^/GONE /'
true
