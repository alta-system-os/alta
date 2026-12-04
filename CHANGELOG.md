# Changelog

Alta Engine releases. Each release is an annotated tag `vMAJOR.MINOR.PATCH` on `main`; the installer
(`alta-system/install`, `ENGINE_SHA_RELEASE`) pins the commit of the current one. Optional workflows are not part
of the Engine: they come from `alta-system/workflows`, pinned in `templates/owner-os-repo/alta-lock.toml`.

## Unreleased

Voice in the core: the owner can talk to the Daemon right after onboarding.

- Installer, step "memory and core agents" (`voice_into_gateway` in `lib/alta_machine.py`): whisper.cpp was installed
  since the first installer, but no model was (the private voice-transcription module was lost in the migration), so
  OpenClaw reported "model file not found" and fell back to any cloud key it had. It now downloads one multilingual
  model (`ggml-large-v3-turbo-q5_0`, about 550 MB, pinned to a Hugging Face commit and its sha256, resumable, with a `SOURCE.md` next to it: URL used, commit, dates, licence, written whenever it is missing) into
  `~/.local/share/alta/models/whisper/` and names local whisper as OpenClaw's audio model, so voice notes are
  transcribed on the machine and a configured cloud key never wins. On macOS, Talk mode is set to the Mac's own voice
  (`talk.provider = system`) and the owner's language (`talk.speechLocale`). Anything the owner already set is kept;
  re-runs change nothing. The verification adds "voice: local transcription" (skipped when whisper.cpp itself is missing: H3 reports that).
- BOOTSTRAP: new Q4 "Talk to me by voice": the Daemon checks the voice setup live, walks the owner through Talk mode
  and the macOS microphone and speech-recognition prompts, confirms the first spoken message, and offers realtime
  voice (OpenAI, cloud, paid) only on request. Q5 now relies on it.

Fixes:

- Reviewer on a fresh install: its merge gate (`agent.toml` exec argPattern, `reviewer-act premerge`, the daily merge
  queue) refused `fix/`, `docs/` and `chore/` branches, the names used on the public repo; they are typed branches now
  (`ARCHITECT.md` section 2). It may also run a worktree's Python tests (`tests/*.py`, no arguments), so it can check a
  fix like `tests/test_python_floor.py` itself. Allowlist count in the docs corrected (34 entries, 25 with argPattern).
- `agents/reviewer/reviewer-fresh.sh` (linked to `~/.local/bin`): main's review hand-off rule called it, but it was
  never shipped. It archives the Reviewer's idle sessions (recoverable, still searchable) so each review starts fresh,
  never cuts a review in progress, and never blocks the hand-off. The Reviewer's main session cannot be archived: it
  is reset (`sessions.reset`). A session with no status counts as idle only when the Gateway reports no active run;
  `killed` counts as idle. Selftest run by `reviewer-daily.sh check`.
- `task-dispatch.py`: a Reviewer session with no status yet (just reset) counts as idle, not busy.
- `tests/test_template_commands.py`: every `~/.local/bin/<name>` an agent's rules call must be a linked Engine script.
- `intake-act` runs again on a fresh macOS install: its shebang is `/usr/bin/python3` (Python 3.9, no `tomllib`), so
  every "Daemon · intake" run failed with `ModuleNotFoundError`. Under Python < 3.11 it now re-runs itself once under
  the Python 3.11+ the installer provides (python@3.13), and says how to fix it when none is found.
- `tests/test_python_floor.py`: fails when a tracked script run by `/usr/bin/python3` imports a 3.11+ module at top
  level without a version guard.
- The install's last step no longer turns on "Task board · dispatcher" when `alta-protocol` is not installed (an OS
  repo module, not shipped in the Engine): without its idle gate `task-dispatch.py` answered FAIL on every 5-min run.
  It says why the job stays off; the owner turns it on once alta-protocol is there (`AUTOMATION_NEEDS` in
  `lib/alta_machine.py`).
- Main's operating rules (`templates/main-workspace/os-core.md`) no longer say every automation starts disabled: the
  install turns them all on once (owner's choice, 2026-12-03); only one added later starts disabled.
- Alta window, Telegram after the install: the bot's token reference is written again (an unset `config get` prints
  an error object on stdout, which was taken for a value, so the channel stayed "not configured"); the token
  reference, the group and the owner go into the config in one write (one channel reload instead of three); the
  hand-over runs in the background and one live line says what is happening (saving, waiting for the agents to
  finish their work, starting, on) instead of a frozen window for minutes. Test: `install/tests/telegram-async.py`.

Rhythms (lifecycle v2 section 7): maintenance on a fixed calendar, tech first.

