# google

Gmail and Google Calendar for every agent of Alta System, whatever the model (Claude, Ollama, Codex) and whatever the
Anthropic account. No claude.ai connector, no Alta server: the Mac talks to Google directly.

```
alta-google connect [--write]   # opens Google's consent page; --write adds drafts and new events
alta-google status [--live]     # state: ok | revoked | offline | no_token | missing | no_client (exit 3 when not connected)
alta-google mail | events       # read-only listings for scripts (the briefing)
alta-google mcp                 # MCP server on stdio
alta-google disconnect          # revokes at Google, removes the Keychain item
```

## How it works

- **OAuth**: a Google "Desktop app" client, loopback redirect on `127.0.0.1:<random port>`, PKCE (S256), `state` checked.
- **Tokens**: the refresh token is in the macOS Keychain, service `ai.altasystem.google`, account = the Google address,
  written through `security -i` (never on a command line). Access tokens stay in memory. `~/.config/alta/google/`
  holds `client.json` and `account.json` (address, granted scopes, state), both mode 600, no token.
- **Scopes**: `openid email gmail.readonly calendar.readonly` by default; `--write` adds `gmail.compose` (drafts) and
  `calendar.events`. Google lets the owner untick some: `status` reports what was granted.
- **Nothing leaves without a yes**: there is no send tool. Drafts are saved, not sent; events invite nobody.

MCP tools: `google_status`, `gmail_search`, `gmail_read`, `gmail_draft`, `calendar_events`, `calendar_create`.
`scripts/install.sh` links the command into `~/.local/bin` and registers `alta-google mcp` with OpenClaw
(`mcp.servers.alta-google`), Claude Code (user scope) and Codex (`~/.codex/config.toml`) when present.

## The OAuth client

Order: `--client FILE` (copied to the config dir), `$ALTA_GOOGLE_CLIENT`, `~/.config/alta/google/client.json`, then
`config/client.json` bundled with a release (never committed: `config/.gitignore`). To use your own Google Cloud
project: APIs Gmail and Calendar enabled, OAuth consent screen published "In production" (in "Testing", Google
expires refresh tokens after 7 days), client type Desktop app, then `alta-google connect --client client_secret_….json`.

Google limits: Gmail scopes are restricted. Until the app passes Google's verification and the yearly CASA
assessment, users see an "unverified app" screen (Advanced, then continue) and the app is capped at 100 users.

## Tests

`tests/selftest.sh`: the whole flow (connect, status, mail, events, MCP, revoke, disconnect) against a stub of Google
on loopback, in a temp HOME with a file token store. No Keychain, no network.
