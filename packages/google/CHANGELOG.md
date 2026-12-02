# Changelog

## 0.2.1 (2026-12-02)
A fresh Mac has no OAuth client: `connect` now fetches Alta's Desktop client once from
`https://os.altasystem.ai/api/google-client` (override: `$ALTA_GOOGLE_CLIENT_URL`, https only) into
`~/.config/alta/google/client.json` (600) and hands it to gog. The client never lives in git.

## 0.2.0 (2026-12-02)
Built on gog (openclaw/gogcli) instead of our own OAuth and API code: gog keeps the token in the Keychain and serves the
MCP tools; alta-google keeps the same commands and JSON, adds `connect --email`, `gog-args`, and starts gog read-only
with sending blocked and fetched text marked untrusted. install.sh installs gog with Homebrew.

## 0.1.0 (2026-12-02)
First release: `alta-google` connect/status/disconnect/mail/events/mcp, OAuth loopback + PKCE, Keychain token,
MCP tools (read mail, drafts, read and add events), registration with OpenClaw, Claude Code and Codex.
