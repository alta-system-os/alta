# people-digest (workflow)

People upkeep for an Alta system (close ones and a watch list): reads the owner's WhatsApp history read-only, plus an optional cache of what a
browser automation saw on Instagram, X and Facebook, and writes a private daily digest whose "## Brief" block the
morning brief copies (people with news, three people to message today, watch-list candidates). Workflow `people-digest` of alta-system/workflows, MANIFEST module `people-digest`.

Guarantees, enforced in the script:
- WhatsApp is read-only: every wacli call carries `WACLI_READONLY=1` and `--read-only`; nothing is ever sent,
  reacted to or marked read;
- the digest and caches are private files (mode 600 where they hold names) under the output root; nothing is copied
  to gbrain or any shared surface;
- a missing or failed social cache only adds a status line; it never fails the run.

## Interface
| Item | Value |
|---|---|
| Command | `~/.local/bin/people-digest.py [--date D] [--hours 48] [--social] [--suggest-watchlist N] [--print-brief]` (link to this workflow) |
| Social helpers | `--social-targets`, `--social-add NET HANDLE`, `--social-birthdays NET`, `--social-status NET STATUS`, `--social-following NET` (stdin JSON) |
| Watch list | `--watchlist-accept NAME [--relation R]`, `--watchlist-reject NAME [--note N]` |
| Output | `<out_root>/YYYY/YYYY-MM-DD.md`, `<out_root>/social/…`, `<out_root>/.state/…` (default out_root `~/alta_system/data_collection/network`) |
| Config | optional `~/.config/alta/people-digest.json` (or `PEOPLE_DIGEST_CONFIG`): `watchlist`, `rejected`, `out_root`, `dear_names` |
| Errors | `PEOPLE_DIGEST_ERROR …` on stdout/stderr, non-zero exit |

`dear_names` is off unless configured: it names one list item in the owner's own notes (file, `##` section, item
prefix) whose names become watch-list candidates. The owner's values live in the owner's OS repo, never here.

## Install
From this workflow directory in the pinned Engine checkout:

```
scripts/install.sh --dry-run                       # show what it would do
scripts/install.sh [--config <owner config file>]  # link the command (and the owner's config)
cp templates/people-watchlist.template.md ~/.openclaw/workspace/memory/network-watchlist.md   # optional
scripts/check.sh                                   # read-only, offline
```

`install.sh` never deletes: a regular file at a link path is moved to `~/.local/share/archive/<date>/people-digest/`.
The browser collection is an OpenClaw skill of the owner's system (it drives the owner's signed-in browser); it calls
the `--social-*` helpers and is not part of this repo.

## Tests
`tests/selftest.sh`: install, check, config handling, dear_names and watch-list writes in a temp HOME; never calls
wacli.

Data paths keep their earlier names on purpose (renamed tool, same owner data): the default watch list
`~/.openclaw/workspace/memory/network-watchlist.md`, its `-rejected` file and the default output root
`~/alta_system/data_collection/network`. Point the config at other paths to move them.

For an existing owner: validate the existing config, then pass the owner's
config file via `--config`. Update any scheduled consumer to the new command
after the workflow check passes. Keep the old command/config during that
transition; neither this installer nor the rename deletes data or imports a
browser skill. The owner can retire its old links once all consumers are
verified.
