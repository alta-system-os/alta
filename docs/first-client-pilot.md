# First client pilot: install Alta System on your own Mac

This guide is for a person who installs Alta System alone on a clean Mac. You use your own accounts and your own
OpenClaw Gateway. Nothing connects to another person's Mac, Gateway or files. Nobody needs remote access.

Every step is marked:

- **verified**: run or checked on a Mac and the result was seen. The note says where and how.
- **unverified**: written from the code or the docs and not yet run end to end on a clean Mac. Expect surprises there.
  If one goes wrong, use the Troubleshooting section and send the log to Alta System.

Alta System fills in the installer reference (`INSTALLER_REF`) before you start. The installer at that reference
already pins the approved Engine release (today Engine v0.2.2, commit
`9cf26e4c60dd5ef7d9e693dadaa4b37dd6236333`); Alta System gives you an Engine commit (`ENGINE_SHA`) only when you
must install a different one.

---

## 1. What you need before you start

| Item | Detail | Status |
| --- | --- | --- |
| Mac | Apple Silicon (M1 or later). The installer stops on an Intel Mac. | verified (install.sh preflight: `uname -m` must be `arm64`) |
| macOS | A recent macOS, kept up to date. The checks in this guide ran on macOS 27.2; the minimum version has not been tested. | unverified (minimum) |
| User | You are signed in as an **administrator** of the Mac and know its password. Do not use `sudo`: the script asks for the password once. | verified (install.sh preflight) |
| Disk and network | About 20 GB free and a fast connection. Homebrew, the apps and the two local AI models (about 5 GB) are downloaded. | unverified (estimate) |
| Time | Plan 1 to 2 hours, mostly downloads. You need to be there at the start (password, sign-ins) and for the questions near the end. | unverified (estimate) |
| Claude account | A Claude Pro or Max subscription. You use it for Claude Code and, in most cases, as OpenClaw's model provider. You can use an OpenAI account or an API key in OpenClaw instead. | verified on Alta's Mac (Claude subscription through Claude Code answers an OpenClaw turn) |
| GitLab account | Your own free account on gitlab.com. Alta System gives it **read-only** access to the private Engine project. See section 6. | unverified until your account has been added |
| Apple ID | Not needed by the installer: everything comes from Homebrew and GitHub, not the App Store. | unverified |
| Telegram | Optional. You can type `skip` at the Telegram step and add it later. For the pilot, skipping is the simplest choice. | verified (install.sh offers skip) |

---

## 2. Install

### Step 1. Open Terminal (verified)

Open **Terminal** (Applications > Utilities). Stay in this window until the end; a second window is needed once, in
step 4.

### Step 2. Download the installer and read it if you want (verified)

```bash
curl -fsSL -o ~/alta-install.sh "https://gitlab.com/alta-system/install/-/raw/INSTALLER_REF/install.sh"
less ~/alta-install.sh      # optional; press q to quit
```

The installer is public. The download needs no account.

### Step 3. Run the pinned installer (unverified end to end)

```bash
ALTA_WITH=sunrise bash ~/alta-install.sh
```

If Alta System gave you a different Engine commit, put it in front: `ALTA_ENGINE_SHA=ENGINE_SHA ALTA_WITH=sunrise bash ~/alta-install.sh`.

- The installer pins the Engine to one exact commit: its built-in release, or `ALTA_ENGINE_SHA`. It refuses a branch,
  a tag or a short value, and an Engine folder that differs from that commit (verified: tests/engine-pin.sh, offline).
- `ALTA_WITH=sunrise` turns on one optional workflow, **sunrise** (sunrise times for your place). Workflows do not
  ship in the Engine: they come from the private `alta-system/workflows` repository, cloned at the tag and commit the
  Engine's owner template pins (`alta.lock`, today workflows v0.2.1, `917a65b`).

The script asks for your Mac password once. Then it works through numbered steps (`==> [03] Homebrew  (2m10s)`),
which take a while.

### Step 4. Claude Code sign-in, in a second window (verified with test doubles; not yet on a clean Mac)

If Claude Code is not signed in yet, the installer prints:

```text
Claude Code is not signed in yet. Leave this window open, open a SECOND Terminal window (Cmd+N) and run:
    cd ~/alta_system && claude
```

Do exactly that:

1. Press **Cmd+N** for a new Terminal window.
2. Run `cd ~/alta_system && claude`.
3. Pick a theme, choose to sign in with your Claude account (the browser opens), accept, and trust the folder.
4. When Claude Code's prompt appears, type `/exit` and close that window.

The first window checks every 10 seconds and moves on by itself once Claude Code answers. You don't need to press
anything. To continue without Claude Code, type `skip` and press Enter in the first window. It stops waiting after 30
minutes and moves on with a warning.

> This replaces the old behaviour, where Claude Code opened inside the installer and the install looked frozen
> (card 6ab98a8a).

### Step 5. GitLab sign-in (unverified for a client account)

