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

> Alpha. It works on our Macs; expect rough edges on yours, and tell us (see Support).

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
bash install/tests/onboarding.sh && bash install/tests/answers.sh
node install/tests/journey-browser.cjs   # the onboarding film, headless Chrome
```

## Releases

`install.sh` pins an exact commit of this repository (`ENGINE_SHA_RELEASE`). A release is two commits: the change,
then the pin bump to that change (`bash install/tests/engine-pin.sh`), tagged `vX.Y.Z`.
