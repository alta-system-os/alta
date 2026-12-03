# Alta System OS

Your AI, alive on your Mac. A Daemon that remembers everything you give it, and four core agents around it that
build, run, review and protect your system.

Local-first: your memory, your files, your repos and your secrets always stay on your Mac. How private the thinking is
depends on the model you pick:

- **Fully local** with a local model (Ollama): nothing leaves your Mac, not even your prompts.
- **Hybrid** with Claude or GPT (Codex): your data stays on your Mac, but the words the Daemon thinks with in each
  conversation are sent to Anthropic or OpenAI to get an answer.

You can switch at any time ([Choose your model](#choose-your-model)).

```sh
curl -fsSL https://os.altasystem.ai/install | bash
```

Run it as your admin user in Terminal (not with sudo). It prepares the Mac, installs OpenClaw, sets up the model you
choose, fetches this repository at the pinned release into `~/alta_system/alta-system/engine`, then sets up the Daemon
and the core agents. A local Alta window opens at the start: tour your galaxy and answer a few preferences while
downloads and sign-ins run. Your Daemon takes over in chat, without asking again. See [onboarding](install/onboarding/README.md)
for the browser fallback and privacy details.

**Windows 10 22H2 or 11:** run this in PowerShell, as your normal user. It turns on WSL2 (one administrator prompt,
and a restart if Windows asks; the install resumes by itself), sets up Ubuntu with systemd, keeps it running, then runs
the command above inside it. The Alta window opens in your Windows browser.

```powershell
irm https://os.altasystem.ai/install.ps1 | iex
```

`uninstall.ps1` removes what it adds on the Windows side; it deletes the Ubuntu distribution only if you confirm.

> Alpha. It works on our Macs; expect rough edges on yours, and tell us (see Support).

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
- **Rhythms.** Maintenance on a fixed calendar. Every ~29.5 days the Daemon plans the cycle, checks it at a week,
  scores it with numbers at two weeks and proposes what to clean up at three; every quarter it proposes a mode, and
  once a year it reviews the charter. Each checkpoint writes a note and proposes cards, and nothing changes without
  your yes. The dates come from the Moon's phases and the seasons, computed on the Mac (`scripts/run/alta-rhythm`,
  workflow `rhythms`, [docs/rhythms.md](docs/rhythms.md)); the live clock and an explainer sit next to the galaxy.
- **The galaxy.** A local web view of your agents and their state (`views/galaxy/`).
- **Workflows.** Optional, pinned add-ons shipped in `workflows/` (for example the morning brief `sunrise`).

## What you need

| | |
|---|---|
| Mac | Apple silicon (M1 or later), a recent macOS. Intel Macs are not supported. |
| Account | An administrator account on the Mac, and its password (asked once; never stored). |
| Disk, time | About 20 GB free. Plan 30 to 60 minutes, mostly downloads; you are needed at the start for the password and sign-ins. |
| Memory | 16 GB or more for a local model; 8 GB is enough with Claude or Codex. |
| A model | One of the three below. No Claude account is required. |
| Telegram | Optional, to talk to your Daemon from your phone. Your Daemon sets it up with you after the install. |

## Choose your model

Your Daemon thinks with one model. The install asks which one (in the Alta window or in Terminal), or set
`ALTA_MODEL` before running it: `curl -fsSL https://os.altasystem.ai/install | ALTA_MODEL=local bash`.

| Choice | What it is | Where your words go |
|---|---|---|
| `local` | An open model running on your Mac with [Ollama](https://ollama.com) (sized to your memory: Qwen3 4B, 8B or 14B; override with `ALTA_LOCAL_MODEL`). Free, slower, fully private. | Nowhere. Everything stays on your Mac. |
| `claude` | Your Claude Pro or Max subscription, through Claude Code (installed and signed in by the script). | Sent to Anthropic. |
| `codex` | Your ChatGPT subscription (Codex sign-in, in your browser). | Sent to OpenAI. |
| Your own GPU machine | A DGX Spark or a PC with a GPU on your network, running Ollama, vLLM or any OpenAI-compatible server. Pick `local` at install, then run `openclaw configure` and point it at that machine (supported by OpenClaw; not yet tested by us). | Only to your machine. Nothing leaves your network. |
| Soon | Large models in sealed, encrypted hardware (TEE): cloud power, and nobody, us included, can read your data. | Encrypted end to end. |

Whatever you choose, your memory, your files, your repos and your secrets stay on your Mac; with Claude or Codex, what
you ask (and the context the Daemon sends with it) goes to that provider. You can change it any time: ask your
Daemon, or run `openclaw configure`.

## What the installer does

Every step checks before acting, so a re-run skips what is already done. Log:
`~/Library/Logs/alta-system-install-<timestamp>.log`.

1. Preflight (macOS, Apple silicon, admin user), then keeps sudo alive for the run.
2. Installs Homebrew and command-line tools: `git gh uv gitleaks node python@3.13 sqlite jq ripgrep coreutils ollama
   restic ffmpeg whisper.cpp`.
3. Installs apps: Tailscale, 1Password and its CLI, Google Chrome, Obsidian (skip with `SKIP_GUI_APPS=1`).
4. Asks which model your Daemon thinks with (see [Choose your model](#choose-your-model)). With a local model it
   starts Ollama and downloads the model in the background; with Claude it installs Claude Code and waits while you
   sign in to it in a second Terminal window.
5. Installs OpenClaw (CLI and macOS app), runs its onboarding with that model, starts the Gateway and makes one short
   live check.
6. Fetches this repository at the **pinned release commit** into `~/alta_system/alta-system/engine` and verifies it.
7. Runs `scripts/install/alta-bootstrap plan` (changes nothing, shows what it will do), then asks before `apply`, which
   sets up your own OS repository on this Mac, the Daemon, the four core agents, the brain and their schedules.
8. Meanwhile, from the start, opens **Alta** (the app, installed in Applications): the film, then your Daemon and the
   four agents introduce themselves and ask their few questions, then it becomes your dashboard.

It does not sign you in to Tailscale or 1Password and does not turn on FileVault: it lists what applies at the end.
Telegram is optional: set it up in Alta during the install, or later with your Daemon. Useful overrides (see the header of `install.sh`):
`SKIP_GUI_APPS=1`, `SKIP_OPENCLAW_APP=1`, `SKIP_OPENCLAW_SETUP=1`, `SKIP_BOOTSTRAP=1`, `ALTA_NO_WELCOME=1`,
`ALTA_COMPUTER_NAME="My Mac"`.

## Onboarding

The onboarding happens in **Alta**, while the install runs: your Daemon asks your name, language, time zone and where
your memory lives, then each agent asks what it should take on first. Those answers reach the installer, so the Terminal
does not ask them again, and the Daemon's first conversation starts from them (`install/onboarding/BOOTSTRAP.md`): it
never re-asks what you already answered.

After the install, Alta is your dashboard: your team, a chat with each agent, and your next steps (connect Claude,
Gmail and Calendar, backups...). Steps already done on this Mac are checked off by themselves; mark the others Done.
Open it again any time from Applications, Spotlight (type Alta) or Launchpad.

The owner settings can also be given as a file, without a terminal:

```sh
python3.13 ~/alta_system/alta-system/engine/scripts/install/alta-bootstrap plan --answers answers.json
```

`answers.json` holds only non-secret keys (`slug`, `display_name`, `language`, `timezone`, `default_model`, `channel`,
`embeddings`, ...). Keys that look like secrets are refused. Run `alta-bootstrap --help` for the full list.

## Updates

Alta updates itself, with your yes. When a new release is out, the Architect prepares the update, the Reviewer checks
it, and nothing changes until you approve it in chat. To update by hand, run the install command again: finished
steps are checked and skipped, and the new pinned release is applied.

## Uninstall

```sh
bash ~/alta_system/alta-system/engine/uninstall.sh --dry-run    # see what it would do
bash ~/alta_system/alta-system/engine/uninstall.sh
```

It stops and removes the Alta background services, the OpenClaw Gateway service, `~/.config/alta` and the PATH block
in `~/.zprofile`. It then asks, one by one, before moving your Alta folder (memory, agents, repos), OpenClaw's state,
the OpenClaw app and the local models to the Trash (nothing is deleted outright). `--yes` keeps all your data;
`--all` moves everything to the Trash after one confirmation. Homebrew, Claude Code, Codex, Tailscale, 1Password and
your Keychain are never touched: the script lists how to remove them yourself.

## Support

Questions, bugs, ideas: open an [issue](https://github.com/alta-system-os/alta/issues), or join us on Telegram and
Discord (links on [os.altasystem.ai](https://os.altasystem.ai)). Security reports: not in a public
issue, see [SECURITY.md](SECURITY.md).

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

## Local speech synthesis

The standalone [local-tts package](packages/local-tts/README.md) ships in this repository.
No private repository is required. Install from `packages/local-tts/scripts/install.sh`;
provide your own local TTS server and optional reference voice (neither is bundled).
Owner configuration remains under `~/.config/local-tts/config.json`, managed by `package-config`.

## Tests

```sh
python3.13 scripts/install/alta-bootstrap selftest
python3.13 -m unittest discover -s views/galaxy/tests
python3.13 -m unittest discover -s tests -p 'test_alta_rhythm.py'
bash install/tests/flow.sh && bash install/tests/engine-pin.sh && bash install/tests/pipe-safe.sh && python3 tests/test_bootstrap_machine.py
bash install/tests/onboarding.sh && bash install/tests/answers.sh
node install/tests/journey-browser.cjs   # the onboarding film, headless Chrome
```

## Releases

`install.sh` pins an exact commit of this repository (`ENGINE_SHA_RELEASE`). A release is two commits: the change,
then the pin bump to that change (`bash install/tests/engine-pin.sh`), tagged `vX.Y.Z`.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) and the [Code of Conduct](CODE_OF_CONDUCT.md).

## Security

Please do not open a public issue for a vulnerability. See [SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE) © 2026 Alta System
