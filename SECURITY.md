# Security policy

Alta System OS runs with your user's permissions on your Mac and drives AI agents that can run commands. We take
reports seriously.

## Reporting a vulnerability

Please **do not open a public issue**. Report privately through GitHub:
**Security** tab of this repository → **Report a vulnerability** (private vulnerability reporting).

Include what you found, how to reproduce it, and the impact you see. We aim to acknowledge within 3 working days and
to agree a fix and disclosure date with you.

## Supported versions

Only the latest release (the commit pinned in `install.sh`, `ENGINE_SHA_RELEASE`) receives fixes.

## Scope

In scope: `install.sh`, `alta-bootstrap` and everything else in this repository, including the exec approval floor
for agents (`agents/EXEC-APPROVALS-FLOOR.md`) and the Reviewer's merge allowlist.

Out of scope here (report upstream): OpenClaw, Claude Code, gbrain, Homebrew packages and other third-party software.
