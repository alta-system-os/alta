# ARCHITECTURE.md: {{OWNER_SLUG}} OS repo

- **Owner layer** (this repo): MANIFEST.yaml (what runs on this machine and why), alta.lock (pinned shared repos),
  skills/ and automations/ mirrors, owner decisions.
- **Alta System OS** (`github.com/alta-system-os/alta`): generic tools (alta-os-check, alta-lock, alta-backup, personal agent repo
  tools, gbrain helpers) and the five core agents' templates (`agents/<id>/`). A core agent has no repo of its own:
  its owner overlay (fillers) lives in this repo under `agents/<id>/`. They find this repo through `~/.config/alta/system.toml` (`os_repo`, `owner`).