The installer opens `glab auth login`. Sign in with **your** GitLab account (browser). It then downloads the Engine at
the pinned commit. If you see `Cannot check out Engine ... Ask Alta System to confirm the approved commit and your
access`, your account does not have access yet: see section 6.

### Step 6. OpenClaw model provider (verified on Alta's Mac; not yet on a clean Mac)

OpenClaw's setup opens in the Terminal. Choose your AI provider and sign in. With a Claude subscription, choose Claude
(Claude Code is already signed in from step 4). The installer then installs the Gateway as a background service and
runs **one live agent turn** as a check. That turn uses no tools and an empty temporary folder (tested on Alta's Mac:
it answered `smoke-ok` in about 31 s).

If the model does not answer, the setup opens once more so you can pick or re-sign the provider.

### Step 7. Telegram (verified: the skip path)

Type `skip`, unless you want your agents in a Telegram group now. You can add it later by running the same installer
command again.

### Step 8. Owner name, then the plan (unverified with the pinned Engine)

`alta-bootstrap plan` asks for:

- your **owner slug**: a short lowercase name, for example `marc`;
- your **GitLab group** (default `<slug>-os`). It is created under your own GitLab account and holds your private
  system repository.

The plan only reads; it changes nothing. Read the list, then answer **Y** to "Apply this plan now?".

### Step 9. Apply (unverified with the pinned Engine)

Apply asks for a few things; Enter keeps the default for each:

- creating your GitLab group, if it does not exist yet;
- your display name, language and time zone;
- the agents' model;
- **embeddings** for your brain (gbrain): choose **ollama**. Your notes stay on your Mac, and no API key or spend is
  needed. It downloads `qwen3-embedding:0.6b` and `qwen3:8b`.

### Step 10. Read the final check list (verified: the list's logic, with test doubles)

The run ends with `==> Verification`, which prints one line per item:

```text
[ok]   tools installed
[ok]   PATH directories searchable
[ok]   GitLab sign-in, engine at ~/alta_system/alta-system/engine
[ok]   OpenClaw Gateway running
[ok]   model provider answers
[ok]   pinned alta-bootstrap check ...
```

Every line must be `[ok]` or `[--]` (skipped). A `[FAIL]` line names its fix. Fix it, then **run the same command
again**: finished steps are checked and skipped, so a re-run is safe and quick.

### Step 11. After the install (unverified)

Open a new Terminal window (it loads the new PATH), then:

1. Open **OpenClaw** from Applications once and allow the macOS permissions it asks for.
2. Optional: open Tailscale and 1Password and sign in.
3. Recommended: System Settings > Privacy & Security > FileVault: on.

---

## 3. Connect your brain to your Gateway (unverified)

The installer does not connect gbrain to the OpenClaw Gateway, because that needs a token, and on your own Mac you
create it yourself:

```bash
gbrain auth create openclaw-main --scopes read,write
```

This prints a bearer token once. Copy it, then (replace `TOKEN`):

```bash
openclaw mcp add gbrain --url http://127.0.0.1:3131/mcp --transport streamable-http \
  --header "Authorization=Bearer TOKEN"
openclaw mcp probe gbrain
```

`mcp add` connects to the brain before it saves anything, and `probe` lists the brain's tools. The commands and flags
are taken from `gbrain auth --help` and `openclaw mcp add --help` (OpenClaw 2026.11.10). They have not been run on a
fresh install yet.

---

## 4. Check that it works

| Check | Command or action | Expected | Status |
| --- | --- | --- | --- |
| One agent turn | `openclaw agent exec "Reply with exactly: smoke-ok"` | the reply contains `smoke-ok` | verified on Alta's Mac |
| Gateway | `openclaw gateway status` | running | unverified on a clean Mac |
| Brain write, through the Gateway | In OpenClaw's chat: "Remember this test fact: pilot check 42." | the agent confirms it saved it | unverified |
| Brain read, through the Gateway | New chat: "What is my pilot check number?" | `42` | unverified |
| Workflow sunrise | `sunrise.py` (in a new Terminal window) | today's sunrise time for your place | unverified on a clean Mac; Engine v0.2.2's selftest runs a fresh-home `apply --with sunrise` from the pinned alta-system/workflows (verified, offline) |
| Whole system | `~/alta_system/alta-system/engine/scripts/install/alta-bootstrap check` | `0 DIFF, 0 FAIL` | unverified |

sunrise needs your place once. Its check fails on a fresh install until the place is known (verified: `check.sh` on a
fresh home folder). Write it once, with your own city, coordinates and time zone:

```bash
mkdir -p ~/.local/share/bedtime-briefing
printf '{"name":"Paris","lat":48.8566,"lon":2.3522,"tz":"Europe/Paris"}\n' > ~/.local/share/bedtime-briefing/location.json
```

---

## 5. Troubleshooting

