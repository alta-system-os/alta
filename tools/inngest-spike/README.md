# inngest-spike: self-hosted Inngest beside the Alta Engine (one-machine spike)

Opt-in, removable, `status = "draft"`. Design: `architecture/inngest-vs-openclaw.md` (project files). Question it
answers: can a local Inngest server carry Alta's long flows (waits of hours or days, experiments) next to the Engine,
at what RAM cost, without changing the Engine core?

## What runs (on the target Mac only: the test Mac `cedric-mac-mini`)

| piece | how | where |
|---|---|---|
| Inngest server 1.53.0 | LaunchAgent `ai.altasystem.inngest` → `bin/inngest-spike-server` → `inngest start` | 127.0.0.1:8288 (API + dashboard), :8289 connect gateway, :50052/:50053 gRPC, all loopback (see SOURCE.md, loopback shim); SQLite + queue snapshots in `~/.local/share/inngest/`; 4 queue workers |
| Worker (TypeScript, SDK 4.27.0) | LaunchAgent `ai.altasystem.inngest-worker` → `bin/inngest-spike-worker` → `node src/main.ts` | connect mode (outbound WebSocket to 127.0.0.1:8289, no port of its own); `serve` mode as a fallback (`echo serve > ~/.local/share/inngest-spike/mode`, then restart both agents: HTTP on 127.0.0.1:3939) |
| Bridge | LaunchAgent `ai.altasystem.inngest-bridge`, every 60 s → `inngest-bridge.py run` | reads `~/.local/share/events/journal-*.jsonl` from a byte cursor, forwards allowlisted types (`bridge-allowlist.txt`) to `POST 127.0.0.1:8288/e/<event key>`; Alta event id = Inngest event id (dedupe) |
| RAM probe | LaunchAgent `ai.altasystem.inngest-ram`, every 15 min → `inngest-ram.sh sample` | `~/.local/share/inngest-spike/ram.csv`: RSS of server and worker, mem_free_pct |

Keys: Keychain service `alta-inngest`, accounts `event-key` and `signing-key`, generated on the target Mac with
`openssl rand -hex 32` (fed to `security -i` on stdin), read at launch into the environment, never printed or put on a
command line.

### The spike functions (`worker/src/main.ts`)
- `spike-ritual` on `spike.ritual_started`: step `collect` → `step.waitForEvent("spike.owner_answered")`, same
  `ritual_id`, up to 48 h → `group.experiment("summary-style")` with `experiment.weighted({bullets: 50, prose: 50})`
  → step `record` writes `~/.local/share/inngest-spike/runs/<run id>.json` (variant, summary).
- `spike-ping` on `system.ping`: one step, a line in `~/.local/share/inngest-spike/pings.log`.

## Commands

```bash
tools/inngest-spike/scripts/deploy-mini.sh --apply              # from the main Mac: sync + selftest + install on cedric-mac-mini
tools/inngest-spike/scripts/install.sh --apply                  # on the target Mac itself (plan without --apply)
tools/inngest-spike/scripts/check.sh --live                     # read-only
tools/inngest-spike/scripts/spike-demo.sh start r1 mail calendar  # demo journal + demo overlay (never the owner's)
tools/inngest-spike/scripts/spike-demo.sh answer r1 "go"
tools/inngest-spike/scripts/spike-demo.sh ping                  # alta-event system.ping into the real journal
tools/inngest-spike/scripts/spike-demo.sh runs                  # runs, status, output (variant)
inngest-ram.sh summary --days 7                                 # median / p95 / max
tests/selftest.sh                                               # temp HOME, fake journal, fake Event API on 127.0.0.1
```

Stop and remove everything, in one command (data kept unless `--purge`):

```bash
tools/inngest-spike/scripts/install.sh --uninstall --purge --apply
```

From the main Mac: `scripts/deploy-mini.sh --uninstall --purge --apply`.

## Findings so far (2026-12-02, first run on the main Mac before the target moved to the mini)
- Server, worker (connect), bridge and RAM probe started; the app synced with both functions; the bridge forwarded
  a real `system.ping` and Inngest stored it under the Alta id.
- The run stayed `Scheduled` for over a minute and did not execute (connect mode, log level warn). To settle on the
  mini: `echo info > ~/.local/share/inngest-spike/log-level`, restart, read `logs/inngest.log`; if connect routing is
  the cause, switch to serve mode.
- `--host` does not cover the connect gateway and gRPC servers (wildcard binds): fixed locally by the loopback shim.
- `group.experiment()` on self-hosted: not yet observed (depends on the run executing).
