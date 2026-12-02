# Before the public release

Open items to close before Alta System OS goes public. Strike an item only with proof (commit, command output).
Status: **done**, **blocker** (must close before going public), **open** (can follow the release). Owner: who acts.
Last audit: 2026-12-01 on `main` dbaa0bf (branch `release/readme-readiness`).

## Blockers

- [ ] **Make the repository public** (blocker, owner: Cedric). Until then the one-line install cannot fetch
      `install.sh` anonymously, and branch protection, rulesets and private vulnerability reporting are unavailable
      (GitHub answers 403 "Upgrade to GitHub Pro or make this repository public"). Right after: drop the
      `gh auth git-credential` fallback in `install.sh` (`engine_pin_install`; owner: installer branch).
- [ ] **`os.altasystem.ai` domain** (blocker, owner: Cedric). Vercel project `alta-os-landing` exists; domain blocked
      (altasystem.ai belongs to another Vercel account). Needs a Cloudflare DNS-edit token or Cedric's browser for the
      `_vercel` TXT and `os` CNAME. Then check `/install` rewrites to this repository's raw `install.sh`.
- [ ] **Validate on a clean Mac** (blocker, owner: Altais, after the two items above). Full
      `curl -fsSL https://os.altasystem.ai/install | bash` on a wiped Mac: non-interactive OpenClaw onboard, the
      collector reader turn, the Guardian and Memory offers, system modes, the welcome tour.
- [ ] **Stale GitLab wording users see** (blocker, owner: installer branch for `install.sh`, Altais for the rest).
      `install.sh` still prints "GitLab group" (plan step, `ALTA_OWNER`/`ALTA_GROUP` help) and `alta-bootstrap --help`
      still says "`glab auth login`, clone of alta-system/engine". 29 files mention GitLab (`grep -rIli gitlab`);
      the user-facing ones must match the GitHub, local-first install.
- [ ] **Hard-coded owner time zone** (blocker, owner: Altais). `Asia/Bangkok` is fixed in
      `agents/reviewer/reviewer-daily.sh` and `views/galaxy/site/galaxy.html` (which also formats one date in
      `fr-FR`): read the owner's `timezone` and language from `system.toml` instead. (Test fixtures may keep it.)
- [ ] **Stale pilot doc** (blocker, owner: Altais). `docs/first-client-pilot.md` describes the old GitLab invite flow
      and Engine v0.2.2: rewrite for the public install or remove it. `docs/known-issues.md` names a client's hardware
      ("client #2"): fine to keep, but drop the client numbering.

## Repository

- [x] Repository: `alta-system-os/alta` (decided 2026-12-01). If it changes: `ALTA_REPO` in `install.sh` and the
      clone URL in `templates/onboarding/FIRST-MESSAGE.md`.
- [x] License: MIT, `LICENSE` at the root, detected by GitHub (done).
- [x] Privacy pass (done 2026-12-01, owner: Altais). `gitleaks dir .` and `gitleaks git .` (4 commits): 0 findings.
      grep for home paths, owner names, emails, chat ids, Tailscale host names, private IPs, API key shapes: only
      placeholders (`/Users/x`, `-1001234567`, `*.example.invalid`, `192.168.1.20` in a selftest) and detection
      patterns. All commits authored `Alta System <dev@altasystem.ai>`. Re-run before the visibility switch.
- [x] README (English), CONTRIBUTING, SECURITY, CODE_OF_CONDUCT, issue and PR templates (done, this branch).
- [x] GitHub description, homepage `https://os.altasystem.ai`, topics (done 2026-12-01 via `gh repo edit`).
- [ ] After going public (owner: Cedric, 5 min in Settings): enable private vulnerability reporting (SECURITY.md
      points to it), secret scanning and push protection, Dependabot alerts; protect `main` (PR + 1 review, no force
      push). Consider `delete_branch_on_merge`. Issues are on, wiki off, discussions off.
- [ ] A security contact email besides GitHub reporting (open, owner: Cedric): add it to SECURITY.md and
      CODE_OF_CONDUCT.md if wanted.
- [ ] README onboarding section (open, owner: installer branch): when the galaxy-first browser/app onboarding and
      `install.sh -s -- --answers` land, update "Onboarding" (today it documents chat onboarding and
      `alta-bootstrap --answers FILE`, which is what `main` has).
- [ ] Uninstall script (open, owner: Altais): README documents manual removal; no `uninstall` exists yet.

## Install path on the Mac

- [ ] The checkout still installs to `~/alta_system/alta-system/engine` (the old Engine path) (open, owner: Altais).
      Rename it (for example `~/alta_system/os`): many files depend on this path (install.sh, alta-bootstrap, agent
      templates, the Reviewer merge allowlist and its tests, README). Needs a migration for existing installs.
- [ ] Still named "Engine" in code, docs and messages (`alta-engine`, `ENGINE_*`, `.alta-engine`) (open, owner:
      Altais): rename to Alta System OS where users see it.

## Workflows
- [x] Generic external-drive media import ships without private packages; StartOnMount LaunchAgent, safe volume filtering and concurrency lock tested offline.
- [x] Owner-only content workflow excluded from the public release (owner decision, 2026-12-01).
- [x] Package `local-tts` ships publicly in `packages/local-tts` with LICENSE/NOTICE; no private clone, model or reference audio.
- [ ] `workflows/README.md`, `INTERFACE.md` and `CHANGELOG.md` still describe the old separate `alta-system/workflows`
      repository and `alta-system/packages/<id>` repos.

- [ ] `dji-ingest` is draft (open, owner: Altais): its packages `whisperx` and `plaud-pull` are still private repos
      (GitLab `alta-system/packages/*`). Bring them into `packages/` after a privacy check, then set it back to ready.
- [ ] Package `local-tts` (briefing podcast, not used yet) is also a private GitLab repo (open, owner: Altais).
- [ ] `cymatics-content` was left out on purpose (the owner's own content project) (open, owner: Cedric): decide
      whether it ships.
- [ ] `workflows/README.md`, `INTERFACE.md` and `CHANGELOG.md` still describe the old separate `alta-system/workflows`
      repository and `alta-system/packages/<id>` repos (blocker, owner: Altais; part of the GitLab wording item).
