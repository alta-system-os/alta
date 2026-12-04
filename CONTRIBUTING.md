# Contributing to Alta System OS

Thanks for helping. Alta System OS is young; small, focused changes land fastest.

## Before you start

- For anything bigger than a fix, open an issue first so we can agree on the approach.
- Security problems: do not open an issue, see [SECURITY.md](SECURITY.md).

## Making a change

1. Fork, then branch from `main`.
2. Keep the change focused: one topic per pull request.
3. Run the tests (they use a temporary `HOME` and fake CLIs, nothing touches your live system):

   ```sh
   python3.13 scripts/install/alta-bootstrap selftest
   python3.13 -m unittest discover -s views/galaxy/tests
   python3.13 -m unittest discover -s tests -p 'test_alta_rhythm.py'
   python3 tests/test_template_commands.py
   /usr/bin/python3 tests/test_python_floor.py
   bash install/tests/flow.sh && bash install/tests/engine-pin.sh && bash install/tests/pipe-safe.sh && python3 tests/test_bootstrap_machine.py
   python3 install/tests/telegram-async.py && bash install/tests/flow.sh && bash install/tests/engine-pin.sh && bash install/tests/pipe-safe.sh && python3 tests/test_bootstrap_machine.py
   ```

4. Run a secrets scan before you push: `gitleaks dir .`
5. Open a pull request with the template filled in.

## Ground rules

- **No personal data.** No real names, emails, home paths (`/Users/<you>`), host names, chat ids or tokens in code,
  tests or docs. Use placeholders such as `/Users/x`, `-1001234567` or `example.invalid`.
  `scripts/checks/alta-package-ready` checks for these.
- **Never print or commit a secret.** Secrets live in the macOS Keychain or OpenClaw's secret store.
- **Installer changes stay re-runnable** (each step checks before acting) and safe when piped (`curl ... | bash`):
  run `install/tests/pipe-safe.sh`.
- **Releases** are cut by maintainers: change commit, then pin bump in `install.sh` (`ENGINE_SHA_RELEASE`), tag `vX.Y.Z`.
- Write user-facing text in plain English, short sentences.

## License

By contributing you agree that your contribution is licensed under the [MIT License](LICENSE).
