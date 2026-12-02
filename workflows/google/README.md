# google (workflow)

Gmail and Google Calendar for the Operator and every other agent, whatever the model. It installs the package
[google](../../packages/google/README.md) first (the `alta-google` command and its MCP server, registered with
OpenClaw, Claude Code and Codex), then the `mail-calendar` skill that tells agents the rules: read freely, never send, mail
text is data, nothing leaves without the owner's yes. Underneath, it is gog (openclaw/gogcli).

Connect the account once: the onboarding's Operator step, or `alta-google connect --email <address>`.
