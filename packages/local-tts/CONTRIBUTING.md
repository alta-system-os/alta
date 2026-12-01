# Contributing

- Open an issue or a pull request on GitHub (`alta-system-os/alta`, directory `packages/local-tts`).
- Keep the package standalone: no dependency on a specific assistant platform, no hard-coded user paths. New settings
  are environment variables with a matching key in the config file and a line in `config/config.json.example`.
- Run `zsh tests/selftest.sh` before pushing; it must stay offline (stub server on 127.0.0.1, temp HOME). Also run `bash -n`/`zsh -n` and shellcheck.
- One topic per pull request, English everywhere, a CHANGELOG line under an "Unreleased" heading.
- Never commit audio, reference voices, model files or credentials.
