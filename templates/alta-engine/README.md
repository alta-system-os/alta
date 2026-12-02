# Alta Engine

The shared tools that run an Alta system on a Mac: health checks, lockfile, backup, personal agent repos, local gbrain
helpers, the lifecycle pulse, the task board and the deterministic hands of the five core agents. The engine holds
**code and templates only**. Everything that belongs to one person or company (MANIFEST.yaml, alta.lock, skills and
automations mirrors, decisions, rules registry, rendered agent definitions) lives in that owner's **OS repo** (core agents' owner
overlays under `agents/<id>/`; a core agent has no repo of its own) and the owner's personal agent repos. Every tool finds them through one machine config file, `~/.config/alta/system.toml`, read by
`lib/alta_owner.py`.

Status: v0.1.1 candidate. Private repo of altasystem-ai. This file is generated from `templates/alta-engine/README.md`.

## The five core agents

One core agent per lifecycle function (R-050). Each displays as `<technical name> (core)` (R-048). Agents decide;
every control (limits, caps, allowlists, brakes) stays in deterministic scripts with no model. Most agents' exec
allowlist holds only their own `*-act` binary, which validates its own arguments and keeps an action ledger; the
Reviewer and the Architect also run git and shared read-only tools, each under an `argPattern`.

Each core agent has one self-contained folder, `agents/<id>/`: its definition (`agent.toml`, `AGENTS.md`, `SOUL.md`,
`IDENTITY.md`, `README.md`), `automation/` and `runbooks/` when it has them, and its own script. A folder never
reads from a sibling agent folder, so it can later move with its history to a repo of its own. Shared Engine
commands sit by purpose in `scripts/{install,run,checks,sync,backup,collect}/`, the brain's scripts in `scripts/brain/`,
views in `views/`, libraries in `lib/` (no `bin/`, R-038 point 13); every command is linked as `~/.local/bin/<name>`. In agent files, `{{engine}}` is the engine runtime checkout and `{{os_repo}}` the owner OS repo.

| Agent | Function (element) | Engine part | Its hands |
|---|---|---|---|
| Architect (core) | DESIGN (Wood) | `agents/architect/` (definition only, no script; charter in `agents/architect/ARCHITECT.md`; rules registry, inbox and owner addendum stay in the owner OS repo) | answers consults: reuse / extend / create, location, checks; commits only on its own `arch/` branches |
| Operator (core) | RUN (Fire) | `agents/operator/` (`operator-act`, seven runbooks, pulse-anomaly and disk-cleanup automations) | runbook actions with `--dry-run`, 3-attempts-in-24h cap, woken on a new pulse anomaly; nightly disk cleanup (safe class deleted, the rest asked, Guardian veto on every path) |
| Reviewer (core) | AUDIT (Metal) | `agents/reviewer/` (`reviewer-daily.sh`, `reviewer-act`, `tests/`; charter in `agents/reviewer/REVIEWER.md`) | merge gate for build branches and the daily / weekly / monthly reviews |
| Memory (core) | STATE (Earth) | `agents/memory/` (`state-act`) | map and verify of every data collection (tier, path, owner module, backup coverage) |
| Guardian (core) | RESERVE (Water) | `agents/guardian/` (`guardian-act`) | night plan and budget tuning only inside bounds written in code; never a brake |

Templates carry owner values as placeholders and declare hook points (`[hooks.*]`, `when = "render"` or `"run"`);
`scripts/install/alta-bootstrap` renders them, plus the owner's fillers in `<core>/agents/<id>/` (hooks.toml, addenda/,
automations/), straight into the agent's workspace (no repo per agent) and installs the agent (Gateway entry, exec
approvals, topic, automations).

## What is inside

Modules with `layer: alta-engine` in the owner MANIFEST (split modules: only the listed files are in the engine).

| Module | Files | What it does |
|---|---|---|
| os-core | `scripts/checks/alta-os-check`, `scripts/sync/sync-skills.sh`, `scripts/sync/export-automations.sh`, `scripts/checks/depmap.py`, `hooks/`, `scripts/checks/guard-selftest.sh`, `lib/alta_owner.py`, `scripts/install/alta-git-host`, `scripts/install/alta-engine-link`, `scripts/install/alta-relink`, `templates/` | read-only health check of the owner OS repo; skills/automations mirrors; dependency map; owner resolver; fresh-install tools |
| alta-lock | `scripts/checks/alta-lock` | `status` / `check` of the shared repos pinned in the owner's `alta.lock` |
| backup | `scripts/backup/alta-backup`, `backup/` | restic backups through connectors (local disk, R2, custom), offline `check` |
| agent-repos | `scripts/install/agent-sync.sh`, `scripts/checks/agent-check.sh`, `scripts/checks/agent-precommit.sh`, `scripts/checks/agent-prepush-test.sh` | personal agent repos: sync, privacy guard, push guard |
| agent-viewer | `views/agent-viewer.py` | HTML view of the agents and modules on this machine |
| inventory | `scripts/checks/alta-inventory.sh` | lists components installed on the machine |
| bootstrap | `scripts/install/alta-bootstrap` | owner phase (group, `core` repo with agent fillers skeletons, machine config) and the core agents' install: `plan` / `apply` / `check` / `selftest` |
| gbrain-local, gbrain-sync | `scripts/brain/gbrain-*`, `launchagents/` | local inference and sync helpers for gbrain (optional) |
| data-collection-sort | `scripts/collect/sort-data-collection.sh` | sorts imported recordings (optional) |
| task-board | `scripts/run/task-dispatch.py` | hands the next ready Workboard card to a free agent slot (skips cards whose parents are not done); peer names from `~/.config/alta/lifecycle.json` `task_board.handoff_names` |
| decision-cache (split) | `scripts/run/decision-cache.py` | `lookup` / `due` / `check` of the owner's decision registry (`decisions/registry.toml` stays with the owner); bootstrap step 8 reads it |
| lifecycle | `scripts/run/pulse.py`, `launchagents/ai.altasystem.pulse.plist`, `launchagents/ai.altasystem.gateway-watch.plist` | hourly pulse of the machine: writes `~/.local/share/lifecycle/status.json` (vital signs, gateway, idle state, jobs, agent activity budgets, escalation target) |
| agent-architect | `agents/architect/` (definition) | the Architect agent template (agent.toml with its git allowlist, persona) |
| agent-operator | `agents/operator/` | the Operator's hands, template, runbooks, pulse-anomaly and disk-cleanup automations |
| agent-reviewer (split) | `agents/reviewer/` | the Reviewer's charter, template, daily input collector and merge hands |
| agent-memory | `agents/memory/` (definition) | the Memory agent template (agent.toml, persona, state-verify trigger) |
| state (split) | `agents/memory/state-act` | STATE map and verify; the collections list `state/collections.toml` stays with the owner |
| agent-guardian | `agents/guardian/` | the Guardian's hands and template (agent.toml, persona, night-plan and over-budget automations) |

