# Contributing

- Open an issue or a merge request on GitLab (`alta-system/packages/remarkable`).
- Keep the package standalone: no dependency on a specific assistant platform, no fixed user paths. New settings are
  a config key (documented in `config/config.json.example` and the README) or an `RM_*` environment variable.
- `rm-send.py` is the guarded sender: never add `--force`, folder creation or an environment override of its config,
  ledger or rmapi path.
- Run `zsh tests/selftest.sh` before pushing; it must stay offline (fake rmapi, temp HOME, no tablet). CI runs the same
  selftest plus `py_compile` and `zsh -n`.
- One topic per merge request, English everywhere, a CHANGELOG line under an "Unreleased" heading.
- Never commit documents, notebooks, backups, configs or credentials.
