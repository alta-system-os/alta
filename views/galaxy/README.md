# alta-map: the system map (Alta Engine, module `galaxy`)

`alta-map` builds one file per machine, `~/.local/share/galaxy/system-map.json`, from the repos of your system, and
shows the **Modules list**: what you have, what is building, what is incomplete and what is missing, and how to install
it. Every element says where it comes from; an element with no source is a **mock** (`MAQUETTE`) and is counted.

Design: plan `galaxy-consolidation` (2026-11-25), schema `alta.map/1`. Since step M2 the Galaxy, Body and Cycles
views read the same file: `alta-map build` renders `site/index.html` from the template `site/galaxy.html` (this folder)
with the map inlined.

The map shows **your own system only** ({{OWNER_NAME}}, 2026-11-25). Modules carry their source: `engine` (MANIFEST layer
`alta-engine`, or `agents/<id>/` of the Engine checkout) or `owner` (your OS repo). The four core agents around the Daemon
(Architect, Operator, Reviewer, Guardian (core); the Daemon, the main agent, holds the memory at the centre) are listed with their element and the `holders` / `watched_by`
matrix of `architect/views.yaml`. Another owner's system appears only as a **peer**: one name, declared in
`[peers]` of `~/.config/alta/system.toml`, reachable via alta-exchange. Nothing about a peer is read or measured.

## Quick start on a fresh machine (only your demo file and agent.toml)

Requirements: macOS, `python3` >= 3.11 (`brew install python`; the system python 3.9 is too old). No network, no
server, no account, no secret value is ever read.

```sh
cd <your OS repo>                       # e.g. the folder holding agent.toml and demos/<you>.toml
python3 <alta-engine>/views/alta-map modules --fresh     # the Modules list in the terminal
python3 <alta-engine>/views/alta-map build --open        # the same list as an offline page (works on a phone)
python3 <alta-engine>/views/alta-map check               # counts: measured / declared / MAQUETTE, and every mock
python3 <alta-engine>/views/alta-map selftest            # offline tests in a temp HOME
```

What you will see on day 1:
- Your owner name and org come from `demos/<you>.toml` (or `agent.toml`), never from the tool.
- Modules listed in `[core] on` are probed on your machine (their commands, required paths, secret *names*,
  RAM). Result: `running` (all present), `incomplete` (something missing; each missing item has a "how" line), or
  `declared` (selected, nothing to probe).
- Modules in `[core] optional`, and every other module of the catalogue, are `available`, with their requirements and
  playbook page.
- A module named in your demo that no catalogue knows is `unknown` and counted as **mock** until it gets a module id.

The catalogue comes from `views/galaxy/catalogue.json` shipped next to the tool (module ids, layers, requirements and
playbook page names; no descriptions, no owner data). Use `--catalogue FILE` to read another snapshot.

## Commands

