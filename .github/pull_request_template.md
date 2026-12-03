## What and why

<!-- One topic per pull request. Link the issue if there is one. -->

## How it was tested

- [ ] `python3.13 scripts/install/alta-bootstrap selftest`
- [ ] `python3.13 -m unittest discover -s views/galaxy/tests`
- [ ] `bash install/tests/flow.sh && bash install/tests/engine-pin.sh && bash install/tests/pipe-safe.sh && python3 tests/test_bootstrap_machine.py`
- [ ] Other:

## Checklist

- [ ] No personal data or secrets (`gitleaks dir .` is clean)
- [ ] Installer steps stay re-runnable and pipe-safe (if `install.sh` changed)
- [ ] Docs updated if behaviour changed