Not in the engine (owner layer): the architect-os charter, rules registry and inbox; `alta.lock`; `state/collections.toml`;
the decision registry `decisions/registry.toml` (the `decision-cache` script `scripts/run/decision-cache.py` is in the engine).

Files in `launchagents/` are templates: replace `{{OWNER_HOME}}` with your home directory before loading them.

## Install (fresh Mac)

The public `alta-system/install` script prepares the machine, signs you in to GitLab with your own account, clones
this engine to `~/alta_system/alta-system/engine` and runs `scripts/install/alta-bootstrap plan`, then asks before `apply`.
`alta-bootstrap` asks your owner slug and group (default `<slug>-os`), checks or creates your group and the `core`
repo, writes `~/.config/alta/system.toml`, then installs the core agents. `alta-bootstrap check` reports any drift.
The manual steps below are the same install done by hand.

Requirements: macOS with the Xcode command line tools (`git`, `/usr/bin/python3`, `/usr/bin/ruby`), Homebrew
`python3` 3.11 or newer (`brew install python`), and the GitHub CLI logged in to an account with access to
altasystem-ai (`gh auth status`). Optional: `restic` for backups, `gitleaks` for scans.

task-board, lifecycle, agent-operator and agent-guardian also need the catalogue module **alta-protocol** (the `alta-protocol` CLI on
`PATH`; they call `alta-protocol idle --json`). Without it `task-dispatch.py` answers
`FAIL alta-protocol: FileNotFoundError` and dispatches nothing. Install alta-protocol before enabling these modules.

1. **Clone the engine** to its fixed place:

   ```sh
   mkdir -p ~/alta_system/altasystem-ai
   gh repo clone alta-system/engine ~/alta_system/alta-system/engine
   cd ~/alta_system/alta-system/engine
   ```

2. **Create your owner side.** Pick your owner slug: lowercase letters and digits, usually your first name.
   `alta-bootstrap` does this (owner phase O1-O4: group, `core` repo from `templates/owner-os-repo`, machine config).
   By hand, the local part only (no network):

   ```sh
   python3 scripts/install/alta-bootstrap seed-core --slug <slug> --os-repo ~/alta_system/<slug>-os/core
   ```

   then write `~/.config/alta/system.toml` with your `owner` slug and `os_repo` path (see
   `templates/system.toml.example`). `seed-core` creates MANIFEST.yaml, alta.lock, AGENTS.md, ARCHITECTURE.md and
   .gitignore, never overwrites a file, and commits once when git has an identity.

   To change your values later, edit `~/.config/alta/system.toml` (keys `owner`, `os_repo`; see
   `templates/system.toml.example`). For one command you can override them with `ALTA_OS_REPO=<path>` and
   `ALTA_OWNER=<slug>`.

3. **Link the commands** (every executable in `agents/<id>/`, `scripts/<purpose>/`, `tools/<module>/` and `views/`) into `~/.local/bin` (dry run first; existing entries are never replaced). `alta-bootstrap apply` does this itself (system step S4); run it by hand only when you set the engine up without alta-bootstrap:

   ```sh
   zsh scripts/install/alta-engine-link
   zsh scripts/install/alta-engine-link --apply
   ```

   Make sure `~/.local/bin` is on your `PATH`.

4. **Verify:**

   ```sh
   alta-os-check          # expect "0 FAIL" (a WARN about the skills mirror is normal on a new machine)
   alta-lock check        # expect "END ok=0 warn=1" until you pin a shared repo in alta.lock
   alta-backup check      # offline; WARNs until a backup target is set up
   zsh tests/engine-selftest.sh   # full fresh-install test in a temporary HOME, expect "0 failed"
   ```

## How the owner is found

`lib/alta_owner.py`, first hit wins:

1. environment: `ALTA_OS_REPO`, `ALTA_OWNER`;
2. `~/.config/alta/system.toml`: top-level `os_repo`, `owner` (`ALTA_SYSTEM_TOML` overrides the path);
3. nothing else: an engine checkout (marker file `.alta-engine`) refuses to guess and exits 2 with a clear message,
   so a tool can never read the engine's own files as if they were yours.

## Update

```sh
cd ~/alta_system/alta-system/engine && git pull --ff-only && alta-os-check
```

## Rules

- No owner data in this repo: no names, home paths, message ids or personal content. Owner values are placeholders
  (`{{OWNER_...}}`) in comments and templates only.
- Every change runs `gitleaks` and the privacy scan before it is pushed.
