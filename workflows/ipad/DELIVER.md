# The `deliver` contract, version 1

One interface for every device that receives a PDF and may give it back annotated (design:
the 2026-11-25 PR integration plan, section 3; idea from alta-brain-setup PR #11). A caller (the
briefing, the library, an agent) picks a backend by name and never holds device code.

## Declaration

A backend module declares the contract in its `module.toml` (the module root: a package clone such as
alta-system/packages/remarkable, or an workflow alta-system/workflows/<id>):

```toml
[files]
deliver = "<script>"     # executable at the module root, linked as ~/.local/bin/<script>

[provides]
deliver = 1              # contract version
```

Backends today:

| Module | Script | put | pull |
|---|---|---|---|
| `remarkable` | `rm-deliver` (package remarkable) (wraps `rm-send.py`, `rm-pull-annotations.py`) | yes | yes |
| `ipad` | `ipad-deliver` (workflow ipad) (iCloud Drive) | yes | yes |

The kindle tool (own repo) is a natural `put`-only backend; it does not declare the contract yet.

## Verbs

```
<script> put  <pdf> <folder> <title>
<script> pull <folder> <title> <outdir>
```

`put` delivers `<pdf>` as the document `<title>` in `<folder>`.
- Never overwrites: an existing document of that name is a failure (it may carry handwriting).
- Prints one line: the delivered path (backend's own form: `/Alta/<title>` on the reMarkable cloud, the iCloud Drive
  file path on the iPad), or `UPLOADFAIL <reason>`.
- Common reasons: `exists`, `bad-title`, `bad-folder`, `no-file`, `not-a-pdf`, `no-backend`; a backend may add its
  own (`no-icloud`, `byte-check`, `copy-failed`; the reMarkable passes rm-send.py's FAIL text).

`pull` reads `<folder>/<title>` back.
- Prints one line, exactly one of:
  - `NONE`: no annotation yet;
  - `NOTSYNCED`: the current state could not be read (not uploaded yet, still syncing, offline, fetch error); the
    reason is on stderr; try again later;
  - `ANNOTATED <n>`: `<outdir>/annotated.pdf` and `<outdir>/page-N.png` (1-based) for each of the `<n>` annotated
    pages. `<n>` = 0 means the document changed but the backend could not tell which pages (degraded mode, WARN on
    stderr); read `annotated.pdf` whole.

## Rules

- Exit 0 on every marker: the markers are the interface. Exit 2 = usage error (wrong verb or argument count), no
  marker.
- WARN lines and reasons go to stderr; stdout holds the marker line only.
- `<title>`: 1 to 120 characters, no `/`, no newline, no leading dot, no surrounding spaces.
- No backend installed or the script missing: the caller prints `UPLOADFAIL no-backend` and keeps the PDF where it
  rendered it.
- A backend touches only its own target folder (allowlist on the reMarkable, `iCloud Drive/<folder>` on the iPad).
- Bump the version for any breaking change of verbs, arguments or markers; a caller checks `[provides] deliver`.

## Test

`tests/test_deliver_contract.sh` runs put and pull of every backend against fixtures: temp HOME, a fake `rmapi` in
it, a temp iCloud Drive root; no network, no device.
