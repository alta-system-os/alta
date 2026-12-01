# sunrise (workflow)

Sunrise and sunset for the next wake-up at the owner's current place. Workflow `sunrise` of alta-system/workflows (formerly the tool repo `alta-system/tools/sunrise`, retired),
MANIFEST module `sunrise`. The morning and bedtime briefs and the morning podcast print its line.

## Interface
| Item | Value |
|---|---|
| Command | `~/.local/bin/sunrise.py [YYYY-MM-DD]` (link to this clone) |
| Default date | the next wake-up: today before noon (local time), else tomorrow |
| Output | one line: `SUNRISE <date> <HH:MM> sunset <HH:MM> place=<name> source=<phone\|config>`, or `SUNRISE_UNKNOWN <reason>` (exit 0 in both cases) |
| Place | the phone's location (`openclaw nodes location get --node <node> --json`) when a node is configured and answers; else the cached place file |
| Cache | `~/.local/share/bedtime-briefing/location.json` `{"name","lat","lon","tz"}` (`SUNRISE_LOCATION`); a phone fix rewrites it, keeping `tz` |
| Node | `SUNRISE_NODE`, else the owner param `node` (below), else none |
| Time zone | the place's `tz`, else the machine's local time |

Algorithm: NOAA solar position (zenith 90.833°), two refinement passes, no dependencies. Polar day or night gives
`SUNRISE_UNKNOWN polar day/night`.

## Owner values
The tool declares one param in `module.toml`: `node`, the OpenClaw node id of the phone. The owner sets it in
`overlays/sunrise/hooks.toml` of their core repo:

```toml
schema = 1
tool = "sunrise"

[params]
node = "<node id from: openclaw nodes list>"
```

`sunrise.py` reads it with `alta-hook param sunrise node`, passing this clone's parent directory in
`ALTA_TOOL_DIRS` so the Engine helper finds this `module.toml`. Check it with
`ALTA_TOOL_DIRS=<clone parent> alta-hook check sunrise`. No value (or no `alta-hook`): the cached place only.

## Install
It ships as the folder `sunrise/` (the client's clone of alta-system/workflows, pinned by the `alta-system/workflows`
entry of the owner's `alta.lock`). From that folder:

```
scripts/install.sh --dry-run     # show what it would do
scripts/install.sh               # link ~/.local/bin/sunrise.py
scripts/check.sh                 # read-only, offline; never refreshes the cache
```

`install.sh` never deletes: a regular file at the link path is moved to `~/.local/share/archive/<date>/sunrise/`.

## Tests
`tests/selftest.sh`: install and check in a temp HOME, then known sunrise times from a cached place, a phone fix
through a fake `openclaw` (cache rewrite), the node from a fake `alta-hook`, and the unknown cases. No network.

## Traps
- Running the command can rewrite the cache (phone fix), so a read-only check never runs it; `scripts/check.sh`
  only validates the cache file.
- A phone with location sharing off makes `openclaw nodes location get` fail; the cached place is used silently.
