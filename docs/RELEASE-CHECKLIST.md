# Before the public launch

Open items to close before Alta System OS is announced. Strike an item only with proof (commit, command output).
Status: **done**, **blocker** (must close before the launch), **open** (can follow it). Owner: who acts.
Last audit: 2026-12-03 on `main` e5a988f (branch `chore/2026-12-03-launch-cleanup`).

## Blockers

- [ ] **Validate on a clean Mac** (blocker, owner: Altais). Full `curl -fsSL https://os.altasystem.ai/install | bash`
      on a Mac with no earlier install: OpenClaw onboard, the Alta window, the unsigned app (Gatekeeper), the
      18 automations, `uninstall.sh`.
- [ ] **Validate on a real Windows PC** (blocker, owner: Cedric). `install.ps1` (WSL2, restart, automatic resume,
      window in the Windows browser), then `uninstall.ps1`.

## Repository

- [x] Repository `alta-system-os/alta` is public (anonymous `api.github.com/repos/alta-system-os/alta`: 200, 2026-12-03).
- [ ] Drop the `gh auth git-credential` fallback in `install.sh` (`engine_pin_fetch`), useless now the repository is
      public (open, owner: installer branch).
- [x] License: MIT, `LICENSE` at the root.
- [x] README, CONTRIBUTING, SECURITY, CODE_OF_CONDUCT, issue and PR templates.
- [x] Uninstall: `uninstall.sh` and `uninstall.ps1`, documented in the README, with tests.
- [ ] Privacy pass: re-run `gitleaks dir .` on the current `main` (last run 2026-12-01: 0 findings) (open, owner: Altais).
- [ ] GitHub settings (owner: Cedric, 5 min): private vulnerability reporting (SECURITY.md points to it), secret
      scanning and push protection, Dependabot alerts; protect `main` (PR + 1 review, no force push).
- [ ] A security contact email besides GitHub reporting (later, owner: Cedric).
- [ ] README onboarding section: check it against the current film (open, owner: Altais).

## Site

- [x] `os.altasystem.ai` live (Vercel `alta-os-landing`), `/install`, `/install.ps1`, `/uninstall.ps1`, `/journey`.
- [x] Hard-coded owner time zone and `fr-FR` date in the galaxy: fixed (only test fixtures keep `Asia/Bangkok`).

## Install path and naming

- [x] The checkout installs to `~/alta_system/alta-system/os` (was `.../engine`). `install.sh` moves an earlier
      install's own checkout there and leaves the old path as a symlink, so LaunchAgents, cron jobs and allowlists
      written with it keep working until `apply` rewrites them (tested in `install/tests/engine-pin.sh`).
- [x] Install messages say "Alta System OS" instead of "Engine".
- [ ] "Engine" stays in internal names (`ENGINE_*` and `ALTA_ENGINE_*` variables, `.alta-engine`, `templates/alta-engine`,
      `docs/engine-reference.md`). Kept on purpose: renaming them breaks existing installs for no user gain (open).

## GitLab wording

- [x] User-facing GitLab wording removed: `install.sh` help (`ALTA_GROUP`), `alta-bootstrap` header, onboarding
      skill and BOOTSTRAP (public GitHub clone, no sign-in), `workflows/README.md`, `INTERFACE.md`, engine reference.
- [ ] GitLab remains as the optional private hosting the Guardian can offer later (`hosting = "gitlab"`), and in
      CHANGELOG history. Intended.
- [x] `docs/known-issues.md` and `agents/EXEC-APPROVALS-FLOOR.md`: client numbering removed; `docs/first-client-pilot.md` removed.

## Workflows

- [x] Generic external-drive media import ships without private packages.
- [x] Package `local-tts` ships publicly in `packages/local-tts`.
- [x] Owner-only content workflow excluded from the public release (owner decision, 2026-12-01).
- [ ] `dji-ingest` is draft: its packages `whisperx` and `plaud-pull` are still private. Bring them into `packages/`
      after a privacy check, then set it back to ready (open, owner: Altais).
