# Exec approvals floor for core system agents (mandatory install step)

Applies to every core system agent rendered from `agents/` (one directory per agent) and to the Operator
(agent repo `<owner>-operator`). Owner decision (client #1, 2026-11-25): **strict mode**. An exec that is not on the
agent's allowlist is refused, with no prompt to anyone. To give the agent more rights, add one more binary to its
allowlist. Never loosen the mode.

## The floor
| Layer | Value | Where |
|---|---|---|
| Agent tool policy | `tools.exec.mode: "allowlist"` (= security `allowlist`, ask `off`) | `agents.entries.<id>.tools.exec` in `openclaw.json` |
| Host approvals, per agent | `security: "allowlist"`, `ask: "off"`, `askFallback: "deny"` | exec approvals file, `agents.<id>` |
| Allowlist | exactly the entries of the agent's `agent.toml` `[tools.exec]`, nothing more: each `~/.local/bin` link also by its **resolved** OS-repo path, `argPattern`s kept. Most agents have one script (`<id>-act`, `state-act`, ...); the Reviewer has 30 entries, 21 with `argPattern`s | `openclaw approvals allowlist add --agent <id> <path>` |

Effective policy is the stricter of the two layers (OpenClaw 2026.11.6, `docs/tools/exec-approvals.md`), so both are
set. That way a later config edit on one layer cannot open the agent up.

## Install steps
1. Back up `~/.openclaw/openclaw.json` and the approvals snapshot (`openclaw approvals get --json > <backup>`).
2. Agent entry: `tools.exec.mode: "allowlist"` in the same `openclaw config patch` that sets the tool policy.
3. Host approvals for the agent: merge `{"security": "allowlist", "ask": "off", "askFallback": "deny"}` into the
   `agents.<id>` entry of the approvals file. Keep every other agent and the defaults as they are. `openclaw approvals
   set` replaces the whole file, so start from the current snapshot and change only this one entry.
4. Allowlist: add exactly the entries of the agent's `agent.toml` `[tools.exec]` (`allow` list or
   `[[tools.exec.allow]]` tables), nothing more. Each `~/.local/bin` link goes in by its resolved OS-repo path
   (`openclaw approvals allowlist add --agent <id> <os_repo>/bin/<script>`) as well as the link path. Keep every
   `argPattern` as written, with no path-only entry for the same binary. Most agents have one script, which
   validates its own arguments; the Reviewer has 30 entries, 21 with `argPattern`s (`git`, `python3`, its scripts).
5. Verify (all of these are required before the agent's first wake):
   - `openclaw approvals get --json`: under `agents.<id>`, `security allowlist`, `ask off`, `askFallback deny`;
   - `openclaw exec-policy show --agent <id>`: allowlist and ask off;
   - from the agent's own session (send it the test from main with `sessions_send`): its script runs, `ls ~` and
     `cat` are refused;
   - `openclaw approvals grants list`: no standing grant for the agent's automations.

## Known limits (pitfalls)
- **A `full` session bypasses the floor.** On the Gateway, a session with full permission (effective security
  `full`, ask `off`) skips host approval evaluation entirely, allowlist included (`docs/tools/exec-approvals.md`,
  "full-permission Gateway session exception"; `docs/gateway/permission-modes`). The floor only holds for sessions
  that run with the agent's own policy. No automation, script or agent may start a core agent's session in mode
  `full`. An operator who opens one by hand, for debugging, owns what it runs. Close it afterwards, and never leave a
  core agent's topic bound to a `full` session.
- **"Always allow" mints a standing grant.** Under the strict floor no prompt is shown, so this does not arise. If
  an owner ever switches an agent to ask-on-miss (`ask: "on-miss"`), an approval raised by one of its automation runs
  and answered with **Always allow** gives that exact operation a standing grant for every later run, until it is
  revoked (`docs/tools/exec-approvals.md` "Standing grants for automations"). Never click Always allow for a core
  agent. Answer Allow once, or add the binary to the allowlist on purpose. The check lists grants
  (`openclaw approvals grants list`) and revokes any grant held by a core agent
  (`openclaw approvals grants revoke <id>`).
- **Approvals match the resolved path.** A `~/.local/bin` link entry alone denies the script (seen live on the
  Reviewer, 2026-11-25).
