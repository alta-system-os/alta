# Changelog

Releases of `alta-system/workflows`: annotated tags `vMAJOR.MINOR.PATCH` on `main`. An owner core pins one in its
`alta.lock`; the Alta Engine's owner template carries the seed pin for a new owner.

## Unreleased

- local-voice 0.1.0 (ready, Apple silicon): the Daemon's own voice, generated locally with Qwen3-TTS through
  mlx-audio 0.6.9 (models pinned to their Hugging Face commit, SOURCE.md). Three ways to make it: a preset, a voice
  described in words, or a clone of a recording the owner may use; every line is then spoken in that voice. A server
  on 127.0.0.1:8797 (LaunchAgent, offline; local-tts's default 8791 is often taken) feeds packages/local-tts, so the brief podcast uses the same voice.
  First voice at install: the preset ryan in the owner's language. Archive, never delete. Selftest offline.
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
