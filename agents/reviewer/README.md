# Reviewer (core) system agent template

Rendered into the owner's `<owner>-reviewer` repo when the Reviewer agent is created (MANIFEST module
`agent-reviewer`; charter `agents/reviewer/REVIEWER.md`, an Engine file; review input `agents/reviewer/reviewer-daily.sh`). Holder of AUDIT (Metal, R-050).
Install order: these files, then the owner repo on top (`agent.toml [link] overrides` for deliberate replacements).

| Placeholder | Meaning | Default |
|---|---|---|
| `{{owner_slug}}` | owner slug (`~/.config/alta/system.toml` `owner`) | none |
| `{{template_ref}}` | Alta Engine tag the agent was rendered from | the installed tag |
| `{{model_primary}}` | model for merge reviews and the daily review, an owner decision (decision-cache id `reviewer-model`) | none |
| `{{model_long_review}}` | payload model of the weekly and monthly review automations | none |
| `{{os_repo}}` | absolute path of the owner OS repo's runtime checkout | none |
| `{{engine}}` | absolute path of the engine runtime checkout (`~/alta_system/alta-system/os` on {{OWNER_NAME}}'s Mac); the second merge-gate entry fixes `-C` to it | the engine the bootstrap runs from |
| `{{workflows}}` | absolute path of the shared `alta-system/workflows` checkout; the third merge-gate entry fixes `-C` to it, and its `tests/run.sh` and `agent-precommit.sh --scan-tree` entries are bound to it | `~/alta_system/alta-system/workflows` (`~/.config/alta/system.toml` `workflows` overrides) |
| `{{language}}` | language the agent uses with the owner | owner's language |
| `{{timezone}}` | time zone of the review schedules (`automation/*.json`) | owner's time zone |
| `{{owner_name}}` | the owner's display name (`~/.config/alta/system.toml` `display_name`), in the weekly and monthly messages | none |

The display name is fixed, `Reviewer (core)` (R-048: core agents are not renamed).

Requirements: the Engine charters `agents/architect/ARCHITECT.md` and `agents/reviewer/REVIEWER.md`; the owner OS repo with
`architect/rules-registry.md`, `architect/owner.md` (flip commit record) and `scripts/checks/alta-os-check`; `agents/reviewer/reviewer-daily.sh` and `agents/reviewer/reviewer-act` linked in `~/.local/bin`; the task board (Workboard) for cards; the
lifecycle module (`scripts/run/pulse.py check`) for the Reserve read; the RUN agent (Operator (core)) re-queues a missed review.

Creation steps (main, after the owner's go):
1. `agent-sync.sh --init <owner>-reviewer --id reviewer --display "Reviewer (core)"`, copy these files over the
   scaffold, fill the placeholders, commit in that local repo (no remote without the owner's go).
2. Create `~/.openclaw/workspace-reviewer`, then `agent-sync.sh reviewer`.
3. Add the OpenClaw agent entry from `agent.toml` (name, identity, model, tools) and the exec allowlist entries from
   `[[tools.exec.allow]]` to the exec approvals store.
4. Bind a Telegram topic to `agent:reviewer:main`; the three review automations come from `automation/{daily,weekly,monthly}.*` (alta-bootstrap step 6, created disabled; weekly and monthly deliver their summary to the owner).
5. `agent-check.sh reviewer`, `alta-os-check --live`.

Hand-off: main runs `reviewer-fresh.sh` (linked from `agents/reviewer/`) right before every review hand-off. It archives the
Reviewer's idle sessions so each review starts fresh, never touches a session still working, and never blocks the
hand-off (`OK fresh` | `OK reset <n>` | `SKIP busy ...` | `FAIL ...`).

**Mandatory install step: the exec approvals floor** (`../EXEC-APPROVALS-FLOOR.md`). Security `allowlist`, ask `off`,
askFallback `deny` on both layers; the allowlist is exactly the 30 `[[tools.exec.allow]]` entries of `agent.toml`
(each `~/.local/bin` link also by its resolved OS-repo path, `argPattern`s kept), nothing more. Known limits there: a `full` session
bypasses the floor, and "Always allow" mints a standing grant.
