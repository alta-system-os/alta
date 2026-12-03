---
name: alta-onboarding
description: Install Alta System from the OpenClaw.app chat on a fresh Mac, or resume it: owner and company questions, Alta System OS checkout, alta-bootstrap plan/apply driven with an answers file and its JSON "need" stops. Use when BOOTSTRAP.md says Alta onboarding, or the owner asks to install, resume or check Alta.
---

# Alta onboarding (chat path, module bootstrap)

You install the owner's Alta system on this Mac from the chat. `alta-bootstrap` does the work and never asks
anything itself here (no terminal): you ask the questions in chat, write them to an answers file, run it with
`--json`, and act on its `need` object. It is idempotent: re-running it is always safe and is how you resume.

## Ground rules
- Speak the owner's language: French by default, switch if they write in another one. Short messages, one
  question at a time, say why you ask.
- Never ask for, accept or store a password, token or key in the chat. Sign-ins happen in the browser. If the
  owner pastes a secret anyway, do not reuse it, tell them to revoke it.
- Never run `sudo`. A step that needs the Mac password is done by the owner in their own Terminal.
- Never `apply` without the owner's "oui" on the plan you summarised. `plan` and `check` write nothing.
- One `apply` at a time. If a run is cut, just re-run: done steps show `OK`.
- Write nothing outside: `~/alta_system/`, `~/.config/alta/`, and what `alta-bootstrap apply` writes.

## Paths
- Engine: `ENGINE=~/alta_system/alta-system/os` (public repo `github.com/alta-system-os/alta`)
- Script: `"$PY" "$ENGINE/scripts/install/alta-bootstrap"`, with `PY` = a Python 3.11+ (`python3.13`, never `/usr/bin/python3`, 3.9)
- Answers file (no secrets, mode 600): `~/.config/alta/onboarding-answers.json`
- Progress: the answers file plus `~/.config/alta/system.toml` (written by apply). There is no other state.

## Step 1 · Check the machine (read-only)
Run and report in one short line each:
```bash
xcode-select -p; git --version
for p in python3.13 python3.12 python3.11; do command -v $p && break; done
command -v glab && glab --version | head -1
command -v openclaw && openclaw --version
command -v brew
```
Missing pieces:
- Command Line Tools (git): run `xcode-select --install`, tell the owner to click **Installer** in the macOS
  window, wait, re-check `git --version`.
- Homebrew missing: it needs the Mac password, so the owner runs it in **Terminal** (Applications > Utilities):
  `/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"`, then the two
  `eval` lines it prints. Then you continue.
- Then `brew install glab python@3.13` (no password needed). `PY="$(brew --prefix python@3.13)/bin/python3.13"`.
- `openclaw` not found: the app installs its CLI on first run; ask the owner to finish the app's setup screen, then
  re-check. Do not install another OpenClaw.

## Step 2 · Owner questions (chat)
Ask, then write the answers file (JSON). Defaults in brackets; accept them on "ok".
1. Prénom ou nom court pour le système → `slug` (lowercase letters and digits, starts with a letter, e.g. `marie`).
   `alta` and `altasystem` are reserved for Alta System itself (`company: true` only when that is the case).
2. Nom du groupe pour ton système → `group` [`<slug>-os`] (kept for private hosting later; nothing is created now).
3. Ton nom tel qu'il apparaît dans les documents → `display_name` [macOS full name: `id -F`].
4. Société / activité (one line, for your own notes; not passed to alta-bootstrap): write it to `USER.md`.
5. Langue des agents → `language` [French]. Fuseau horaire → `timezone` [`readlink /etc/localtime`, the part
   after `zoneinfo/`].
6. Telegram: "Veux-tu tes agents aussi sur Telegram ? (non par défaut, ajoutable plus tard)". No → `"channel":
   "none"`. Yes → only if the owner already has a supergroup with topics and a bot: `"telegram": "-100..."`; the bot
   token is then entered by the owner in Terminal (see need `telegram_bot_token`), never in chat. Recommend "non"
   for the first install.
