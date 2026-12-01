# Alta System OS

Your AI, alive on your Mac. A Daemon that remembers everything you give it, and four core agents around it that
build, run, review and protect your system. Local-first: your data and your repos stay on your machine.

```sh
curl -fsSL https://os.altasystem.ai/install | bash
```

Run it as your admin user in Terminal (not with sudo). It prepares the Mac, installs OpenClaw and Claude Code (you sign
in once), fetches this repository at the pinned release into `~/alta_system/alta-system/engine`, sets up the Daemon
and the core agents. A local Alta window opens at the start: tour your galaxy and answer a few preferences while
downloads and sign-ins run. Your Daemon takes over in chat, without asking again. See [onboarding](install/onboarding/README.md)
for the browser fallback and privacy details.

## The galaxy

| Agent | Element | Function |
|---|---|---|
| Daemon (centre) | Earth | your memory and the one you talk to: every note, recording and document is filed, nothing is lost |
| Architect | Wood | designs and builds tools and workflows; offers one when you ask the same thing three times |
| Operator | Fire | keeps what runs running; wakes when a pulse reports a problem |
| Reviewer | Metal | checks every change before it lands |
| Guardian | Water | backups, budgets, secrets, safety |

## Layout

- `install.sh`: the installer behind the one-line command. `install/`: onboarding, installer tests, changelog.
- `agents/`: the core agents. `tools/daemon-memory/`: the Daemon's memory hands.
- `scripts/`: install (`alta-bootstrap`), run, checks, sync, backup, collect, brain. `lib/`: shared libraries.
- `templates/`: what gets rendered into your own OS repo. `views/`: the galaxy and the system map.
- `docs/`: reference ([engine reference](docs/engine-reference.md), [known issues](docs/known-issues.md)).

## Local speech synthesis

The standalone [local-tts package](packages/local-tts/README.md) ships in this repository.
No private repository is required. Install from `packages/local-tts/scripts/install.sh`;
provide your own local TTS server and optional reference voice (neither is bundled).
Owner configuration remains under `~/.config/local-tts/config.json`, managed by `package-config`.

## Tests

```sh
python3.13 scripts/install/alta-bootstrap selftest
python3.13 -m unittest discover -s views/galaxy/tests
bash install/tests/flow.sh && bash install/tests/engine-pin.sh && bash install/tests/pipe-safe.sh
bash install/tests/onboarding.sh
```

## Releases

`install.sh` pins an exact commit of this repository (`ENGINE_SHA_RELEASE`). A release is two commits: the change,
then the pin bump to that change (`bash install/tests/engine-pin.sh`), tagged `vX.Y.Z`.
