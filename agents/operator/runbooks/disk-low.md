# Runbook: disk low
Anomaly: `disk_low <free pct>` (pulse: free disk below `disk_min_free_pct`, default 10%).
1. `operator-act status` → confirm the disk is still low.
2. `operator-act disk-clean --dry-run` → what the safe class would free, and the uncertain items.
3. `operator-act disk-clean` → deletes the safe class (temp files, package caches, Xcode build products, git-ignored
   test output, logs older than 30 days); every path is checked by the Guardian veto first. Card comment: freed, free now.
4. Still low and `operator-act disk-proposal` lists items: ask the owner in my topic (AGENTS.md "Disk cleanup"), with
   the free space now. Delete them only with `operator-act disk-approve` after the owner's own yes.
5. Still below 5% after that: incident card P1, tell the owner which big folders remain (the proposal), never more.
Never: delete anything by another way, re-ask the same items within the hour, touch user data, Tailscale, secrets,
backups, Alta state or Ollama models (the Guardian refuses them anyway).
