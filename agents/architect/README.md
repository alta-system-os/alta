# Architect (core) system agent template

Rendered into the owner's `<owner>-architect` repo when the Architect agent is created (MANIFEST module
`agent-architect`; charter `agents/architect/ARCHITECT.md`, an Engine file of the same module; owner approvals and sources in the
owner addendum `architect/owner.md` of the owner OS repo, module `architect-os`). Design side of BUILD
(Wood, R-050): conventions, consults, proposals. Install order: these files, then the owner repo on top
(`agent.toml [link] overrides` for deliberate replacements).

| Placeholder | Meaning | Default |
|---|---|---|
| `{{owner_slug}}` | owner slug (`~/.config/alta/system.toml` `owner`) | none |
| `{{template_ref}}` | Alta Engine tag the agent was rendered from | the installed tag |
| `{{model_primary}}` | model, an owner decision (decision-cache id `architect-model`) | none |
| `{{os_repo}}` | absolute path of the owner OS repo's runtime checkout | none |
| `{{language}}` | language the agent uses with the owner | owner's language |

The display name is fixed, `Architect (core)` (R-048: core agents are not renamed).

Requirements: the Engine charter `agents/architect/ARCHITECT.md`; the owner OS repo with `architect/rules-registry.md`,
`architect/owner.md`, `architect/inbox/` and
the pre-commit hook installed; `scripts/checks/alta-os-check` and `scripts/run/decision-cache.py` linked in `~/.local/bin`; the task
board (Workboard); the Reviewer (core) merges its `arch/` branches. It has no script of its own and no automation: it
is woken by consults (`sessions_send`) and its Telegram topic.

Creation steps (main, after the owner's go; `alta-bootstrap` runs the same eight steps):
1. `agent-sync.sh --init <owner>-architect --id architect --display "Architect (core)"`, copy these files over the
   scaffold, fill the placeholders, commit in that local repo (no remote without the owner's go).
2. Create `~/.openclaw/workspace-architect`, then `agent-sync.sh architect`.
3. Add the OpenClaw agent entry from `agent.toml` (name, identity, model, tools) and the exec allowlist entries from
   `[[tools.exec.allow]]` to the exec approvals store.
4. Bind a Telegram topic to `agent:architect:main`.
5. `agent-check.sh architect`, `alta-os-check --live`.

**Mandatory install step: the exec approvals floor** (`../EXEC-APPROVALS-FLOOR.md`). Security `allowlist`, ask `off`,
askFallback `deny` on both layers; the allowlist is exactly the 13 `[[tools.exec.allow]]` entries of `agent.toml`
(each `~/.local/bin` link also by its resolved path, `argPattern`s kept), nothing more. Git is allowed only for
read-only subcommands, a worktree on a new `arch/` branch, `add` without `--force` and `commit` with the trailer
`Agent: architect` and without `--no-verify`, `-n` or `--amend`; no merge, push, rebase, reset or checkout of `main`.
Known limits there: a `full` session bypasses the floor, and "Always allow" mints a standing grant. The tool policy
keeps write/edit/apply_patch (its output is files) and cannot scope their paths: the commit path above, the
pre-commit privacy guard and the Reviewer's merge gate are the scope.
