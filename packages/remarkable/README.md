# remarkable

A reMarkable cloud toolkit built on [rmapi](https://github.com/ddvk/rmapi): a change watcher (`rm-watch.py`),
annotation pull (`rm-pull-annotations.py`), clean redraws (`rm-redraw.py`), handwriting-style append
(`rm-append-lines.py`), a write queue applied at night (`rm-write-queue.py`), new notebooks (`rm-new-notebook.py`),
an allowlisted sender (`rm-send.py`: never overwrites, keeps a ledger) and `rm-deliver`, a backend for a generic
`deliver put|pull` contract.

Standalone: no assistant platform, no fixed user paths. It reads its own config file and a few environment variables.

## Install

Requirements: macOS or Linux, Python 3.9+ (`/usr/bin/python3`), zsh, and `rmapi` installed and paired with your
reMarkable account. The redraw, append, new-notebook and annotation scripts also need a Python with `pymupdf`,
`rmscene` and `rmc` (for example a venv at `~/.local/share/rmc-venv`).

```
git clone https://gitlab.com/alta-system/packages/remarkable.git && cd remarkable
scripts/install.sh --dry-run     # show what it would do
scripts/install.sh               # link the rm-* commands into ~/.local/bin (or --link-dir DIR)
scripts/check.sh                 # read-only, offline
```

Homebrew (HEAD, from a tap carrying `Formula/remarkable.rb`): `brew install --HEAD remarkable`.

`install.sh` is idempotent and never deletes: a regular file at a link path is moved to
`~/.local/share/archive/<date>/remarkable/` before linking. It never writes the config.

## Configuration

Config file `~/.config/remarkable/config.json`, mode 600 (template `config/config.json.example`):

- `folders`: allowlist, alias -> absolute cloud folder (`{"inbox": "/Inbox"}`). `rm-send.py` and `rm-deliver put`
  only upload to these folders, and each folder must already exist on the tablet;
- `default`: the alias used without `--to` (and the folder `rm-redraw.py` uploads to without `--dest`);
- `max_bytes`: upload size cap (default 100 MB);
- `data_dir`: backups and redraws (default `~/.local/share/remarkable`);
- `rmapi`: absolute path of the rmapi binary. Optional: without it, the scripts take the first `rmapi` on PATH, then
  the one in the XDG user bin dir (`$XDG_BIN_HOME`, default `~/.local/bin`).

Environment variables: `RM_DATA_DIR` (wins over `data_dir`), `RM_RMC_PYTHON` (Python with pymupdf + rmc for
`rm-deliver pull`, default `~/.local/share/rmc-venv/bin/python`), `RM_REPORT_DIR` (`rm-write-queue.py apply`
appends `night-report-<date>.md` there; off when unset), `RM_SEND_REQUESTER` (ledger field). `rm-send.py` ignores
any environment override of its config, ledger or rmapi path on purpose: the allowlist is the guard.

State: `~/.local/share/rm-watch/` (watcher snapshot, id map, agent writes, upload lock),
`~/.local/share/rm-write-queue/`, `~/.local/share/remarkable/sent.jsonl` (send ledger).

## Usage

```
rm-send.py send report.pdf --to inbox          # one PDF/EPUB to an allowlisted folder, refused if the name exists
rm-send.py check                               # config, allowlist, rmapi (no cloud call)
rm-deliver put <pdf> <folder> <title>          # deliver contract: prints <path> | UPLOADFAIL <reason>
rm-deliver pull <folder> <title> <outdir>      # prints NONE | NOTSYNCED | ANNOTATED <n>
rm-watch.py                                    # CHANGED <path> | NEW <path> | DELETED <id> since the last run
rm-pull-annotations.py "/Inbox/Doc" out/       # annotated.pdf + page-N.png
rm-write-queue.py add "/Inbox/Doc" "a line"    # queue a handwritten addition; `apply` writes it at night
```

Every command prints result lines starting with a marker (`OK`, `WARN`, `FAIL` or the command's own markers above).

## Tests

`zsh tests/selftest.sh`: offline, no tablet, no network. `rm-send.py selftest` against a fake rmapi in a temp dir
(allowlist, no-overwrite, size and format checks, ledger, environment ignored), every script compiles, no fixed user
path, and `install.sh` + `check.sh` in a temp HOME. CI (`.gitlab-ci.yml`) runs the linters and the selftest.

## Limits

- Cloud only: everything goes through the reMarkable cloud and rmapi; no USB or SSH access to the tablet.
- rmapi follows a reverse-engineered, unofficial API: a cloud change can break it until rmapi is updated.
- `rm-send.py` never overwrites and never creates folders; DRM-protected EPUBs are uploaded with a WARN and never
  decrypted.
- Handwriting append and redraws use the `rmscene` format of current firmware; older notebooks may not parse.
- `check.sh` reports a command that is not installed, or installed from another checkout, as WARN with the setup
  command; only a dangling link or a regular file in the way is a FAIL.

## Third-party terms

The toolkit talks to the reMarkable cloud through rmapi, an independent open-source client not affiliated with
reMarkable AS. Your use of the cloud stays subject to reMarkable's terms of service
(<https://support.remarkable.com/s/article/Terms-and-Conditions>) and your subscription; check them before you
automate uploads. rmapi, rmscene, rmc and pymupdf keep their own licences (pymupdf is AGPL-3.0 or commercial).

## Licence

Apache-2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE). Copyright 2026 Alta System. Changes: [CHANGELOG](CHANGELOG.md).
