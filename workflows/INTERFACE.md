# INTERFACE: how the Engine installs a workflow from this repo

Contract between `alta-bootstrap` (alta-system/engine) and alta-system/workflows. Version 1, 2026-11-29.
Decision (owner, 2026-11-29): the Engine holds only what every client has; every optional workflow lives in this
repo; `workflows.toml` at its root is the list a client chooses from. Taxonomy: [README.md](README.md).

## 1. Pin

The owner's core repo pins this repo in `alta.lock`, like any shared repo:

```toml
[[repo]]
name = "alta-system/workflows"
path = "~/alta_system/alta-system/workflows"
mode = "pinned"            # detached at the tag's commit
tag = "v0.1.0"
commit = "<full 40-hex SHA of the tag>"
used_by = ["workflows"]
```

The Engine's owner template (`templates/owner-os-repo/alta-lock.toml`) carries the entry for the Engine release it
ships with, so a fresh owner core gets a pin at O3. Moving the pin is a `maint/` change of `alta.lock`, as for every repo.

## 2. Index (`workflows.toml`, schema 1)

```toml
schema = 1
[workflows.<id>]           # id: ^[a-z][a-z0-9-]{0,40}$, folder <id>/ of this repo; "tests" and "docs" are reserved
summary = "..."            # one line shown to the client
version = "0.1.0"          # = <id>/module.toml version
requires = ["<workflow id>", ...]    # other workflows, installed first
packages = ["<package id>", ...]     # keys of [packages.<id>], installed first
apps = ["<app id>", ...]             # alta-system/apps/<id>: reported as needed, never installed by bootstrap here
agents = ["<agent id>", ...]         # alta-system/agents/<id>: reported as needed, never installed by bootstrap here
status = "ready" | "draft"

[packages.<id>]            # one pin per package for this ref of the repo
repo = "alta-system/packages/<id>"
tag = "vX.Y.Z"
commit = "<full SHA of the tag>"
install = "scripts/install.sh"       # run from the package clone
check = "scripts/check.sh"
```

`<id>/module.toml` (kind = "workflow") holds the detail: `[workflows]` and `[packages]` with version ranges and what
each is used for, `[requires]` (bins, paths, devices, accounts: reported, never installed), `[params]` and `[hooks.*]`
(owner values through the Engine's `alta-hook`), and `[install]`:

```toml
[install]
script = "scripts/install.sh"   # idempotent, never deletes (archives), exit 0 = installed
check = "scripts/check.sh"      # read-only, offline, OK/WARN/FAIL lines then END, exit 0 = no FAIL
check_args = ["--install-only"] # optional: arguments bootstrap passes to check (a structural check when the
                                # ordinary check needs owner data a fresh machine does not have yet)
selftest = "tests/selftest.sh"  # temp HOME, no network (run by tests/run.sh, not by bootstrap)
```

The keys of `[workflows]` and `[packages]` in module.toml equal `requires` and `packages` in the index
(`tests/index-check.py` fails otherwise).

## 3. `alta-bootstrap --with <id>`

`--with` takes the Engine's built add-ons (today `supabase`) or a workflow id; any other name is resolved here.

1. **Locate** the checkout: `$ALTA_WORKFLOWS` (development and tests only; reported as `WARN unpinned`), else the
   `path` of the `alta-system/workflows` entry of the owner's `alta.lock`, else `~/alta_system/alta-system/workflows`.
2. **Pin**: with a lock entry, the checkout must be detached at `commit`. `plan` reports a missing or moved checkout
   as DIFF; `apply` clones `https://gitlab.com/alta-system/workflows.git` (base overridable with
   `ALTA_BOOTSTRAP_GIT_BASE`, credentials through `glab auth git-credential`) or fetches, then `git checkout --detach
   <commit>`; `check` reports it as drift. No lock entry and no `$ALTA_WORKFLOWS`: FAIL `no alta-system/workflows pin
   in alta.lock`, exit 64.
3. **Resolve, before any write**: `workflows.toml` schema 1; every requested id and every dependency must be listed
   (unknown: exit 64, nothing written) and `status = "ready"` (draft: exit 69, nothing written); `requires` are
   visited depth-first, a cycle is exit 64; each `<id>/module.toml` has `id = <id>` and `kind = "workflow"`; `install`
   and `check` are executable files inside `<id>/` (symlinks resolved). The result is one ordered list: packages
   first (deduplicated, in first-needed order), then workflows in dependency order.
4. **Run**, after the owner phase:
   - `plan`: one DIFF line per package and workflow, nothing run.
   - `apply`: each package: clone `repo` to `~/alta_system/alta-system/packages/<id>` if missing, detach at `commit`
     (the tag must resolve to it), run its `install` then its `check` from the clone. Each workflow: run
     `<checkout>/<id>/<install.script>`, then `<checkout>/<id>/<install.check> <check_args...>`.
   - `check`: the checks only.
   Every script runs with `ALTA_WORKFLOWS=<checkout>` and `ALTA_ENGINE=<engine checkout>` in its environment, cwd
   the script's folder. First non-zero exit: FAIL line with the last 500 characters of its output, stop.
5. **Record**: after a passing apply, bootstrap writes `workflows = "<checkout>"` to `~/.config/alta/system.toml`
   (the workflows' check scripts read it) and adds each installed workflow id to the owner core's selection
   (`MANIFEST.yaml`, `source: alta-system/workflows/<id>`, Engine lane). A rerun is idempotent.

Exit codes: 0 ok, 1 a FAIL during apply/check, 64 unknown id / invalid index / cycle / no pin, 69 draft.

## 4. What a workflow may assume

- The Engine is installed: `~/.local/bin/alta-hook` (linked at S4), `ALTA_ENGINE` set by bootstrap, else `engine`
  in `~/.config/alta/system.toml`. A workflow finds the Engine only that way, never by a relative path.
- Its packages are installed (their commands in `~/.local/bin`) before its own install runs.
- Nothing else: no owner value except through `alta-hook param <id> <name>` and hook points; no network in `check`.

## 5. Versioning

This repo is released by tags `vX.Y.Z`; any change to a workflow bumps that workflow's `version` and the next repo
tag. The Engine never pins workflows itself: the owner's `alta.lock` does. A breaking change of this interface bumps
`schema` in `workflows.toml`; bootstrap refuses a schema it does not know (exit 64).
