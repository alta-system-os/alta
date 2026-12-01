# AGENTS.md: {{OWNER_SLUG}} OS repo

Rules for any agent working in this repo.

- This repo holds the owner's content: MANIFEST.yaml, alta.lock, skills mirror, automations export, private notes.
- Engine code lives in `~/alta_system/alta-system/engine`; never copy it here, never edit it from here.
- `private/` stays local (ignored by git, blocked by the hooks).
- Run `alta-os-check` before every commit.
