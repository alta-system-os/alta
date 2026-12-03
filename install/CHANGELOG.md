# Changelog

`alta-system/install`: the public installer. Each release pins one Alta Engine commit (`ENGINE_SHA_RELEASE` in
`install.sh`); `ALTA_ENGINE_SHA` overrides it.

## Unreleased · Galaxy-first onboarding

- Start the local welcome flow before sudo/downloads and Claude sign-in, not after bootstrap.
- Ship the galaxy tour and six preference steps inside the curl installer; save allowlisted answers privately.
- Map briefing/tablet choices to the bootstrap plan; the agent skips answered questions and keeps voice Q5 in chat.
- Add the pinned, checksum-verified Electron shell (115.3 MiB arm64 / 119.4 MiB x64); local assembly, ad-hoc signing,
  browser fallback with token rotation, and no remote renderer content.
- Keep no-TTY/opt-out fallback and stop the local server on install exit or user inactivity.
- Re-running with a newer pin moves a clean existing Engine (from Alta System OS, HEAD on origin) to it, detached;
  local changes (path named), local commits or another origin are refused and nothing is changed.

## v1.2.1 (2026-11-30, Engine v0.2.2)

- Pins Engine v0.2.2 (`9cf26e4c60dd5ef7d9e693dadaa4b37dd6236333`): an existing OS repo can be adopted
  (system.toml os_repo outside <group>/core), alta-os-check reads the older list-layout MANIFEST and checks the host,
  anchored secret patterns. Workflows seed pin unchanged (v0.2.1).

## v1.2.0 (2026-11-30, Engine v0.2.1)

- Pins Engine v0.2.1 (`e42cde29df8d2d1278dd58a804603cc6374734c0`) by default: no SHA to copy any more.
  Its owner template pins `alta-system/workflows` v0.2.1 (briefing, remarkable, ipad, sunrise, dji-ingest,
  people-digest ready).
- `ALTA_WITH` names workflows of `alta-system/workflows` (not shipped in the Engine); guide and README say so.
- Claude Code step: the answer check wants the word OK (an expired-token error no longer counts).
- known-issues G5: postgresql@N (the major pgvector builds for, @18 today).

## Before v1.2.0 (to 2026-11-29)

- Pinned client install (`ALTA_ENGINE_SHA`, `ALTA_WITH`), first-client pilot guide, Claude Code step that never
  blocks, native Homebrew Postgres for gbrain (Supabase/Docker opt-in).
