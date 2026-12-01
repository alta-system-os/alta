# Alta System OS

Your AI, alive on your Mac. Alta System OS is a local-first AI system: a **Daemon** at the centre that remembers what
you give it, and four **core agents** around it that build, run, review and protect your system. It runs on
[OpenClaw](https://github.com/openclaw/openclaw) and Claude Code on your own Mac. Your data and your repositories stay
on your machine.

```sh
curl -fsSL https://os.altasystem.ai/install | bash
```

Run it in Terminal as your admin user, **not** with `sudo`.

> Status: pre-release (v0.4.0). The one-line command works once this repository is public; see
> [docs/RELEASE-CHECKLIST.md](docs/RELEASE-CHECKLIST.md).

## What you get

| Agent | Element | Role |
|---|---|---|
| **Daemon** (centre) | Earth | your memory and the one you talk to: notes, recordings and documents are filed with their source, nothing is lost |
| **Architect** | Wood | designs and builds tools, skills and workflows; offers one when you ask the same thing three times |
| **Operator** | Fire | keeps what runs running; wakes when a pulse reports a problem |
| **Reviewer** | Metal | checks every change before it lands |
| **Guardian** | Water | backups, budgets, secrets and what new code may do |

- **Memory.** Captured material reaches the Daemon through a read-only reader. New items wait in short-term memory;
  a nightly pass decides what becomes a lasting memory, always with its source. The brain is
  [gbrain](https://github.com/garrytan/gbrain) on a local Postgres with pgvector, with embeddings either local through Ollama
  (`--embeddings ollama`, nothing leaves the Mac) or from a cloud provider whose key you set yourself
  (`--embeddings cloud`).
- **Modes.** The whole system runs in one of five modes that set how much work agents start, by day and by night:
  `build` (Wood), `launch` (Fire), `prod` (Earth, default), `debug` (Metal), `rest` (Water). Ask your Daemon to switch,
  or run `scripts/run/alta-mode set <mode>`.
- **The galaxy.** A local web view of your agents and their state (`views/galaxy/`).
- **Workflows.** Optional, pinned add-ons shipped in `workflows/` (for example the morning brief `sunrise`).

## Requirements

Checked by `install.sh` before it changes anything:

- macOS on **Apple silicon** (`arm64`). Intel Macs are refused.
- An **administrator** account; the Mac password is asked once (sudo stays valid for the run, it is never stored).

Also needed:

- A Claude subscription for Claude Code (you sign in once), or another model provider you set up in OpenClaw.
- A fast connection and roughly 20 GB free disk (estimate: Homebrew, apps and local models).

## What the installer does

Every step checks before acting, so a re-run skips what is already done. Log:
`~/Library/Logs/alta-system-install-<timestamp>.log`.

1. Preflight (macOS, Apple silicon, admin user), then keeps sudo alive for the run.
2. Installs Homebrew and command-line tools: `git gh uv gitleaks node python@3.13 sqlite jq ripgrep coreutils ollama
   restic ffmpeg whisper.cpp`.
3. Installs apps: Tailscale, 1Password and its CLI, Google Chrome, Obsidian (skip with `SKIP_GUI_APPS=1`).
4. Installs Claude Code and waits while you sign in to it in a second Terminal window.
5. Installs OpenClaw (CLI and macOS app), runs its onboarding with your model provider, starts the Gateway and makes
   one short live check (a single paid model call, about 0.1 USD).
6. Fetches this repository at the **pinned release commit** into `~/alta_system/alta-system/engine` and verifies it.
7. Runs `scripts/install/alta-bootstrap plan` (changes nothing, shows what it will do), then asks before `apply`, which
   sets up your own OS repository on this Mac, the Daemon, the four core agents, the brain and their schedules.
8. Hands the last questions to your Daemon (in chat) and opens the galaxy welcome tour in your browser.

It does not sign you in to GitHub, Tailscale or 1Password and does not turn on FileVault: it lists those at the end.
Telegram is optional and set up afterwards with your Daemon. Useful overrides (see the header of `install.sh`):
`SKIP_GUI_APPS=1`, `SKIP_OPENCLAW_APP=1`, `SKIP_OPENCLAW_SETUP=1`, `SKIP_BOOTSTRAP=1`, `ALTA_NO_WELCOME=1`,
`ALTA_COMPUTER_NAME="My Mac"`.

## Onboarding

After the install, your Daemon asks a few settings in chat (its name, your language and time zone, backup, Telegram,
priorities), one at a time, from `install/onboarding/BOOTSTRAP.md`.

The owner settings can also be given as a file, without a terminal:

```sh
python3.13 ~/alta_system/alta-system/engine/scripts/install/alta-bootstrap plan --answers answers.json
```

`answers.json` holds only non-secret keys (`slug`, `display_name`, `language`, `timezone`, `default_model`, `channel`,
`embeddings`, ...). Keys that look like secrets are refused. Run `alta-bootstrap --help` for the full list.

## Uninstall

There is no uninstall script yet. To remove Alta System OS by hand:

1. Unload and delete its LaunchAgents: `~/Library/LaunchAgents/ai.altasystem.*.plist`
   (`launchctl bootout gui/$(id -u) <plist>` for each).
2. Delete the checkout `~/alta_system/alta-system/engine` and, if you no longer want them, your own OS repository
   under `~/alta_system/` and the brain database.
3. Optionally remove OpenClaw, Claude Code and the Homebrew packages listed above.

Back up `~/alta_system/` first: it holds your own data.

## Repository layout

- `install.sh`: the installer behind the one-line command. `install/`: onboarding, installer tests, changelog.
- `agents/`: the four core agents (identity, rules, automations).
- `tools/daemon-memory/`: the Daemon's memory hands.
- `scripts/`: `install/` (`alta-bootstrap`), `run/` (modes, events, dispatch), `checks/`, `sync/`, `backup/`,
  `collect/`, `brain/`. `lib/`: shared libraries.
- `templates/`: what is rendered into your own OS repository. `views/`: the galaxy and the system map.
- `workflows/` and `packages/`: optional add-ons, pinned. `launchagents/`: macOS schedules.
- `docs/`: [engine reference](docs/engine-reference.md), [known issues](docs/known-issues.md),
  [release checklist](docs/RELEASE-CHECKLIST.md).

## Tests

```sh
python3.13 scripts/install/alta-bootstrap selftest
python3.13 -m unittest discover -s views/galaxy/tests
bash install/tests/flow.sh && bash install/tests/engine-pin.sh && bash install/tests/pipe-safe.sh
```

The selftests use a temporary `HOME` and fake CLIs: no network, nothing written to your live system.

## Releases

`install.sh` pins an exact commit of this repository (`ENGINE_SHA_RELEASE`). A release is two commits: the change,
then the pin bump to that change (`bash install/tests/engine-pin.sh`), tagged `vX.Y.Z` on the change.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) and the [Code of Conduct](CODE_OF_CONDUCT.md).

## Security

Please do not open a public issue for a vulnerability. See [SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE) © 2026 Alta System
