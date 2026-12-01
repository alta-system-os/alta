# Changelog

Releases of `alta-system/workflows`: annotated tags `vMAJOR.MINOR.PATCH` on `main`. An owner core pins one in its
`alta.lock`; the Alta Engine's owner template carries the seed pin for a new owner.

## v0.2.1 (2026-11-30)

- briefing: status ready (it needs Engine >= v0.2.0, whose alta-hook resolves workflow hook points);
  `alta-bootstrap --with briefing` no longer refuses it.
- This changelog.

## v0.2.0 (2026-11-30)

- people-digest (renamed from network-digest) and cymatics-content are ready.
- Package pins: remarkable v0.2.2 (59bf99e), cymatics v0.1.2 (757c936).
- Selftests export ALTA_WORKFLOWS to the checkout under test (workflow hook points).

## v0.1.0 (2026-11-29)

First release: sunrise, ipad, remarkable, dji-ingest ready; briefing draft (INTERFACE.md v1).
