# Operator (core) system agent template

Rendered into the owner's `<owner>-operator` repo when the Operator agent is created (MANIFEST module
`agent-operator`; hands `agents/operator/operator-act`). Holder of RUN (Fire, R-050): restores service through named runbook
steps, never improves. Install order: these files, then the owner repo on top (`agent.toml [link] overrides` for
deliberate replacements).

| Placeholder | Meaning | Default |
|---|---|---|
| `{{owner_slug}}` | owner slug (`~/.config/alta/system.toml` `owner`) | none |
| `{{template_ref}}` | Alta Engine tag the agent was rendered from | the installed tag |
| `{{engine}}` | absolute path of the engine runtime checkout (`~/.config/alta/system.toml` `engine`); engine tools and this agent's own script resolve there | none |
| `{{model_primary}}` | model, an owner decision (decision-cache id `operator-model`) | none |
| `{{os_repo}}` | absolute path of the owner OS repo's runtime checkout (also the exec allowlist entry: approvals match the resolved `{{engine}}/agents/operator/operator-act`, not the `~/.local/bin` link) | none |
| `{{home}}` | owner home directory (absolute; the trigger and the wake message do no `~` expansion) | none |
| `{{language}}` | language the agent uses with the owner | owner's language |
| `{{telegram_group}}`, `{{telegram_topic}}` | owner group chat id and the Operator topic id (automation message only; never committed) | none |

The display name is fixed, `Operator (core)` (R-048: core agents are not renamed).

Requirements: `agents/operator/operator-act` linked in `~/.local/bin`; the lifecycle module (`pulse.py` writes status.json, the
anomaly list and the Operator activity budget, and wakes main when the Operator's run fails); `tools/alta-protocol/alta-protocol`
(idle verdict, heavy jobs); the task board (Workboard); the Reviewer (core) writes the daily report that runbook
`audit-run-missed` looks for.

`runbooks/` holds the seven runbooks (installed as a copied folder, `[link] files`). `automation/` holds the job
definition (a proposal: `alta-bootstrap` step 6 creates it disabled; main exports it into the OS repo's
`automations/` with `scripts/sync/export-automations.sh`):
- `pulse-anomaly.json` + `pulse-anomaly.trigger.js` + `pulse-anomaly.message.md`: every 5 min, condition trigger on
  `operator-act anomalies --json`, fires only on a new anomaly (6 h dedupe), no model call otherwise; anomalies about
  the Operator itself go to main (pulse.py), never to the Operator.
- `disk-cleanup.json` + `disk-cleanup.trigger.js` + `disk-cleanup.message.md`: hourly condition trigger on
  `operator-act disk-clean --nightly --json`, which acts once a night inside `disk.window` (default 03:00-05:00, after
  the backup window). It deletes the safe class (temp files, package download caches, Xcode build products,
  git-ignored `.preview` test output, logs older than 30 days) and writes the uncertain rest (stale clean and pushed
  worktrees, node_modules, app caches over 1 GB, old user temp, unused `~/.cache` stores, temp folders holding
  unpushed git work) as one proposal A1..An. The agent wakes only when that proposal has items not asked in 7 days: it
  asks the owner in its topic and runs `operator-act disk-approve` on the owner's yes. Every path, both classes, passes
  the Guardian veto (`guardian-act veto-delete`): user data, Tailscale, secrets, backups, Alta state and Ollama models
  are refused; work that exists only on this Mac (uncommitted, unpushed, no remote) needs the owner's yes. Config:
  `disk` key of the lifecycle config (`window`, `ask_min_mb`, `max_ask_items`, `extra_caches`, `repo_roots`).

Creation steps (main, after the owner's go; `alta-bootstrap` runs the same eight steps):
1. `agent-sync.sh --init <owner>-operator --id operator --display "Operator (core)"`, copy these files over the
   scaffold, fill the placeholders, commit in that local repo (no remote without the owner's go).
2. Create `~/.openclaw/workspace-operator`, then `agent-sync.sh operator`.
3. Add the OpenClaw agent entry from `agent.toml` (name, identity, model, tools) and the two exec allowlist entries.
4. Bind a Telegram topic to `agent:operator:main`; create the automation for agent `operator`, disabled.
5. `agent-check.sh operator`, `operator-act selftest`, `alta-os-check --live`; then enable the automation.

**Mandatory install step: the exec approvals floor** (`../EXEC-APPROVALS-FLOOR.md`). Security `allowlist`, ask
`off`, askFallback `deny` on both layers (agent entry and host approvals). The allowlist holds `operator-act` only.
A miss is refused with no prompt, and more rights means one more allowlisted binary. Known limits: a session opened
in mode `full` bypasses the floor (no automation may start an Operator session that way), and "Always allow" on an
automation approval mints a standing grant (never used for the Operator; the check lists grants).
