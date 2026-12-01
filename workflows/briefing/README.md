# briefing (workflow briefing of alta-system/workflows)

Morning and bedtime A5 briefs and the morning podcast. Collect inputs, compose, render to PDF with headless Chrome,
deliver to the owner's tablet (reMarkable by default through the remarkable package, any `deliver` backend through
`BRIEFING_DELIVERY_TARGET`, e.g. the ipad workflow), watch for annotations. Skills `morning-briefing` and
`bedtime-briefing`. Was the package `alta-system/packages/briefing` v0.1.1 (archived 2026-11-28, R-058).

Owner parts never live here. They come from the owner's core repo (`$ALTA_OS_REPO`):
- `overlays/briefing/hooks.toml`: params (timezone, language, journal folder, score log...) and hook fillers
  (title, evening-trend, evening-log, passion-status, passion-log, evening-routine);
- `overlays/briefing/hooks/<cmd>`: the filler executables; `scripts/install.sh` links each as `~/.local/bin/<cmd>`;
- `overlays/briefing/<skill>.md`: the owner's layout, language and channel for each skill.

Hooks and params run through the Engine's `alta-hook` (`alta-hook run briefing <point>`, `alta-hook param briefing
<name>`); it finds this workflow's `module.toml` in the checkout's `alta-system/workflows/`.

    scripts/install.sh [--dry-run] [--no-skills]   # link commands + owner fillers, copy skills
    scripts/check.sh [--no-selftest]               # read-only
    zsh tests/selftest.sh                          # offline, temp HOME

Needs the remarkable package (rmapi), Chrome, claude (connectors). Optional tools: health-watch, people-digest,
plaud, sunrise, local-tts (podcast).
