<div align="center">

<a href="docs/media/alta-trailer.mp4"><img src="docs/media/hero.gif" alt="Alta System OS trailer: every AI you've used forgets you. This one doesn't." width="800"></a>

# Alta System OS

**Your AI, alive on your own machine. It remembers you, works while you sleep, and asks before anything leaves.**

An open-source, local-first personal AI: one agent you name (your **Daemon**) with a long-term memory,
and four agents around it that build, run, review and protect your system.

[![License: MIT](https://img.shields.io/badge/license-MIT-F3D7A6)](LICENSE)
![macOS](https://img.shields.io/badge/macOS-Apple%20silicon-111)
![Linux](https://img.shields.io/badge/Linux-systemd-111)
![Windows](https://img.shields.io/badge/Windows-WSL2-111)
![Local-first](https://img.shields.io/badge/local--first-yes-7CC58A)
[![Status: alpha](https://img.shields.io/badge/status-alpha-E0705A)](#support)

[**Watch the 3-minute trailer**](docs/media/alta-trailer.mp4) · [**Install**](#install-in-one-line) · [**Website**](https://os.altasystem.ai) · [**How it works**](#how-it-works)

</div>

```sh
curl -fsSL https://os.altasystem.ai/install | bash
```

---

## Every AI you've used forgets you. This one doesn't.

Chat assistants start from zero every time, live on someone else's server, and can't do anything while you're away.
Alta System is the opposite: a digital mind that runs **on your Mac or PC**, keeps **everything you give it** with its
source, sorts its memory **every night**, and acts for you, with **your yes** required before anything goes out.

- 🧠 **It remembers.** Notes, voice memos, documents, mail: filed with their source in a local brain (Postgres + pgvector). Nothing is lost, nothing is invented.
- 🌙 **It works while you sleep.** A nightly pass decides what becomes lasting memory. Backups, briefs, cleanups and repairs run on a schedule.
- ✋ **Nothing leaves without your yes.** Drafts wait in Telegram or the Alta app until you approve them. The Guardian agent watches secrets, budgets and what new code may do.
- 🔒 **Private by default.** Pick a fully local model (Ollama) and not even your prompts leave the machine. Or use your Claude or ChatGPT subscription, your choice, switchable any time.
- 🛠️ **It grows with you.** Ask the same thing three times and the Architect offers to build a tool for it. The Reviewer checks every change before it lands.
- 🆓 **Open source, MIT.** No account with us, no cloud of ours. Built on [OpenClaw](https://github.com/openclaw/openclaw) and [gbrain](https://github.com/garrytan/gbrain).

## A day with Alta

<img src="docs/media/film-maya.jpg" alt="Onboarding film: a follow-up drafted in Telegram, sent only after a yes" width="100%">

Maya runs a small studio on her own. Here is what her Daemon does, as shown in the onboarding film:

| When | What happens |
|---|---|
| **07:00** | Her morning brief is waiting: today's meetings, mail that needs her, tasks due. |
| **09:00** | She jotted "follow up the Dupont quote". A draft appears in Telegram. It only goes out after her **yes**. |
| **14:00** | She asks for an invoice-sorting tool. The **Architect** builds it, the **Reviewer** checks it. |
| **22:00** | The evening brief closes her day. |
| **03:00** | The **Operator** repairs a known failing task within its approved runbook, the **Guardian**'s backup runs, and the **Daemon** consolidates the day into memory. Maya sleeps. |

These are illustrations of what you can set up, not promises: you choose which connections and automations to turn on.

## See it

<img src="docs/media/app-home.jpg" alt="The Alta app: your Daemon at the centre, four agents on one orbit, a chat and your next steps" width="100%">

**Alta**, the app: your team, a chat with each agent, and your next steps. Click a light to talk to it.

<table>
<tr>
<td width="33%"><img src="docs/media/galaxy.jpg" alt="Galaxy: the system map with modules as planets and automations as pulsars"></td>
<td width="33%"><img src="docs/media/body.jpg" alt="Body: the Daemon and the four forces, with an imbalance gauge"></td>
<td width="33%"><img src="docs/media/cycles.jpg" alt="Cycles: a 24-hour dial of automations and numbered system versions"></td>
</tr>
<tr>
<td><b>Galaxy.</b> Every module is a planet, every automation a pulsar beating at its own rhythm. Orphans (running, attached to nothing) are flagged with a fix to approve.</td>
<td><b>Body.</b> Your Daemon at the centre, four forces around it. An imbalance ring shows how far the system has drifted. The aim isn't zero, it's calm.</td>
<td><b>Cycles.</b> Every task at its hour on a 24-hour dial. Each cleanup closes a numbered version and carries at most seven seeds into the next.</td>
</tr>
</table>

## Install in one line

**macOS** (Apple silicon) and **Linux** (Debian, Ubuntu or Fedora, with systemd). In a terminal, as your normal
user, not with sudo:

```sh
curl -fsSL https://os.altasystem.ai/install | bash
```

**Windows 10 22H2 or 11.** In PowerShell, as your normal user:

```powershell
irm https://os.altasystem.ai/install.ps1 | iex
```

It turns on WSL2 (one administrator prompt, and a restart if Windows asks; the install resumes by itself), sets up
Ubuntu with systemd, keeps it running, then runs the command above inside it.

**What happens next.** The installer prepares the machine, installs OpenClaw, sets up the model you choose, fetches
this repository at a pinned release into `~/alta_system/alta-system/os`, then wakes your Daemon and the four agents.
An **Alta** window opens right away: watch the short film, name your Daemon and answer a few questions while the
downloads run. Then your Daemon takes over in chat, without asking again.

Plan 30 to 60 minutes, mostly downloads; you are needed at the start for the password and sign-ins.

> **Alpha.** It works on our machines; expect rough edges on yours, and [tell us](https://github.com/alta-system-os/alta/issues).

### What you need

| | |
|---|---|
| Machine | A Mac with Apple silicon (M1 or later, recent macOS), a Linux machine with systemd (Debian, Ubuntu or Fedora), or Windows 10 22H2 / 11 with WSL2. Intel Macs are not supported. |
| Account | An administrator account and its password (asked once, never stored). |
| Disk | About 20 GB free. |
| Memory | 16 GB or more for a local model; 8 GB is enough with Claude or Codex. |
| A model | One of the choices below. No Claude account is required. |
| Telegram | Optional, to talk to your Daemon from your phone. Your Daemon sets it up with you after the install. |

### Choose your model

Your Daemon thinks with one model. The install asks which one, or set `ALTA_MODEL` first:
`curl -fsSL https://os.altasystem.ai/install | ALTA_MODEL=local bash`.

| Choice | What it is | Where your words go |
|---|---|---|
| `local` | An open model on your machine with [Ollama](https://ollama.com), sized to your memory (Qwen3 4B, 8B or 14B; override with `ALTA_LOCAL_MODEL`). Free, slower, fully private. | Nowhere. Everything stays on your machine. |
| `claude` | Your Claude Pro or Max subscription, through Claude Code (installed and signed in by the script). | Sent to Anthropic. |
| `codex` | Your ChatGPT subscription (Codex sign-in, in your browser). | Sent to OpenAI. |
| Your own GPU box | A DGX Spark or a PC with a GPU on your network running Ollama, vLLM or any OpenAI-compatible server. Pick `local`, then run `openclaw configure` and point it there (supported by OpenClaw; not yet tested by us). | Only to your machine. |

Whatever you choose, your memory, files, repos and secrets stay on your machine; with Claude or Codex, what you ask
(and the context the Daemon sends with it) goes to that provider. Switch any time: ask your Daemon, or run
`openclaw configure`.

## How it works

At the centre is your **Daemon**. Around it, four forces on one orbit, following the cycle of the five Chinese
elements: each one feeds the next, and each one keeps another in check.

| Agent | Element | Role |
|---|---|---|
| **Daemon** (centre) | Earth | Your memory and the one you talk to. Notes, recordings and documents are filed with their source. |
| **Architect** | Wood | Designs and builds tools, skills and workflows; offers one when you ask the same thing three times. |
| **Operator** | Fire | Runs your day (mail, calendar, tasks) and keeps what runs running; wakes when a pulse reports a problem. |
| **Reviewer** | Metal | Checks every change before it lands. |
| **Guardian** | Water | Backups, budgets, secrets, and what new code may do. Nothing goes out without your yes. |

- **Memory.** Captured material reaches the Daemon through a read-only reader. New items wait in short-term memory;
  a nightly pass decides what becomes lasting memory, always with its source. The brain is
  [gbrain](https://github.com/garrytan/gbrain) on a local Postgres with pgvector, with embeddings either local through
  Ollama (`--embeddings ollama`, nothing leaves the machine) or from a cloud provider whose key you set yourself
  (`--embeddings cloud`).
- **Modes.** The whole system runs in one of five modes that set how much work agents start, by day and by night:
  `build` (Wood), `launch` (Fire), `prod` (Earth, default), `debug` (Metal), `rest` (Water). Ask your Daemon to
  switch, or run `scripts/run/alta-mode set <mode>`.
- **Rhythms.** Maintenance on a fixed calendar. Every ~29.5 days the Daemon plans the cycle, checks it at a week,
  scores it at two weeks and proposes what to clean up at three; every quarter it proposes a mode, and once a year it
  reviews the charter. Nothing changes without your yes. The dates come from the Moon's phases and the seasons,
  computed locally ([docs/rhythms.md](docs/rhythms.md)).
- **Views.** Galaxy, Body and Cycles are local web views of your agents and their state (`views/galaxy/`).
- **Workflows.** Optional, pinned add-ons in `workflows/` (for example the morning brief `sunrise`).
- **Updates.** When a new release is out, the Architect prepares the update, the Reviewer checks it, and nothing
  changes until you approve it in chat. To update by hand, run the install command again.

## FAQ

**Is it free?** Yes. Alta System OS is MIT-licensed. With a local model it costs nothing to run; with Claude or
ChatGPT you use your own subscription.

**Does it work offline?** With the `local` model, yes: memory, thinking and automations all run on your machine.
Connections you add (mail, calendar, Telegram) need the network, of course.

**How is this different from ChatGPT or Claude memory?** Their memory lives on their servers and only works inside
their chat. Alta's memory is a database on your disk that you own, with the source of every fact, and the agents can
act on it (briefs, drafts, backups, tools) on a schedule, with your approval.

**Is it safe to let agents act for me?** Every outgoing action (a message, an email, a change to the system) waits for your explicit yes. The Guardian keeps secrets in your system's secret store and checks what new code may do;
the Reviewer checks every change before it lands.

**Can I use my own GPU server?** Yes, through any OpenAI-compatible endpoint (Ollama, vLLM). See
[Choose your model](#choose-your-model).

**Can I remove it?** Yes, cleanly. See [Uninstall](#uninstall); your data goes to the Trash, never deleted outright.

## Support

Questions, bugs, ideas: open an [issue](https://github.com/alta-system-os/alta/issues). Security reports: not in a
public issue, see [SECURITY.md](SECURITY.md).

If Alta is useful to you, a ⭐ helps others find it.

---

## Reference

<details>
<summary><b>What the installer does</b></summary>

Every step checks before acting, so a re-run skips what is already done. Log:
`~/Library/Logs/alta-system-install-<timestamp>.log` (Linux: `~/.local/state/alta/logs/`).

1. Preflight (OS, architecture, admin user), then keeps sudo alive for the run.
2. Installs command-line tools: `git gh uv gitleaks node python@3.13 sqlite jq ripgrep coreutils ollama restic
   ffmpeg whisper.cpp` (Homebrew on macOS; on Linux, from apt, dnf or Homebrew).
3. On macOS, installs apps: Tailscale, 1Password and its CLI, Google Chrome, Obsidian (skip with `SKIP_GUI_APPS=1`).
   Linux installs no desktop apps.
4. Asks which model your Daemon thinks with (see [Choose your model](#choose-your-model)). With a local model it
   starts Ollama and downloads the model in the background; with Claude it installs Claude Code and waits while you
   sign in to it in a second terminal window.
5. Installs OpenClaw (CLI, plus the app on macOS), runs its onboarding with that model, starts the Gateway (a
   LaunchAgent on macOS, a `systemd --user` unit on Linux) and makes one short live check.
6. Fetches this repository at the **pinned release commit** into `~/alta_system/alta-system/os` and verifies it.
7. Runs `scripts/install/alta-bootstrap plan` (changes nothing, shows what it will do), then asks before `apply`,
   which sets up your own OS repository, the Daemon, the four core agents, the brain and their schedules.
8. Meanwhile, from the start, opens **Alta**: the film, then your Daemon and the four agents introduce themselves and
   ask their few questions, then it becomes your dashboard.

It does not sign you in to Tailscale or 1Password and does not turn on FileVault: it lists what applies at the end.
Useful overrides (see the header of `install.sh`): `SKIP_GUI_APPS=1`, `SKIP_OPENCLAW_APP=1`, `SKIP_OPENCLAW_SETUP=1`,
`SKIP_BOOTSTRAP=1`, `ALTA_NO_WELCOME=1`, `ALTA_COMPUTER_NAME="My Mac"`.

</details>

<details>
<summary><b>Onboarding</b></summary>

The onboarding happens in **Alta**, while the install runs: your Daemon asks your name, language, time zone and where
your memory lives, then each agent asks what it should take on first. Those answers reach the installer, so the
terminal does not ask them again, and the Daemon's first conversation starts from them
(`install/onboarding/BOOTSTRAP.md`): it never re-asks what you already answered. See
[install/onboarding](install/onboarding/README.md) for the browser fallback and privacy details.

After the install, Alta is your dashboard: your team, a chat with each agent, and your next steps (connect Claude,
Gmail and Calendar, backups...). Open it again any time from Applications, Spotlight (type Alta) or Launchpad.

The owner settings can also be given as a file, without a terminal:

```sh
python3.13 ~/alta_system/alta-system/os/scripts/install/alta-bootstrap plan --answers answers.json
```

`answers.json` holds only non-secret keys (`slug`, `display_name`, `language`, `timezone`, `default_model`,
`channel`, `embeddings`, ...). Keys that look like secrets are refused. Run `alta-bootstrap --help` for the full list.

</details>

<details id="uninstall">
<summary><b>Uninstall</b></summary>

On macOS:

```sh
bash ~/alta_system/alta-system/os/uninstall.sh --dry-run    # see what it would do
bash ~/alta_system/alta-system/os/uninstall.sh
```

It stops and removes the Alta background services, the OpenClaw Gateway service, `~/.config/alta` and the PATH block
in `~/.zprofile`. It then asks, one by one, before moving your Alta folder (memory, agents, repos), OpenClaw's state,
the OpenClaw app and the local models to the Trash (nothing is deleted outright). `--yes` keeps all your data; `--all`
moves everything to the Trash after one confirmation. Homebrew, Claude Code, Codex, Tailscale, 1Password and your
Keychain are never touched: the script lists how to remove them yourself.

On Windows, `uninstall.ps1` removes what `install.ps1` added on the Windows side; it deletes the Ubuntu distribution
only if you confirm. `uninstall.sh` is macOS-only for now.

</details>

<details>
<summary><b>Repository layout</b></summary>

- `install.sh`, `install.ps1`: the installers behind the one-line commands. `install/`: onboarding, installer tests,
  changelog.
- `agents/`: the four core agents (identity, rules, automations).
- `tools/daemon-memory/`: the Daemon's memory hands.
- `scripts/`: `install/` (`alta-bootstrap`), `run/` (modes, events, dispatch), `checks/`, `sync/`, `backup/`,
  `collect/`, `brain/`. `lib/`: shared libraries.
- `templates/`: what is rendered into your own OS repository. `views/`: Galaxy, Body, Cycles and the system map.
- `workflows/` and `packages/`: optional add-ons, pinned (including the standalone
  [local-tts package](packages/local-tts/README.md)). `launchagents/`: macOS schedules.
- `docs/`: [engine reference](docs/engine-reference.md), [known issues](docs/known-issues.md),
  [rhythms](docs/rhythms.md), [release checklist](docs/RELEASE-CHECKLIST.md).

</details>

<details>
<summary><b>Tests and releases</b></summary>

```sh
python3.13 scripts/install/alta-bootstrap selftest
python3.13 -m unittest discover -s views/galaxy/tests
python3.13 -m unittest discover -s tests -p 'test_alta_rhythm.py'
bash install/tests/flow.sh && bash install/tests/engine-pin.sh && bash install/tests/pipe-safe.sh && python3 tests/test_bootstrap_machine.py
bash install/tests/onboarding.sh && bash install/tests/answers.sh
node install/tests/journey-browser.cjs   # the onboarding film, headless Chrome
```

`install.sh` pins an exact commit of this repository (`ENGINE_SHA_RELEASE`). A release is two commits: the change,
then the pin bump to that change (`bash install/tests/engine-pin.sh`), tagged `vX.Y.Z`.

</details>

## Contributing

Issues and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) and the
[Code of Conduct](CODE_OF_CONDUCT.md). Please report vulnerabilities privately, see [SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE) © 2026 Alta System
