# google

Gmail and Google Calendar for every agent of Alta System, whatever the model (Claude, Ollama, Codex) and whatever the
Anthropic account. No claude.ai connector, no Alta server: the Mac talks to Google directly, through
[gog](https://github.com/openclaw/gogcli), the Google CLI of the OpenClaw project.

```
alta-google connect --email ADDR   # gog opens Google's consent page; read-only scopes (--write: Gmail modify + Calendar)
alta-google status [--live]        # state: ok | revoked | offline | missing | no_gog (exit 3 when not connected)
alta-google mail | events          # read-only listings for scripts (the briefing)
alta-google mcp                    # gog's MCP server on stdio, read-only, sending blocked
alta-google gog-args               # that gog command line as JSON
alta-google disconnect             # gog forgets the account (revoke at myaccount.google.com/permissions)
```

## How it works

- **gog does the Google side**: OAuth (Desktop client, loopback, PKCE), the refresh token in the macOS Keychain, the
  Gmail and Calendar APIs, and the MCP server.
- **alta-google is the Alta layer**: one account (`~/.config/alta/google/account.json`, address only, mode 600), the
  JSON the onboarding app and the briefing read, and the flags every agent gets:
  `gog --readonly -a ADDR --gmail-no-send --wrap-untrusted mcp --allow-tool gmail.*,calendar.*`.
- **Scopes**: `openid email gmail.readonly calendar.readonly` by default. `status` reports what was granted.
- **Nothing leaves without a yes**: no send tool, and gog refuses any write while `--readonly`.

`scripts/install.sh` installs gog (`brew install openclaw/tap/gogcli`) when missing, links the command into
`~/.local/bin` and registers `alta-google mcp` with OpenClaw (`mcp.servers.alta-google`), Claude Code (user scope) and
Codex (`~/.codex/config.toml`) when present.

## The OAuth client

gog needs a Google "Desktop app" client once. alta-google hands it one when gog has none (through stdin): `--client
FILE`, `$ALTA_GOOGLE_CLIENT`, `~/.config/alta/google/client.json`, then `config/client.json` bundled with a release
(never committed: `config/.gitignore`). Your own Google Cloud project needs the Gmail and Calendar APIs enabled and the
consent screen "In production" (in "Testing", Google expires refresh tokens after 7 days).

Google limits: Gmail scopes are restricted. Until the app passes Google's verification and the yearly CASA
assessment, users see an "unverified app" screen (Advanced, then continue) and the app is capped at 100 users.

## Tests

`tests/selftest.sh`: connect, status, mail, events, MCP flags, revoked token, wrong account, disconnect, against a fake
gog (`tests/fake-gog`) in a temp HOME. No Keychain, no network.
