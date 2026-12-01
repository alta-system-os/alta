# Changelog

`alta-system/install`: the public installer. Each release pins one Alta Engine commit (`ENGINE_SHA_RELEASE` in
`install.sh`); `ALTA_ENGINE_SHA` overrides it.

## v1.2.1 (2026-11-30, Engine v0.2.2)

- Pins Engine v0.2.2 (`9cf26e4c60dd5ef7d9e693dadaa4b37dd6236333`): an existing OS repo can be adopted
  (system.toml os_repo outside <group>/core), alta-os-check reads the older list-layout MANIFEST and checks the host,
  anchored secret patterns. Workflows seed pin unchanged (v0.2.1).

## v1.2.0 (2026-11-30, Engine v0.2.1)

- Pins Engine v0.2.1 (`e42cde29df8d2d1278dd58a804603cc6374734c0`) by default: no SHA to copy any more.
  Its owner template pins `alta-system/workflows` v0.2.1 (briefing, remarkable, ipad, sunrise, dji-ingest,
  people-digest, cymatics-content all ready).
- `ALTA_WITH` names workflows of `alta-system/workflows` (not shipped in the Engine); guide and README say so.
- Claude Code step: the answer check wants the word OK (an expired-token error no longer counts).
- known-issues G5: postgresql@N (the major pgvector builds for, @18 today).

## Before v1.2.0 (to 2026-11-29)

- Pinned client install (`ALTA_ENGINE_SHA`, `ALTA_WITH`), first-client pilot guide, Claude Code step that never
  blocks, native Homebrew Postgres for gbrain (Supabase/Docker opt-in).