| Command | Does |
|---|---|
| `alta-map collect [--no-checks] [--examples]` | writes `system-map.json` (runs each MANIFEST module's read-only `check` unless `--no-checks`) |
| `alta-map build [--open]` | collect + writes `site/index.html` (Galaxy, Body, Cycles, Modules tabs) and `site/modules.html` (offline files) |
| `alta-map check [--quiet]` | read-only: sources parse, views rows, `requires` keys, LaunchAgent copies, catalogue snapshot, provenance counts; WARN per mock |
| `alta-map modules [--owner X] [--state S] [--fresh]` | the Modules list in the terminal (reads `system-map.json`, `--fresh` recollects) |
| `alta-map catalogue --out FILE` | generic catalogue snapshot from a MANIFEST |
| `alta-map selftest` | offline tests in a temp HOME, inherited `GIT_*` / `ALTA_*` variables dropped |

Where the system is found (through `lib/alta_owner.py`, like every Engine tool): `--os-repo DIR`, else
`ALTA_OS_REPO`, else top-level `os_repo` in `~/.config/alta/system.toml` (`ALTA_SYSTEM_TOML` overrides the path),
else the current folder (or a parent) holding `MANIFEST.yaml`, `demos/` or a core `agent.toml`, else the checkout
holding the tool (never an Engine checkout). A malformed `system.toml` is an error (exit 2), never "absent".
Template: `templates/system.toml.example`.

```toml
owner = "<you>"
os_repo = "~/path/to/<you>-operating-system"
engine = "~/path/to/alta-engine"          # optional: agents/<id>/agent.toml become Engine modules

[peers.otherowner]                        # optional: one opaque peer system (name only)
name = "Other Owner"
via = "alta-exchange"
```

## States and provenance

| State | Meaning |
|---|---|
| running | installed, phase run (or probes all ok), check ok |
| building | phase idea / design / build, or a module still on its branch (`overlays/galaxy/pending.toml`) |
| degraded | installed, its check fails |
| incomplete | installed or selected, at least one requirement is missing |
| paused / dormant / archived | phase |
| available | in the catalogue, not installed here |
| declared | selected in your demo file with nothing to probe |
| unknown | named somewhere, no catalogue entry |

Provenance (derived, never typed; plan §4.3): `measured` (probed here, fresh), `stale` (probed, too old), `declared`
(read from a repo or config file: MANIFEST, agent.toml, views.yaml, system.toml), `example` (fixture in
`views/galaxy/examples/`, opt-in `--examples`), `mock` (no source, shown as **MAQUETTE**). Elements without a source
stay on the map, marked MAQUETTE ({{OWNER_NAME}}, 2026-11-25). Other owners' demo files are not read.

## `requires` (MANIFEST field, optional)

```yaml
requires: {modules: [os-core], bins: [{name: restic, how: "brew install restic"}], paths: ["~/some/dir"],
           secrets: ["keychain:<service>", "file:<path>", "env:<NAME>"], params: ["system.toml:section.key"],
           devices: [...], accounts: [...], min_ram_gb: 16}
```
Devices and accounts have no probe yet: they are listed as "not checked", never as ok.

## Tests

`alta-map selftest` (or `python3 views/galaxy/tests/test_alta_map.py`; offline, temp folders only).

## On a clean Mac installed from the Engine (card 6c896b76)

`alta-bootstrap apply` step **S5 galaxy** (after the owner phase: it needs the `alta-map` link from S4 and the owner
OS repo from O3/O4) renders `launchagents/ai.altasystem.galaxy-status.plist` with the owner's home, creates
`~/Library/Logs/alta-galaxy/`, runs `alta-map build` once, checks `~/.local/share/galaxy/site/index.html`, then loads
the job (`alta-map build` every 15 min, one `--- <date> rc=N` line per run in `refresh.log`). No owner file is
needed: without `overlays/galaxy/` (no drawing.json, layout.toml or pending.toml) the page uses the generic layout of
`base.json`, and the test `test_clean_mac_no_overlays` proves it holds no owner string. The legacy status collector
of the reference system is a separate owner job (`ai.altasystem.galaxy-legacy`, module galaxy-live).

## The galaxy page (`site/galaxy.html`, step M2)

The page **is the original interactive galaxy** (the hand-built page of 2026-11-22..25: universe, galaxies, solar
systems, station, panels, Quick/Advanced, search, legend, animations). Its code moved here unchanged as the
template; only its data source changed (M2 redo, {{OWNER_NAME}} 2026-11-25: "keep the design, swap the data"). Changes to
the code: owner values replaced by `__OWNER__` / `__PEER__` (and the owner galaxy id read from the data), the data
block `/*DATA-START*/const GALAXY = __DATA__;/*DATA-END*/`, a small MAQUETTE tag (hatched, amber) on every element
without a source, a "Modules (alta-map)" section in the side panel, and two guards so an opaque peer draws no
devices or lanes. Canvas 2D, vanilla JS, no network.

`alta-map build` writes `site/index.html` and `site/galaxy-data.json` through `views/galaxy/galaxy_data.py`:

| Input | Gives |
|---|---|
| `system-map.json` (this tool) | states, provenance, views keys, core agents, peers, counts |
| `overlays/galaxy/drawing.json` of the OS repo (owner module galaxy-live, optional) | positions, sizes and texts of the hand-drawn galaxy, `peerSlots` |
| `views/galaxy/site/base.json` (Engine) | vocabulary, palette, station and generic texts; a generic layout when there is no drawing |
| `legacy.dir` named by the drawing (optional, read-only) | `live` (status.json), talents / machine room / fleet blocks and their sub-pages, until M3/M4 |

Rules (`galaxy_data.py`):
- A drawn element with `views` (an `architect/views.yaml` galaxy value) or `module(s)` takes the state of those
  modules (`map`: modules, state, provenance); its moons take the sub keys (`Briefings/morning` -> moon `morning`);
  extra sub keys become moons. Accounts and devices bind to the modules whose `requires` names them (declared,
  not probed). Every other drawn element keeps its place and gets `map.mock`: tagged MAQUETTE (one tag per mock
  subtree) and labelled in the panel.
- Modules no element shows become planets of the brain on its outer orbit (grouped by views key; `Unplaced` when
  there is no views row), devices under `Personal devices/...` join the cluster.
- Core agents (R-048, R-050), all five including the Architect, sit on their own orbit, the closest to the sun
  (`brain.core`, `brain.coreOrbit`, first angle chosen away from the first-orbit planets), drawn as a hexagon in the
  element colour (Wood green, Fire red, Earth ochre, Metal silver-white, Water blue) with a thin ring and a short
  label. Their modules (`agent-<id>`, views values ending in `/<id>`, and for the Architect the `Architect OS` views
  key) are folded into the agent's panel and never drawn again as planets. The station has no Architect object.
- Focus layout: the owner galaxy carries `focus`, sparse overrides of its geometry (a frame with the screen's aspect,
  anchors spread with it, larger brain orbits, inputs and memory). While the galaxy is isolated the page interpolates
  towards it, so the galaxy fills the screen; the universe view keeps the drawn geometry. Label levels are corrected
  for the larger world size. Tune with `focusLayout` in the drawing (width, height, inputs, memory, companies).
- Pulsars (live Alta Map, phase 0): `alta-map collect` writes `automations` into `system-map.json`, one row per
  OpenClaw automation of the OS repo export (`automations/*.json`: name, agent, enabled, schedule; never the payload or
  description), every job the OpenClaw Gateway lists (`openclaw automations list --all --json`, all pages, cached 60 s
  in `automations-live.json`; a fresh install has no export, so this is its only source; on the same id the Gateway's
  copy wins and its run record, `consecutiveErrors` / `lastRunStatus`, marks it `error`) and per installed `~/Library/LaunchAgents/ai.altasystem.*.plist` with a StartInterval or
  StartCalendarInterval (KeepAlive services are not pulsars). The module is the MANIFEST module whose `automations`
  names it (by id or name); the period is the schedule's average gap (cron estimated); the state is `idle` when
  disabled, `error` / `warn` when the pulse's fresh `status.json` (under 3 h) lists it as failing / overdue, else `ok`.
  `galaxy_data.py` turns the enabled ones into `live.pulsars` (they replace the legacy collector's list), and the page
  hangs each on the planet or moon showing its module, else its core agent, else the owner's brain. Overrides for
  tests: `ALTA_LIFECYCLE_STATUS`, `ALTA_LAUNCHAGENTS_DIR`, `ALTA_AUTOMATIONS_LIST` (a listing file, `""` = none),
  `ALTA_OPENCLAW_BIN`.
- Peers (`[peers]` of system.toml): one opaque galaxy each in a `peerSlots` frame: a sun with the name, an
  "peer · via alta-exchange" under its name, nothing inside. No lane is drawn between galaxies (the station already
  links them; {{OWNER_NAME}} 2026-11-25); the page still supports lanes of type `exchange` if a drawing adds them.
- Counts are computed: galaxy subtitle (modules, running, building, core agents) and the header line (elements
  from sources vs MAQUETTE, map counts).

URL parameters of the original page work as before (`?view=universe|galaxy-<id>|station|<object id>`, `panel=`,
`paused=1`, `t=`, `mode=advanced`, `dock=legend`). Owner drawing in the OS repo; no owner value in this module
(`alta-map selftest` checks the template).

## The live Alta Map: Galaxy, Body, Cycles (2026-12-03)

One map, three lenses, the same data (`system-map.json`), plus the rhythm clock:

| Lens | Page | Shows |
|---|---|---|
| Galaxy | `site/index.html` (`/galaxy.html` in the app) | what exists and runs; pulsars = the automations |
| Body | `site/body.html` (template `site/body.html`, data from `lens_data.py`) | the centre model (Hetu): the Daemon (Earth) at the centre, the four core agents on one orbit, each module in the phase of its `architect/views.yaml` `cycle.element`; sheng around the ring, ke across it; the watch matrix checked against both cycles (`wu` = reversed control, `mismatch`, `weak` = the controller's own automations fail, `unwatched`, `cheng` = a measured control that overacts) |
| Cycles | `site/cycles.html` | the 24 h clock in twelve two-hour slots (job first), every enabled automation at its daily times, faster ones as inner beats, module slots from `views.yaml`, the cycle's next checkpoints |

Cheng (a control that overacts) is measured, never guessed: `lens_data.control_signals()` scores each ke pair over
7 days from the local journals, read only and counts only. A pair is `cheng` only when the controller holds a lot AND
the controlled side stalls; one signal alone is a strict but useful control. A missing journal = `not measured`.

| Pair | Holds (pressure) | Stalls (stagnation) |
|------|------------------|---------------------|
| Metal → Wood (Reviewer over Architect) | build/* branches waiting > 3 days (git) | no merge in 7 days on any ref while build branches wait (git) |
| Water → Fire (Guardian over Operator) | share of pulses with the Operator over budget (`lifecycle/pulse.jsonl`), Guardian holds (`lifecycle/guardian/actions.jsonl`: budget lowered, card deferred, delete refused) | Operator automations failing or overdue |
| Fire → Metal (Operator over Reviewer) | share of pulses with an open anomaly | daily reviews missed (`~/.local/share/reviewer/<date>/`) |
| Wood → Earth (builds over the Daemon) | pulses with a heavy job while RAM is low | the Daemon's own automations failing or overdue |
| Earth → Water | not measured yet | |

Limits: `CHENG_DEFAULTS` in `lens_data.py`, overridden by the `"cheng"` key of `~/.config/alta/lifecycle.json`. The
Body lens paints a cheng ke line orange and lists every pair under "Control strength". Test overrides: `ALTA_LIFE_DIR`,
`ALTA_REVIEWER_STATE`.

### Orphans, the imbalance gauge, the versions (2026-12-03)

- **Orphans (Galaxy).** `alta-map` marks an automation `orphan` (with one line of why) when it runs with nothing
  holding it: its MANIFEST module is not installed or is archived; or no module names it and its OpenClaw agent does
  not exist (no agent id = the default agent, held); or no module names it and it is an `ai.altasystem` LaunchAgent this
  checkout does not ship. "No module" alone is not an orphan (most jobs have none yet). Orphans are grey pulsars with a
  dashed ring, drifting outside the outer orbit; their panel offers "Attach to a module" and "Propose retiring it"
  (archive or disable, never delete), both as a question to the Daemon: nothing changes without a yes.
  `meta.counts.orphans` counts the enabled ones.
- **Imbalance gauge (Body).** One ring around the Daemon, its width the sum of every open gap, one arc per phase that
  carries it. Weights (`IMBALANCE_WEIGHTS`): cheng and reversed control 3, a module not healthy, weak control and an
  orphan 2, a failing automation, a watcher off the cycles and a role nobody watches 1, an element without a source
  0.5 (at most 3 in all, `mock_cap`). Zones: calm up to 6, tense up to 15, then out of balance. The aim is the calm zone, not zero. Override with the
  `"imbalance"` key of `~/.config/alta/lifecycle.json` (`calm`, `tense`, `weights`).
- **Versions (Cycles).** Numbered from the ritual records (`~/.local/share/rhythms/records.jsonl`): v1.0 to start, a
  Cleanup closes a minor version, a Quarterly review a major one. Each close passes on at most 7 seeds
  (`alta-rhythm record cleanup <id> --seed "..." --seed "..."`); `alta-rhythm versions [--json]` prints them. The dial
  shows the version under the time and its seeds as gold points; the centre opens the history.

Tech first: organs, the organ clock, the moon and the seasons show only with **Inspirations** on, always with the line
"A metaphor for system tasks, not health advice." The moon sets the review cadence; the adaptive-cycle phase comes
from real events. The pages link to each other (tabs keep `?focus=`), and over http (the app) each item has
"Ask <Daemon>", which opens `/app.html?ask=...` with the question waiting in the chat box.

Live: `alta-map live --json [--write]` returns `{version, galaxy, body, cycles, automations, activity}`: the last map
from disk (probes and checks of the 15 min build) with its fast layers refreshed (automations and their state, git
activity of the OS repo: build/* branches and the last commit of each module's files, the rhythm clock). `--write`
rewrites index.html and the lens pages when the structure version changed. The app's `server.py` serves it at
`GET /api/map` (at most one run every 10 s, ETag); the pages poll it every 10 s while visible: state changes are
patched in place, a structure change (`meta.structVersion`) reloads the galaxy.
