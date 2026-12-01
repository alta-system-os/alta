# dji-ingest (workflow)

Imports a day of DJI camera footage into the system's data collection and transcribes it locally. Workflow `dji-ingest` of alta-system/workflows (formerly the tool repo `alta-system/tools/dji-ingest`, retired), MANIFEST module `dji-ingest`. Depends on the packages `whisperx` (local transcripts) and
`plaud-pull` (Plaud transcripts filed next to the clips).

## Commands
| Command | What it does |
|---|---|
| `~/.local/bin/dji-ingest.sh [YYYY-MM-DD]` | copies that day's `DJI_*.MP4` from the mounted card to `dji/YYYY/YYYY-MM-DD/` and extracts the audio (`.m4a`, stream copy, AAC fallback). Prints `VOLUME ...`, then `CLIP <video> <audio> <pending\|done>` per clip, `COPYFAIL` / `AUDIOFAIL` on errors |
| `~/.local/bin/dji-auto.sh [YYYY-MM-DD]` | runs `dji-ingest.sh`, then WhisperX (batch priority) on every clip without `<clip>.whisperx.md`. Prints `TRANSCRIBED` / `SKIP` / `WXRETRY` / `WXRAM` / `WXFAIL`, then `END <ok> <failed>`; `BUSY` when another run holds the lock |

Both are idempotent and never delete anything from the card. The default day is today in local time.

Files per clip, side by side: `<clip>.MP4`, `<clip>.m4a`, `<clip>.whisperx.md` (this tool), and
`<clip>.transcript.md` / `<clip>.summary.md` (Plaud, via plaud-pull). `done` means the Plaud pair exists.

## Environment
| Variable | Default |
|---|---|
| `ALTA_DATA_COLLECTION` | `~/alta_system/data_collection` |
| `DJI_VOLUMES` | `/Volumes` (the first volume with `DCIM/DJI_*` is used) |
| `WHISPERX_CMD` | `~/.local/bin/whisperx-transcribe.sh` |
| `DJI_AUTO_LOCK` | `/tmp/dji-auto.lock` |
| `DJI_WX_RETRY_SLEEP` | `15` (seconds between retries when WhisperX is preempted, exit 75; 10 tries) |
| `TZ` | the machine's local time |

The agent procedure runs `plaud-pull.py` with `PLAUD_PULL_ROOT` set to `ALTA_DATA_COLLECTION`, so the Plaud pair lands next to
the clip (package plaud-pull 0.2 has its own default root otherwise).

## Install
Install the packages `whisperx` and `plaud-pull` first (`alta-bootstrap --with dji-ingest` does it). It ships as the folder `dji-ingest/` (the client's clone of alta-system/workflows, pinned by the `alta-system/workflows`
entry of the owner's `alta.lock`). From that folder:

```
scripts/install.sh --dry-run     # show what it would do
scripts/install.sh               # link both commands, report missing requirements
scripts/check.sh                 # read-only, offline
```

`install.sh` never deletes: a regular file at a link path is moved to `~/.local/share/archive/<date>/dji-ingest/`.
The trigger (an automation that fires when the camera is mounted) and the agent procedure that uploads the audio to
Plaud and extracts tasks belong to the system that installs the tool, not to this repo.

## Tests
`tests/selftest.sh`: install and check in a temp HOME, then an import from a fake card with fake `ffmpeg` and a fake
WhisperX (filtering by day, idempotence, retry on exit 75, failure lines, lock). No network.

## Traps
- WhisperX can misdetect the language on music-heavy clips and loop hallucinated phrases; the transcript then looks
  like content but carries none. Check it before extracting anything from it.
- A day of 4K footage is 10-20 GB: run `dji-ingest.sh` in the background with a long timeout.
