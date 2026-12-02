# Alta System lifecycle model

Status: proposal v0.1 (2026-11-24), not yet a charter rule. Source: the owner's lifecycle model (validated by the owner
2026-11-24; source record and execution plan in the owner addendum `architect/owner.md`, owner OS repo),
translated into the conventions of `ARCHITECT.md`. The charter wins on any conflict.
Amended 2026-11-24 (foundation adoption): BUILD, RUN, STATE, AUDIT and RESERVE are the five **functions**, not phases. A module's or an agent's **phase** is one of `idea`, `design`, `build`, `run`, `paused`, `dormant`, `archived`.

Tech vocabulary first; the traditional term is a label, never a requirement.
Every principle is a hypothesis (H1-H9) with a measurement. A principle that fails its test is dropped.

## 1. Five functions (generation cycle)

| Function | Label | Holling | What it is in Alta | Where it lives |
|---|---|---|---|---|
| BUILD | Wood | r | New modules, skills, automations, agents | MANIFEST `phase: build`; consult protocol (charter §6); `architect/inbox/ideas.md` |
| RUN | Fire | K | Automations, LaunchAgents, agents doing their jobs | Gateway automations, `~/Library/LaunchAgents/ai.altasystem.*`, MANIFEST `phase: run` |
| STATE | Earth | K | Memory and the record of truth | gbrain (local), knowledge_base, MANIFEST.yaml, `data_collection/`, `library/` |
| AUDIT | Metal | Ω | Review, pruning, archiving proposals | Reviewer (core): merge gate, daily/weekly/monthly reviews (`REVIEWER.md`), `alta-os-check`; rules registry kept by the Architect |
| RESERVE | Water | α | Night, backups, free resources, reorganisation | Night window 00:30-05:30, backups, restore test, heavy-job queue |

Generation: BUILD → RUN → STATE → AUDIT → RESERVE → BUILD.

## 2. Five controls (each one a check, WARN first)

| Control | Meaning | Check | Hypothesis |
|---|---|---|---|
| Water → Fire | Resources limit execution | RAM pressure > 85 % WARN; at most one heavy job at a time (semaphore in `gbrain-local-defer.sh`); Alta Protocol soft limits self-tune along a ladder (freeze → one step tighter, 3 clean nights with real demand → one step looser), firm anti-freeze guards never move | H1 |
| Metal → Wood | Review limits creation | At most 2 modules in `phase: build` (WARN at 3) | H2 |
| Earth → Water | State defines what must be kept | Every RUN module declares `backup:`; weekly restore test | H3 |
| Fire → Metal | Use protects from pruning | No archive proposal without 30 days of usage telemetry | H5 |
| Wood → Earth | Novelty keeps memory alive | Schema age and migrations per quarter | H9 |

Failure modes: **over-control** (Metal crushes Wood: review paralysis, nothing ships; measure BUILD→RUN lead time)
and **reversed control** (Fire overflows Water: the 2026-11-23 RAM freeze; measure freezes per month).

## 3. Three nested speeds (panarchy)

| Level | Clock | AUDIT owner | Budget |
|---|---|---|---|
| Fast | day (23:15 review, night window) | Reviewer daily (Opus) | one heavy job at a time, RAM < 85 % |
| Medium | week (Sunday) | Reviewer weekly (Fable) | restore test, dormancy, debt indicators |
| Slow | month (1st) and quarter | Reviewer monthly (Fable) + the owner | dissolution proposals, BUILD admissions, rewrites |

- **Firebreak (H7):** an incident is handled at its level (runbook); it only escalates when its runbook fails.
- **Memory channel (H8):** post-mortems become rules (`rules-registry.md`); stable patterns become playbook pages and templates.

## 4. Invariants

Budgets (RAM, heavy-job slot, BUILD slots), the charter, and write scopes per agent.
Chosen Ω over endured Ω: dissolutions are planned (monthly proposals), never automatic.
Nothing is deleted without the owner. Controls start in WARN; blocking is a breaking change and needs the owner.

## 5. Four capabilities

