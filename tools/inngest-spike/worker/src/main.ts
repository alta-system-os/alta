// Alta Inngest spike worker (Inngest SDK v4, connect mode, loopback only).
//
// Two functions:
//   spike-ritual  on spike.ritual_started: step "collect", then step.waitForEvent spike.owner_answered (same
//                 ritual_id, up to 48 h), then group.experiment "summary-style" with two weighted variants
//                 (bullets / prose), then "record" writes the run's outcome under ~/.local/share/inngest-spike/runs/.
//   spike-ping    on system.ping (forwarded from the alta-event journal by inngest-bridge.py): one step, one line.
//
// Rules of the spike: no secrets in code (the signing key comes from the environment, set by bin/inngest-spike-worker
// from the Keychain), no network beyond 127.0.0.1, no writes outside INNGEST_SPIKE_STATE. Event data is untrusted:
// it is copied as data, never executed or used as a path.
import { Inngest, experiment } from "inngest";
import { connect } from "inngest/connect";
import { serve } from "inngest/node";
import { createServer } from "node:http";
import { mkdirSync, appendFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { homedir } from "node:os";

const STATE = process.env.INNGEST_SPIKE_STATE || join(homedir(), ".local", "share", "inngest-spike");
const RUNS = join(STATE, "runs");
const WAIT = process.env.INNGEST_SPIKE_WAIT || "48h";

for (const v of ["INNGEST_BASE_URL", "INNGEST_CONNECT_GATEWAY_URL"]) {
  const u = process.env[v];
  if (u && !/^(https?|wss?):\/\/(127\.0\.0\.1|localhost|\[::1\])(:\d+)?(\/|$)/.test(u)) {
    console.error(`FAIL ${v} must be loopback`);
    process.exit(1);
  }
}

const inngest = new Inngest({ id: "alta-inngest-spike" });

type AltaEvent = { alta?: { id?: string; source?: string }; data?: Record<string, unknown> };
const safeId = (s: unknown) => String(s ?? "").replace(/[^A-Za-z0-9_.-]/g, "").slice(0, 80) || "unknown";

const ritual = inngest.createFunction(
  { id: "spike-ritual", triggers: [{ event: "spike.ritual_started" }] },
  async ({ event, step, group, runId }) => {
    const ev = event.data as AltaEvent;
    const ritualId = safeId(ev.data?.ritual_id);

    const collected = await step.run("collect", () => ({
      ritualId,
      altaEventId: ev.alta?.id ?? null,
      startedAt: new Date().toISOString(),
      items: Array.isArray(ev.data?.items) ? (ev.data!.items as unknown[]).slice(0, 20).map(String) : [],
    }));

    const answer = await step.waitForEvent("wait-owner-answer", {
      event: "spike.owner_answered",
      timeout: WAIT,
      if: "async.data.data.ritual_id == event.data.data.ritual_id",
    });
    const answered = answer !== null;
    const reply = answered ? String((answer.data as AltaEvent).data?.answer ?? "").slice(0, 500) : "";

    const { result: summary, variant } = await group.experiment("summary-style", {
      variants: {
        bullets: () =>
          step.run("compose-bullets", () =>
            [`Ritual ${ritualId}`, ...collected.items.map((i) => `- ${i}`), answered ? `- answer: ${reply}` : "- no answer (timed out)"].join("\n"),
          ),
        prose: () =>
          step.run("compose-prose", () =>
            `Ritual ${ritualId} gathered ${collected.items.length} item(s)` +
            (answered ? ` and the owner answered: ${reply}.` : `; the owner did not answer within ${WAIT}.`),
          ),
      },
      select: experiment.weighted({ bullets: 50, prose: 50 }),
    });

    await step.run("record", () => {
      mkdirSync(RUNS, { recursive: true, mode: 0o700 });
      const out = { runId, ritualId, answered, variant, summary, finishedAt: new Date().toISOString() };
      writeFileSync(join(RUNS, `${safeId(runId)}.json`), JSON.stringify(out, null, 1) + "\n", { mode: 0o600 });
      return { path: `runs/${safeId(runId)}.json` };
    });

    return { ritualId, answered, variant, summary };
  },
);

const ping = inngest.createFunction(
  { id: "spike-ping", triggers: [{ event: "system.ping" }] },
  async ({ event, step }) => {
    const ev = event.data as AltaEvent;
    return step.run("echo", () => {
      mkdirSync(STATE, { recursive: true, mode: 0o700 });
      const line = `${new Date().toISOString()} ${safeId(ev.alta?.id)} system.ping\n`;
      appendFileSync(join(STATE, "pings.log"), line, { mode: 0o600 });
      return { altaEventId: ev.alta?.id ?? null };
    });
  },
);

// Mode: connect (default; outbound WebSocket to the gateway on 127.0.0.1:8289, no port of our own) or serve
// (INNGEST_SPIKE_MODE=serve: HTTP on 127.0.0.1:3939/api/inngest, synced by the server's --sdk-url).
if (process.env.INNGEST_SPIKE_MODE === "serve") {
  const handler = serve({ client: inngest, functions: [ritual, ping] });
  createServer(handler).listen(3939, "127.0.0.1", () => console.log("OK worker serving on 127.0.0.1:3939/api/inngest"));
} else {
  const conn = await connect({
    apps: [{ client: inngest, functions: [ritual, ping] }],
    instanceId: "alta-spike-local",
    maxWorkerConcurrency: 4,
  });
  console.log(`OK worker connected (${conn.state})`);
  await conn.closed;
  console.log("OK worker closed");
}
