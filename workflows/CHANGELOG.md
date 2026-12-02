# Changelog

Releases of `alta-system/workflows`: annotated tags `vMAJOR.MINOR.PATCH` on `main`. An owner core pins one in its
`alta.lock`; the Alta Engine's owner template carries the seed pin for a new owner.

## Unreleased

- rhythms 0.1.0 (ready, needs an Engine with `alta-rhythm`): the skills of the maintenance checkpoints, run by the
  Engine's automation "Daemon · rhythm": the compass `rhythms` (ground rules, cards, notes) and `rhythm-planning`,
  `rhythm-checkin`, `rhythm-scorecard`, `rhythm-cleanup`, `rhythm-quarterly`, `rhythm-charter`. Each proposes, never
  acts. Install copies them (archive, never delete) and renders the pages; check and selftest offline.

## v0.2.1 (2026-11-30)

- briefing: status ready (it needs Engine >= v0.2.0, whose alta-hook resolves workflow hook points);
  `alta-bootstrap --with briefing` no longer refuses it.
- This changelog.

## v0.2.0 (2026-11-30)

- Selftests export ALTA_WORKFLOWS to the checkout under test (workflow hook points).

## v0.1.0 (2026-11-29)

First release: sunrise, ipad, remarkable, dji-ingest ready; briefing draft (INTERFACE.md v1).
