# Guardian (core) system agent template

Rendered into the owner's `<owner>-guardian` repo when the Guardian agent is created (MANIFEST module
`agent-guardian`; hands `agents/guardian/guardian-act`). Holder of RESERVE (Water, R-050): judgement over the guard scripts,
never a brake. Install order: these files, then the owner repo on top (`agent.toml [link] overrides` for deliberate
replacements).

| Placeholder | Meaning | Default |
|---|---|---|
| `{{owner_slug}}` | owner slug (`~/.config/alta/system.toml` `owner`) | none |
| `{{template_ref}}` | Alta Engine tag the agent was rendered from | the installed tag |
| `{{engine}}` | absolute path of the engine runtime checkout (`~/.config/alta/system.toml` `engine`); engine tools and this agent's own script resolve there | none |
| `{{model_primary}}` | model, an owner decision (decision-cache id `guardian-model`) | none |
| `{{os_repo}}` | absolute path of the owner OS repo's runtime checkout (also the exec allowlist entry: approvals match the resolved `{{engine}}/agents/guardian/guardian-act`, not the `~/.local/bin` link) | none |
| `{{home}}` | owner home directory (absolute; the exec allowlist and triggers do no `~` expansion) | none |
| `{{timezone}}` | owner time zone for the night-plan cron | none |
| `{{language}}` | language the agent uses with the owner | owner's language |
| `{{telegram_group}}`, `{{telegram_topic}}` | owner group chat id and the Guardian topic id (automation messages only; never committed) | none |

The display name is fixed, `Guardian (core)` (R-048: core agents are not renamed).

Requirements: `agents/guardian/guardian-act` linked in `~/.local/bin`; the lifecycle module (`pulse.py`, writes status.json and
the Operator activity budget); the task board (Workboard); the backup module (restore tests) for `restore-report`;
the Reviewer (core) reads the guardian ledger daily.

`automation/` holds the two job definitions (proposals: main creates them with `openclaw automations`, then exports
them into the OS repo's `automations/` with `scripts/sync/export-automations.sh`):
- `night-plan.json` + `night-plan.message.md`: cron 00:15 owner time, isolated, agent turn.
- `over-budget.json` + `over-budget.trigger.js` + `over-budget.message.md`: every 10 min, condition trigger on
  `guardian-act status --json --no-board` (`status_json.operator_budget.over`), 6 h dedupe, no model call otherwise.

Creation steps (main, after the owner's go): see the OS repo `architect/plans/2026-11-25-guardian-water-cutover.md`.

**Mandatory install step: the exec approvals floor** (`../EXEC-APPROVALS-FLOOR.md`). Security `allowlist`, ask
`off`, askFallback `deny` on both layers (agent entry and host approvals). The allowlist holds `guardian-act` only.
A miss is refused with no prompt, and more rights means one more allowlisted binary. Known limits: a session opened
in mode `full` bypasses the floor (no automation may start a Guardian session that way), and "Always allow" on an
automation approval mints a standing grant (never used for the Guardian; the check lists grants).
