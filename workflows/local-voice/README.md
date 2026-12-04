# local-voice

Your Daemon's own voice, made and spoken on your Mac. No cloud voice service: an open model (Qwen3-TTS, Apache-2.0)
runs locally through [mlx-audio](https://github.com/Blaizzy/mlx-audio) (MIT). Once the models are downloaded, nothing
about your voice leaves the machine.

Three ways to make the voice, the three choices of the quest "Give me a voice":

| Way | Command | Model |
|---|---|---|
| An existing voice | `local-voice preset ryan` (ryan, aiden, eric, dylan, serena, vivian, ...) | custom |
| A voice you describe | `local-voice design "a warm, calm voice, a little deep, speaking slowly"` | design (3.1 GB, downloaded the first time) |
| A voice you clone | `local-voice clone recording.m4a` (the recording says the sentence from `local-voice sentence`) | base |

Whichever way, the result is the same: a short **reference clip** and its exact words (`~/.local/share/alta/voice/`).
Every line is then spoken by the base model in that voice, so the Daemon always sounds the same:

```sh
local-voice say "Good morning. Three things today." brief.mp3
local-voice status
```

Clone only a voice that is yours, or that you have permission to use.

## Install

`alta-bootstrap --with local-voice`, or from this folder:

```sh
scripts/install.sh --dry-run     # what it would do
scripts/install.sh               # engine, models (about 4 GB, once), command, a first voice, the server
scripts/install.sh --with-design # also the design model
scripts/check.sh                 # read-only
```

What it puts in place:

- the engine: `mlx-audio[server]==0.6.9` as a uv tool (Python 3.12);
- the models, each pinned to a Hugging Face commit, in `~/.local/share/alta/models/tts/`, with a `SOURCE.md`;
- the command `~/.local/bin/local-voice`;
- a first voice when there is none: the preset `ryan`, in your language (from your onboarding answers);
- a server kept running by the LaunchAgent `ai.altasystem.local-voice`, on **127.0.0.1:8797 only** (`LOCAL_VOICE_PORT`),
  offline (`HF_HUB_OFFLINE=1`). local-tts is pointed at it through its voice block: long texts such as the brief podcast are
  spoken in the same voice. local-voice writes local-tts's voice block only when it has none, or when it wrote it
  itself.

A new voice replaces the old one only once it is made; the old one is archived in
`~/.local/share/archive/<date>/voice/`. Nothing is ever deleted.

Apple silicon only (MLX). On other machines install and check say so and do nothing.

## Speed and size

About real time on an M-series Mac with 16 GB or more: a short line takes a few seconds once the server has the model
loaded. Disk: about 4 GB (7 GB with the design model). Memory while speaking: about 2 GB.

## Not yet

- Talk mode still uses the Mac's voice: OpenClaw's own local voice helper runs other models. Using this voice in Talk
  needs an OpenClaw change or a Talk provider; tracked separately.
- Windows and Linux: no MLX. A CPU or CUDA engine would be a second backend behind the same `local-voice` command.