| What you see | What to do | Status |
| --- | --- | --- |
| The installer seems stuck at **Claude Code** | Look for the "open a SECOND Terminal window" message and follow step 4. Typing `skip` continues without it. | verified (test doubles) |
| `Cannot check out Engine ... your access` | Your GitLab account is not on `alta-system/engine` yet, or you signed in to another account (`glab auth status`). Ask Alta System, then run the same command again. | unverified |
| `1password-cli installed, but its setup step did not finish` or `... timed out` | Homebrew's setup step for that app hung and was stopped after 15 min; the rest of the install goes on. Later, run `brew reinstall --cask 1password-cli` with the Mac unlocked and accept any security prompt. | verified (clean macOS 27.2 VM, 2026-11-30: `op` hung at launch) |
| The Claude sign-in page shows an image puzzle (CAPTCHA) | Solve it in the browser; the sign-in then continues. Do it within 10 minutes of the e-mail, or ask for a new link. | verified (clean macOS 27.2 VM, 2026-11-30) |
| `ALTA_ENGINE_SHA must be a full 40-character lowercase commit SHA` | Copy the full value Alta System gave you. | verified (tests/engine-pin.sh) |
| `Existing Engine must be clean ... at <sha>` | `~/alta_system/alta-system/engine` already exists at another commit. On a clean Mac this should not happen; ask Alta System before you delete anything. | verified (tests/engine-pin.sh) |
| `/usr/local/bin is not searchable` or OpenClaw says "Codex detection failed ... EACCES" | Run `sudo chmod 755 /usr/local/bin` (the installer does this itself when it can). | verified on Alta's M4 Pro (manual fix); installer repair: test doubles |
| `model provider answers` is `[FAIL]` | Run `openclaw agent exec "Reply with exactly: smoke-ok"` to see the error, sign in to the provider again (`openclaw onboard`), then run the installer again. | unverified |
| `unknown workflow: sunrise` or `no alta-system/workflows pin in alta.lock` | The Engine commit you were given cannot resolve the workflow yet. Answer nothing, stop and tell Alta System. | verified (rehearsal 2026-11-29: Engine d254d8a/5443df4 on a fresh home folder stops at plan with the second message) |
| The plan wants to create one repository per agent (architect, reviewer, ...) | The Engine commit is too old. Answer **n** at "Apply this plan now?" and tell Alta System. | verified (Engine a773476 still does this; fixed in the source, not yet released) |
| `gbrain` has no embeddings / brain search finds nothing | Run the installer again and choose **ollama** at the embeddings question, or run `alta-bootstrap apply --embeddings ollama`. | unverified on a clean Mac |
| Telegram: "Cannot read the bot's updates" | A running Gateway already reads the bot: paste the group id (`-100...`) instead. | verified (installer logic) |
| `FAIL alta-bootstrap needs Python 3.11+ ... brew` | Homebrew is missing: run the installer again (its step 3 installs Homebrew). | unverified |
| Anything else | Run the same command again. If it fails at the same place, send the log to Alta System (path printed at the end, `~/Library/Logs/alta-system-install-<date>.log`; it holds no password or token). | verified (re-run design, tests/flow.sh) |

### Known limitations in this pilot

- **Workboard tasks do not run on their own.** The task-board dispatcher needs `alta-protocol`, which only exists in
  Alta System's own repository (card 34e7cbb2). You can create cards and agents answer in chat, but cards are not
  picked up automatically. The pilot checks do not need it.
- **Packages other than sunrise** are out of scope for this pilot. briefing needs a reMarkable package version that is
  not released yet.

---

## 6. Access (for Alta System, before the client starts)

The client's GitLab account needs:

| Project | Visibility | Access the client needs |
| --- | --- | --- |
| `alta-system/install` | public | none |
| `alta-system/engine` | private | **Reporter** (read-only) membership on this project only, not on the `alta-system` group |
| `alta-system/workflows` | private | **Reporter** (read-only) on this project only: `alta-bootstrap --with sunrise` clones it at the pinned commit with your GitLab sign-in |
| `alta-system/packages/*` | private | none for this pilot: sunrise needs no package |
| `alta-system/agents/*`, `alta-system/tools/*` | private | none for this pilot |

The client's own group (`<slug>-os`) is created under his account by `alta-bootstrap`; Alta System has no access to it.

Before handing over, the client checks read access with his own account. The simplest way, before any install: sign
in to gitlab.com in the browser and open https://gitlab.com/alta-system/engine. The project page must open, not a
404. On a Mac where `glab auth login` has run (the installer sets glab as git's credential helper for gitlab.com):

```bash
git ls-remote https://gitlab.com/alta-system/engine.git HEAD
```

If access works, it prints one line (a commit id, then `HEAD`). If not, git asks for a password or answers
`not found`. The installer itself then fetches exactly `ENGINE_SHA`. (Command verified with Alta's account, not yet
with a client account; it needs the glab credential helper, a plain keychain-less shell is asked for a password.)
