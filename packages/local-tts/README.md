# local-tts

Turns a long text into one audio file with a local OpenAI-compatible text-to-speech server (for example
[mlx-audio](https://github.com/Blaizzy/mlx-audio) serving Qwen3-TTS with a reference voice). Nothing leaves the
machine. Typical callers: a spoken morning digest, long voice replies, reading a document aloud.

The server's `/v1/audio/speech` handles one short request at a time well; this command does the rest: it splits the
text into paragraph and sentence chunks, synthesizes each one (with retries), inserts silences, and concatenates the
result into Opus, MP3 or WAV.

## Install

Requirements: bash, ffmpeg (with ffprobe), jq, curl, bc, and a running OpenAI-compatible TTS server.

```
git clone https://github.com/alta-system-os/alta.git
cd alta/packages/local-tts
scripts/install.sh --dry-run     # show what it would do
scripts/install.sh               # link tts-synth.sh into ~/.local/bin, report missing requirements
scripts/check.sh                 # read-only; probes the local server
```

Homebrew (HEAD, from a tap carrying `Formula/local-tts.rb`): `brew install --HEAD local-tts` (command `tts-synth`).

The server itself (model download, reference voice, the service that keeps it running) is not part of this package.
`install.sh` is idempotent and never deletes: a regular file at the link path is moved to
`${XDG_DATA_HOME:-~/.local/share}/archive/<date>/local-tts/` before linking.

## Configuration

Highest first: command-line flags, then environment variables, then the voice block of the config file, then
defaults.

| Setting | Flag | Environment | Config file key | Default |
|---|---|---|---|---|
| server base URL | | `LOCAL_TTS_BASE_URL` | `baseUrl` | `http://127.0.0.1:8791/v1` |
| model id | `--model` | `LOCAL_TTS_MODEL` | `model` | none (required) |
| reference voice clip | `--ref-audio` | `LOCAL_TTS_REF_AUDIO` | `extraBody.ref_audio` | none |
| its exact transcript | `--ref-text` | `LOCAL_TTS_REF_TEXT` | `extraBody.ref_text` | none |
| language code | `--lang` | `LOCAL_TTS_LANG` | `extraBody.lang_code` | none (the server's default) |

Config file: `$LOCAL_TTS_CONFIG`, default `${XDG_CONFIG_HOME:-~/.config}/local-tts/config.json`; template
`config/config.json.example`. The voice block has the shape of an OpenAI-compatible provider entry:
`{"baseUrl", "model", "extraBody": {"ref_audio", "ref_text", "lang_code"}}`. When that block sits inside a larger
JSON file (an application's settings), point `LOCAL_TTS_CONFIG` at the file and set `LOCAL_TTS_CONFIG_KEY` to the
dot path of the block, for example `tts.providers.openai`. The file is only read.

Install-time only: `LOCAL_TTS_LINK_DIR` (link dir, default `~/.local/bin`).

## Usage

```
tts-synth.sh <in.txt> <out.ogg|out.opus|out.mp3|out.wav> [--silence 0.6] [--lang <code>]
             [--ref-audio <wav>] [--ref-text "<text>"] [--model <id>] [--max-chars 350]
tts-synth.sh check     # ffmpeg and jq present, GET <baseUrl>/models answers
```

Input: plain text, paragraphs separated by blank lines. A line `[pause]` adds a double silence. A paragraph longer
than `--max-chars` is split on sentence ends, with a short silence between its parts. Each chunk is one
`POST <baseUrl>/audio/speech` (`response_format: wav`, `ref_audio`/`ref_text` when set, `lang_code` when set),
resampled to 24 kHz mono, then concatenated: Opus 32 kb/s, MP3 64 kb/s or WAV.

Output: last line `<out> duration=<s>s chunks=<n>`. Exit 0 ok, 1 when a chunk fails three times, 2 on bad usage
(no model, empty input, unknown flag, bad `LOCAL_TTS_CONFIG_KEY`). `check` prints `OK tts-synth (<baseUrl>)` or a
`FAIL` line.

## Tests

`tests/selftest.sh`: install and check in a temp HOME, then full syntheses against a stub server on 127.0.0.1
(chunking, `[pause]`, request body with and without language and reference voice, config key, environment
precedence, retries, output formats). Needs ffmpeg and jq; no network beyond loopback. Run the selftest locally before submitting a pull request.

## Limits

- Synthesis speed is the server's: roughly real time on Apple silicon for a 0.6B model, about 5 s per 40 words. Long
  texts take minutes.
- The reference voice transcript (`ref_text`) must match `ref_audio` word for word, or the cloned voice drifts.
- Only the OpenAI-compatible `/v1/audio/speech` API is supported; the `voice` field is sent as `default`.
- Sentence splitting is punctuation-based (`. ! ? …`); a very long sentence stays one chunk.

## Third-party terms

None at run time: the command only talks to the local server you configure. Model weights and the server software
keep their own licences and terms; check them before cloning a voice that is not yours.

## Licence

Apache-2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE). Copyright 2026 Alta System.
