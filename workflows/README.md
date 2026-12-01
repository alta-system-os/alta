# alta-system/workflows

Every optional Alta workflow, in one repo. A client turns each one on or off; the list they choose from is
[`workflows.toml`](workflows.toml) at the root of this repo. `alta-bootstrap --with <id>` installs one (with its
dependencies) from this repo at the ref the owner's `alta.lock` pins. The contract with the Engine is
[`INTERFACE.md`](INTERFACE.md).

## Taxonomy

Alta System has six kinds of things. The question that sorts them: does **every** client have it, and is it Alta glue
or a standalone piece?

| Kind | Where | Who has it | What it is |
|---|---|---|---|
| **Engine (core)** | `alta-system/engine` | every client | What every Alta system runs: bootstrap, the core agents (operator, reviewer, memory, guardian, architect), checks, hooks (`alta-hook`), backup, views. No optional workflow ships inside the Engine. |
| **Workflows** | `alta-system/workflows/<id>/` (this repo) | the clients who turn them on | Alta glue around packages, apps and the Engine: skills, commands, automations, owner hook points. Each declares its dependencies. Versioned together by this repo's tags. |
| **Packages** | `alta-system/packages/<id>` (own repo each) | pulled in by workflows | A standalone tool with no Alta dependency (no OpenClaw, no Alta paths), open-sourceable, released by tag. Examples: `remarkable`, `whisperx`, `local-tts`, `plaud-pull`, `health-watch`, `kindle`, `video-editor`, `cymatics`. |
| **Apps** | `alta-system/apps/<id>` | per device | A program installed on a device (e.g. `android-app`). A workflow may name the apps it needs. |
| **Agent templates** | `alta-system/agents/<id>` | per client choice | An optional agent (charter, tools, automations), pinned by tag (e.g. `video-editor`, `project-manager`). The core agents live in the Engine. |
| **Internal tools** | `alta-system/tools/<id>` | the Alta team only | Shared tools for the Alta team and operations. **Never installed at a client.** |

Rules that follow:

- A workflow may depend on packages, other workflows, apps and agent templates. A package never depends on a
  workflow or on Alta.
- Owner-specific values never live here. A workflow reads them through the Engine's `alta-hook` (params and hook
  points declared in its `module.toml`), filled in the owner's core repo (`overlays/<id>/`). This repo is shipped to
  every client: no owner name, chat id, path or secret.
- The word "catalogue" is retired. `workflows.toml` is the list.

## Layout

```
workflows.toml            the index: every workflow a client can turn on, plus the package pins
INTERFACE.md              how alta-bootstrap resolves and installs a workflow from this repo
<id>/module.toml          kind = "workflow": version, [workflows] and [packages] it depends on, [requires], [params],
                          [install] script / check / check_args / selftest
<id>/scripts/install.sh   idempotent; links commands into ~/.local/bin, copies skills; never deletes (archives)
<id>/scripts/check.sh     read-only, offline; prints OK / WARN / FAIL lines then END; exit 0 = no FAIL
<id>/tests/selftest.sh    temp HOME, no network
tests/index-check.py      workflows.toml against the folders (dependencies, versions, scripts, cycles)
tests/run.sh              index check + every selftest
tests/bootstrap-fresh-home.sh   end-to-end: alta-bootstrap --with <id> in a fresh HOME at a pinned commit (network)
```

## Workflows

| id | status | depends on |
|---|---|---|
| `sunrise` | ready | none |
| `ipad` | ready | none |
| `people-digest` | ready | none |
| `remarkable` | ready | package `remarkable` v0.2.2 |
| `briefing` (with the morning podcast) | draft (needs an Engine release with workflow hook points in alta-hook) | workflow `sunrise`, package `remarkable`; optional `people-digest`, `health-watch`, `plaud-pull` |
| `dji-ingest` | ready | packages `whisperx`, `plaud-pull` (v0.2.0, `alta-system/packages/<id>`) |
| `cymatics-content` | ready | package `cymatics` v0.1.2 |

`draft` means listed but refused by `alta-bootstrap` until its dependencies are released.

## Working on this repo

- Branch `build/<date>-<topic>`, never push `main`: the Reviewer merges (R-054).
- Run `tests/run.sh` (with `ALTA_ENGINE=<engine checkout>` for the workflows that need `alta-hook`) and the secret scan
  (`gitleaks detect --no-banner`, plus `agent-precommit.sh --scan-text` from the Engine) before every push.
- A new workflow: add `<id>/` with the files above, add `[workflows.<id>]` to `workflows.toml`, run `tests/run.sh`.

### Bundled local speech synthesis

`packages.local-tts.path` resolves to `packages/local-tts` in this checkout, like reMarkable.
Bootstrap uses that path, not a private GitLab clone. The upstream tag/commit record provenance only.
See [local-tts](../packages/local-tts/README.md) for install, configuration and offline selftest.
The TTS server, model weights and owner reference audio are not included.
