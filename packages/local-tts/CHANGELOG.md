# Changelog

All notable changes to this package. Versions follow semver; releases are git tags `v<version>`.

## 0.2.0 - 2026-11-29
Package release: the repo moves from `alta-system/tools/local-tts` to `alta-system/packages/local-tts` and becomes
standalone.
- Breaking: the voice settings no longer come from a hard-coded assistant config file. They come from flags, then
  `LOCAL_TTS_BASE_URL`, `LOCAL_TTS_MODEL`, `LOCAL_TTS_REF_AUDIO`, `LOCAL_TTS_REF_TEXT`, `LOCAL_TTS_LANG`, then the
  voice block of `$LOCAL_TTS_CONFIG` (default `${XDG_CONFIG_HOME:-~/.config}/local-tts/config.json`).
  Migration: to keep reading a block nested in another JSON file, set `LOCAL_TTS_CONFIG=<that file>` and
  `LOCAL_TTS_CONFIG_KEY=<dot path of the block>` (for example `tts.providers.openai`).
- The link dir is `--link-dir`, `LOCAL_TTS_LINK_DIR` or `~/.local/bin`; archives follow `XDG_DATA_HOME`.
- Packaging: Homebrew formula (`Formula/local-tts.rb`, HEAD), GitLab CI (lint + selftest), CONTRIBUTING, config
  example.
- Licence: Apache-2.0 (`LICENSE`, `NOTICE`), Copyright 2026 Alta System.

## 0.1.0 - 2026-11-25
- First release, extracted as a standalone repo.