| Capability | Mechanism | Function |
|---|---|---|
| Self-repair | retries, runbooks, restore test, automation-error detection | RUN / RESERVE |
| Self-regulation | RAM budget, heavy-job semaphore, BUILD limit, night window | RESERVE → RUN, AUDIT → BUILD |
| Self-improvement | reviews, debt indicators, post-mortem → rule; `alta-improve` collector + the Architect's daily, weekly and monthly passes, lanes L0/L1/L2 = A0/A1/A2 (`ARCHITECT.md` section 3) | AUDIT → STATE |
| Self-growth | ideas → consult → BUILD slot; stable → template (playbook, GitLab alta-system/install) | RESERVE → BUILD |

## 6. Hypotheses

| # | Hypothesis | Measure | Stage |
|---|---|---|---|
| H1 | A resource budget prevents freezes | freezes/month; RAM > 85 % samples; heavy-job overlaps | MVP |
| H2 | Limiting concurrent BUILD improves what ships | BUILD count; BUILD→RUN lead time | MVP |
| H3 | An untested backup does not exist | weekly restore test green; RUN modules with `backup:` | MVP |
| H4 | Visible phase and load reduce orphans | modules dormant > 30 d; automation errors found < 24 h | MVP |
| H5 | Never archive what is used | usage telemetry present before each archive proposal | v2 |
| H6 | Chosen Ω cost less than endured Ω | recovery time, planned vs incident | v2 |
| H7 | Isolating levels limits propagation | incidents escalating one level | v2 |
| H8 | Lessons climb into the charter | post-mortems → rules; incident recurrence | v2 |
| H9 | Novelty keeps memory from freezing | schema age; migrations per quarter | later |

## 7. Autonomy and rhythms (v2, 2026-11-24)

Goal: the owner out of the loop. Three autonomy levels: A0 automatic (reversible), A1 veto window (72 h, archive before purge),
A2 never automatic (user data deletion, money, third parties, publishing, secrets). A1 is active in the charter (since 2026-11-24); the owner's explicit go ends any window (R-017).
Nested rhythms: hourly pulse (no LLM) → 24 h meridian clock → week (one element per day) → lunar month (α r K Ω on real phases)
→ season (Shmita pass) → year (charter review). Details in the v2 plan.
Status (2026-12-02): the cycle, the quarter and the year run as checkpoints, tech first: Planning (α), Check-in (r),
Scorecard (K), Cleanup (Ω), the Quarterly review and the Charter review. The Engine computes the dates
(`alta-rhythm`, `lib/alta_rhythm.py`) and ships the automation "Daemon · rhythm"; the workflow `rhythms` ships one
skill per checkpoint. Each one proposes, never acts (`docs/rhythms.md`).

### 7.1 Self-repair of the Gateway lock (2026-11-26)

Incident 2026-11-26 02:48-11:10: the Gateway died, its state lock still named the dead PID under the old hostname, and
every restart was refused ("cannot verify Gateway ownership"); the watcher alerted but could not repair, and only the
11:09 reboot cleared it. Repair is the separate verb `pulse.py gateway-recover`; `gateway-watch` stays the alerting
watcher and calls it after 2 down ticks, governed by `~/.config/alta/lifecycle.json` `gateway_watch.auto_recover`
(`dry-run` by default until a real outage has shown the "would recover" alert, then `on`; `off` disables). Autonomy
level A0 (reversible, documented OpenClaw procedure) but only on proof: one holder PID, SQLite state only, heartbeat
>= 10 min, lock records match the machine digest and PID namespace pinned on the last healthy tick in the same boot,
no live openclaw gateway / update / doctor process, no listener, `/healthz` failing. One `--confirm` per outage; any
doubt is an alert. No lock holder means nothing to recover: refused and alerted, never a restart (Reviewer
2026-11-26). Decisions go to `gateway-recover.jsonl` (on change, append-only, rotated); the raw `recover-lock --json`
is kept once per outage in `gateway-recover-raw.jsonl` (0600, never alerted) as evidence for the upstream bug.
Restart goes through the supervisor, the macOS app (respawn grace, then quit and reopen); a loaded
managed Gateway LaunchAgent is refused; never a hand-started Gateway, never a launchd restart.