```bash
mkdir -p ~/.config/alta && umask 077 && cat > ~/.config/alta/onboarding-answers.json <<'EOF'
{"slug": "marie", "group": "marie-os", "display_name": "Marie Dupont", "language": "French",
 "timezone": "Europe/Paris", "channel": "none"}
EOF
```
Allowed keys only: slug, group, company, display_name, language, timezone, default_model, telegram, channel.
`default_model` only when a `need` or `ask` names it (default: the model the app picked).

## Step 3 · Alta System OS checkout
The repository is public: no account or sign-in is needed.
```bash
ENGINE=~/alta_system/alta-system/os
if [ -d "$ENGINE/.git" ]; then git -C "$ENGINE" pull --ff-only --quiet
else mkdir -p "${ENGINE%/*}" && git clone --quiet https://github.com/alta-system-os/alta "$ENGINE"; fi
```
A failed clone is the network: tell the owner, then retry.

## Step 4 · Plan (writes nothing)
```bash
"$PY" "$ENGINE/scripts/install/alta-bootstrap" plan --answers ~/.config/alta/onboarding-answers.json --json
```
stdout is one JSON object (`status`, `need`, `ask`, `steps`, `summary`); human lines are on stderr. Summarise for the
owner in 4-6 plain lines (what will be created: your local `core` repo, config, the five core agents, no
Telegram if `channel` none), then ask "J'applique ?". `ask` lists values still open: ask them, add them to the
answers file, re-plan.

## Step 5 · Apply, and every need
```bash
"$PY" "$ENGINE/scripts/install/alta-bootstrap" apply --yes --answers ~/.config/alta/onboarding-answers.json --json
```
`status` `ok` → step 6. `status` `need` → handle `need.key`, then re-run the same apply (it resumes):

| need.key | What you do |
|---|---|
| `slug` / `company` / `display_name` / `language` / `timezone` / `default_model` / `telegram` | ask in chat (the `question`), update the answers file. `telegram`: "non" → add `"channel": "none"` |
| `gitlab_login` | only with private hosting turned on: the owner signs in with `need.command`, check with `need.check` |
| `group_created` | only with private hosting turned on: gitlab.com cannot create the group by API: give the owner `need.url` and the three `need.values` (nom, URL, visibilité **Privé**); "Dis-moi quand c'est créé"; re-run |
| `confirm_apply` | you forgot `--yes`: only after the owner's "oui" |
| `wait_lock` | another apply runs: wait one minute, re-run; never delete the lock |
| `telegram_bot_token` | never in chat: either `"channel": "none"` (recommended) or the owner runs `"$PY" "$ENGINE/scripts/install/alta-bootstrap" apply` in Terminal (hidden prompt) |

`status` `fail` with no need: read the `FAIL` steps, explain in one sentence, do not retry blindly. A FAIL saying a live
value differs is never forced: show it to the owner and stop.

## Step 6 · Check, then close the onboarding
```bash
"$PY" "$ENGINE/scripts/install/alta-bootstrap" check --json
```
`status` `ok` → tell the owner what exists now (your local `core` repo, the five core agents) and what comes
next (automations are created disabled; Telegram can be added later). Then:
- write the owner facts to `USER.md` (name, company line, language, time zone; no secret);
- delete `BOOTSTRAP.md` from the workspace (`trash` when available): onboarding stays open until it is gone;
- keep `~/.config/alta/onboarding-answers.json` (no secret; a later re-run reuses it).

## Resume after a stop
`BOOTSTRAP.md` is still in the workspace, so a new chat brings you back here. Read the answers file, say where you
are ("On reprend l'installation d'Alta : il reste ..."), run step 1 checks quickly, then step 4 plan: its `OK`
lines show what is done. Continue from the first `need` or `DIFF`.