- `lib/alta_rhythm.py` and `scripts/run/alta-rhythm` (linked at S4): the four principal lunar phases, the equinoxes
  and the solstices to about a minute (Meeus chapters 27 and 49, checked against an independent ephemeris), and the
  checkpoints that fall on them: Planning, Check-in, Scorecard and Cleanup every ~29.5 days, a Quarterly review, a
  Charter review at the winter solstice (hemisphere aware). Commands now, line, next, due, rituals, context, measure,
  record, records, pages, ics, selftest; `--at` replays any instant. No model, no network.
- Automation template "Daemon · rhythm" (`templates/automations/rhythms/`, alta-bootstrap M3, created disabled,
  key alta:rhythms:ritual): hourly 08:15 to 21:15, fires only when a checkpoint is due, has not run and its skill is
  installed (workflow `rhythms`); retried once after 6 h, never more.
- Pages next to the galaxy: the live clock (`views/rhythms/rhythms.html`) and "How your system keeps time"
  (`views/rhythms/universe.html`), tech first with the inspirations behind a toggle. `alta-map build` renders them;
  the galaxy header links to them.
- Inside a checkpoint: each checkpoint carries what its skill reads, the rules it applies and what it gives
  (`RUNBOOK` in `lib/alta_rhythm.py`). The universe page plays one run step by step (due, context, reads, decides,
  writes the note, asks one question, records) with a generic example; the live clock links to it.
- `docs/rhythms.md`, `tests/test_alta_rhythm.py`; `pulse.py` and `lifecycle.md` point to the module.

## v0.2.2 (2026-11-30)

Salvage of three unmerged Engine branches by Kuro (kuro/2026-11-25-bootstrap-existing-os-repo,
kuro/2026-11-25-owner-manifest-list, kuro/2026-11-26-host-checks), ported to the current layout.

- alta-bootstrap adopts an existing OS repo: system.toml naming an os_repo outside ~/alta_system/<group>/core keeps that
  repo (checked, never seeded or pushed); without a group, no GitLab group is asked or created. O4 compares paths by
  resolved path and allowed_git_hosts as a superset. An existing ~/.config/alta/timezone is the proposed time zone.
- alta-os-check reads both MANIFEST layouts (lib/alta_manifest.py: mapping, and the older list layout), adds a host
  row (dangling ~/.local/bin links FAIL, unlisted ai.altasystem.* LaunchAgents WARN, unlisted mirrored skills WARN),
  keeps spaces in quoted paths, exempts a module's optional_paths, and treats reserved ids as owner data
  (MANIFEST reserved_ids; a new owner's core may name the Guardian).
- pre-commit and the privacy guard: sk- keys are anchored (task-, desk- no longer match), sk-proj- keys and JWTs
  are secrets.
- depmap: command-payload automations (argv) are dependencies.

## v0.2.1 (2026-11-30)

Maintenance release after the overhaul of 2026-11-30.

- alta-bootstrap step 7: the per-agent permission probes are added with `--no-deliver`, so a Gateway with more than
  one channel no longer refuses them ("announce delivery requires an explicit channel").
- alta-protocol: the run error handler binds the exception before its nested state update (no reliance on the
  except-block name).
- Engine CHANGELOG (this file), written into the Engine root by the stage like the README.
- Tests: test-engine-ready expects the current pre-commit hook (`--changed`) and compares Engine and owner
  `alta-os-check` output with the same normalisation as the stage (checkout paths, owner-core verdicts).
- Seed pin: `alta-system/workflows` v0.2.1 (917a65b: briefing ready).

## v0.2.0 (2026-11-30, rc24)

- No `catalogue/` in the Engine: optional workflows install from the pinned `alta-system/workflows`
  (`alta-bootstrap --with <id>`); the selection is recorded in the owner core's MANIFEST.
- alta-hook resolves hook points of workflow modules from the workflows checkout.
- Core-agent charters live under `agents/<id>/` (ARCHITECT.md, REVIEWER.md, lifecycle.md, body-map.md);
  `lib/alta_core.py` checks an owner core against the R-059 layout.
- agent-precommit: every text scan reads a here-string, so a large input can no longer drop a finding
  (`grep -q` + pipefail SIGPIPE); alta-package-ready: fewer false positives (`self.local()`, layout file names).
- New Engine tools: alta-prefs, evening-check, alta-package-ready; task-dispatch reads the agents' and the owner's
  boards and honours build holds; pulse reports automation job ids and failure classes; Reviewer fresh context.
- alta-bootstrap selftest runs a full fresh-HOME `apply --with sunrise` (section 9).

## v0.1.0 (2026-11-25)

First Engine release (rc1 to rc23 on `main` before v0.2.0 were staged release candidates, untagged).
