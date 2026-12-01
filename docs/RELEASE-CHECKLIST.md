# Before the public release

Open items to close before Alta System OS goes public. Strike an item only with proof (commit, command output).

## Repository
- [x] Repository: `alta-system-os/alta` (decided 2026-12-01). If it changes: `ALTA_REPO` in `install.sh` and the
      clone URL in `templates/onboarding/FIRST-MESSAGE.md` if it changes.
- [ ] Make the repository public; then drop the `gh auth git-credential` fallback in `install.sh` (`engine_pin_install`).
- [ ] Final privacy pass on the whole tree: `gitleaks dir .` and a grep for personal names, emails, paths, chat ids.

## Install path on the Mac
- [ ] The checkout still installs to `~/alta_system/alta-system/engine` (the old Engine path). Rename it (for example
      `~/alta_system/os`): many files depend on this path (install.sh, alta-bootstrap, agent templates, the Reviewer merge
      allowlist and its tests, README). Needs a migration for existing installs.
- [ ] Still named "Engine" in code, docs and messages (`alta-engine`, `ENGINE_*`, `.alta-engine`): rename to Alta System OS
      where users see it.

## Workflows
- [x] Generic external-drive media import ships without private packages; StartOnMount LaunchAgent, safe volume filtering and concurrency lock tested offline.
- [x] Owner-only content workflow excluded from the public release (owner decision, 2026-12-01).
- [x] Package `local-tts` ships publicly in `packages/local-tts` with LICENSE/NOTICE; no private clone, model or reference audio.
- [ ] `workflows/README.md`, `INTERFACE.md` and `CHANGELOG.md` still describe the old separate `alta-system/workflows`
      repository and `alta-system/packages/<id>` repos.

## Validate on a clean Mac
- [ ] Full `curl -fsSL https://os.altasystem.ai/install | bash` on a wiped Mac: non-interactive OpenClaw onboard, the
      collector reader turn, the Guardian and Memory offers, system modes, the welcome tour.
- [ ] `os.altasystem.ai`: Vercel project and domain, `/install` rewrite pointing at this repository's `install.sh`.
