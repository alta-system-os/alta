# Galaxy-first onboarding

The installer starts the welcome worker after the macOS/admin/disk checks, **before sudo, downloads and Claude
sign-in**. It retries before Claude if Python only became available through Homebrew. On a virgin Mac without a
working Python/CLT, the stdlib server cannot start earlier; it never triggers the macOS Python shim's install dialog.
`ALTA_NO_WELCOME=1`, no controlling terminal, or no working browser/server leaves onboarding with the chat agent.

## Reuse and boundaries

Serve the journey film `install/onboarding/journey/index.html` (the same page as os.altasystem.ai/journey/), Python's `http.server`, and upstream Electron's prebuilt macOS runtime; no
web framework, npm install, hosted service, DMG, or Apple Developer account. The shell is deliberately thin so the
same page works in a browser. Source assets are embedded in `install.sh`, avoiding private GitHub access or a full
Engine clone before onboarding. After editing an asset, run:

```sh
python3 install/onboarding/embed.py
python3 install/onboarding/embed.py --check
```

The generated payload includes the current BOOTSTRAP instructions, so it does not accidentally use an older pinned
Engine's questionnaire. Release publishing still follows the repository's two-commit pin procedure; this change
does not change the approved Engine pin.

## Local protocol

- Bind only `127.0.0.1`, port 0 (OS assigns a free port).
- A random one-use `/?token=...` URL establishes an HttpOnly, SameSite=Strict session and redirects to a clean URL.
  All routes require authentication and an exact Host. POST also requires the exact Origin and JSON content type.
- `/welcome.html` serves only the journey page, switched to app mode (`<meta name="alta-mode" content="app">`);
  `/voice/nNN.mp3` serves narration from `journey/voice/` (fixed names, 404 when absent: the page then shows timed
  subtitles); `/api/status` returns the installer's latest step.
- `GET /api/answers` resumes saved choices; `POST /api/answers` validates a bounded allowlist and atomically merges
  answers into `~/.config/alta/onboarding.json`, mode 0600. Request bodies and token URLs are never logged.
- The browser cannot serve files, run commands, or accept credentials. Free text is for preferences only; the
  agent treats it as data, not executable instructions.
- Installer exit kills the worker and server. Parent death or 30 minutes without user activity stops the server;
  status polling does not reset the idle timer. Already loaded pages explain how to continue in chat.

Known keys: `daemon_name`, `telegram` (yes/later), `briefing` (yes/no), `briefing_time` (HH:MM), `briefing_topics`,
`tablet` (remarkable/ipad/none), `import_ai` (yes/no), `first_priority` (max 140; `daemon_name` max 24). No default Daemon name. No stored secrets.

## Website mode and `--answers`

On the website the journey ends with `curl -fsSL https://os.altasystem.ai/install | bash -s -- --answers <b64url>`
(base64url JSON of the answers, built in the page). `install.sh` also reads `ALTA_ANSWERS`. It validates the same
keys and limits as `server.py` (inline, needs a real Python 3; on a virgin Mac it retries after Homebrew), rejects
anything else with a warning and continues, and merges into `~/.config/alta/onboarding.json` (0600). The app journey
then skips the answered questions (`GET /api/answers`), the Telegram step honours `later`, the workflows are selected
without the app, and BOOTSTRAP.md never re-asks. Tests: `bash install/tests/answers.sh`.

## Narration

Lines and beats: `journey/SCRIPT.md`. Audio: `journey/gen-voice.sh <voice_id>` (ElevenLabs, key from Keychain),
then `python3 install/onboarding/embed.py`. No voice is approved yet, so `journey/voice/` is empty and the film
runs on subtitles.

Before `alta-bootstrap plan`, `welcome_selection` snapshots the selected briefing/tablet workflows and merges them
with `ALTA_WITH`, without duplicates. Apply and check reuse that exact selection. `alta-bootstrap --answers` was
inspected: it accepts owner/system identity keys, **not** these questionnaire keys. Passing onboarding.json to it
would fail validation, so only `--with` is mapped. The chat agent consumes the remaining preferences and handles
late answers and uninstalled workflows. Q5's 10–15 minute voice conversation remains in chat. A selection is not
consent to activate schedules or send messages.

## Desktop shell

`apps/onboarding/launch.sh READY_JSON` downloads Electron **45.5.0** from its official GitHub release and verifies
an in-source SHA-256 before extraction. Downloads: **120,872,990 bytes arm64 (115.3 MiB)** or
**125,153,068 bytes x64 (119.4 MiB)**, once per version/architecture; cached zips are reverified. The main installer
still targets Apple Silicon; the shell launcher supports both architectures independently.

The shell assembles `~/Applications/Alta.app`, sets the name and galaxy icon, removes quarantine defensively,
ad-hoc signs and verifies the result, and opens it. It will not overwrite an unrelated Alta.app. Previous owned
bundles move to Trash. Launch succeeds only after the renderer emits its local ready receipt; otherwise the
installer restarts the server with a fresh one-use URL and opens the browser. That restart is important: a failed
app may already have consumed the original token. The ready receipt is written beside the temporary server URL,
not inside Alta.app: writing inside a signed bundle invalidates its signature, even with ad-hoc signing. No remote web content/fonts, popups, webviews or permissions;
renderer sandbox and context isolation on, Node integration off. Frameless window: drag the top bar, Cmd-Q quits.

The app is currently an **installer shell**, not persistent chat. Its one-use URL expires with the installer;
subsequent conversations happen in OpenClaw. A future chat/settings shell must explicitly define a persistent
local service and authentication lifecycle rather than retaining this installer token.

## Checks

```sh
bash install/tests/onboarding.sh
bash install/tests/pipe-safe.sh
bash install/tests/engine-pin.sh
bash install/tests/flow.sh
python3.13 scripts/install/alta-bootstrap selftest
python3 views/galaxy/tests/test_alta_map.py
# With Playwright available on NODE_PATH, and Chrome installed:
node install/tests/onboarding-browser.cjs
```

Browser checks write all 15 step screenshots plus a mobile view to `.preview/`. Server tests use temporary homes
and exercise token replay, CSRF/Host checks, malformed choices, secret-key rejection, permission bits, merging,
workflow mapping, opt-out, no-TTY and idle timeout. Tests never run the full installer on the developer's Mac.
