# Changelog

All notable changes to this package. Versions follow semver; releases are git tags `v<version>`.

## 0.2.2 - 2026-11-30
- Fix (regression of 0.2.1): rmapi is looked up in the config's `rmapi` key, then on PATH, then in the XDG user bin
  dir (`$XDG_BIN_HOME`, default `~/.local/bin`, where rmapi's install puts it). 0.2.1 dropped the last step, so
  an rmapi there was not found under launchd/cron or any PATH without that dir.

## 0.2.1 - 2026-11-30
- rmapi is found through the config's optional `rmapi` key, else on PATH; no script assumes a fixed user bin
  directory any more. Set `rmapi` in the config when running from launchd or cron.
- `rm-new-notebook.py` and `rm-write-queue.py` load `rm-append-lines.py` from their own folder (the clone), not from
  the link directory.
- `scripts/check.sh`: a command that is not installed, or installed from another checkout, is a WARN with the setup
  command (was FAIL); a dangling link or a regular file in the way stays a FAIL.
- Selftest: no fixed user bin dir, `check.sh` on a fresh HOME, `install.sh` + `check.sh`, dangling link.
- Packaging and docs: Homebrew formula (`Formula/remarkable.rb`, HEAD), GitLab CI (lint + selftest), README
  sections (install, configuration, usage, tests, limits, third-party terms), CONTRIBUTING, this changelog.

## 0.2.0 - 2026-11-28
- Standalone. Config moved from a shared assistant config file to `~/.config/remarkable/config.json` (same keys, plus
  `data_dir`); `ALTA_RMC_PYTHON` renamed `RM_RMC_PYTHON`; backups and redraws under the data dir; `rm-redraw.py`
  default folder = the config's `default` alias; `rm-write-queue.py` reports to `--report-dir`/`RM_REPORT_DIR` only,
  in local time; the assistant skills moved out of the package.
- Licence: Apache-2.0 (`LICENSE`, `NOTICE`).

## 0.1.0 - 2026-11-28
- First release, extracted as a standalone repo.
