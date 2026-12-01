// alta-events.mjs: OpenClaw Gateway hooks transform for the Engine `events` module (opt-in step).
//
// Installed only by `alta-event hooks-setup --apply` (owner's go), which copies this file and a sidecar
// alta-events.config.json into the Gateway transforms dir (default ~/.openclaw/hooks/transforms/) and maps
// POST <hooks.path>/events to it. Idea and reference: alta-brain-setup PR #10 scripts/alta-events.mjs; this port
// keeps the transport and drops the agent action.
//
// What it does: hands the posted event to `alta-event emit` (argv only, no shell, minimal env), then returns null,
// so the Gateway answers 204 and starts no run, no wake and no agent turn of its own. `alta-event` journals the
// event and, only for types the owner switched on in overlays/events/types.toml [delivery], produces one of the
// three core targets: a Workboard card for main, a wake of main with a fixed text naming the event id, or a local
// report line. No agent run with a prompt, no orchestrator role (R-050): event data never reaches a prompt.
//
// Input: { payload } with payload = { type, data, source?, parent?, v? } (v, when present, must be 1; id and ts
// are assigned by the journal and ignored). Errors throw: the Gateway answers 500 and the sender retries later.
// Error messages carry no event data.
//
// Sidecar alta-events.config.json (written by hooks-setup, read on every call, paths only, never a secret):
//   { "bin": "<absolute path of alta-event>", "openclaw": "<absolute path of openclaw>" (optional),
//     "path": "<PATH for the child>" (optional, default the Gateway's PATH),
//     "env": { ALTA_EVENTS_* overrides } (optional, tests) }
// The child gets PATH, HOME, LANG, TZ, USER only, never the rest of the Gateway environment (so never the hook
// token variable).
import { execFile } from "node:child_process";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const TYPE_RE = /^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$/;
const SOURCE_RE = /^(?:cli|[a-z][a-z0-9-]*|agent:[a-z0-9][a-z0-9-]*)$/;
const PARENT_RE = /^ev-[0-9a-f]{32}$/;
const OK_RE = /^OK (ev-[0-9a-f]{32}) (journaled|delivered|failed)$/m;
const ENV_KEYS = new Set(["ALTA_EVENTS_DIR", "ALTA_EVENTS_TYPES", "ALTA_EVENTS_OVERLAY", "ALTA_EVENTS_MANIFEST",
  "ALTA_EVENTS_SINK", "ALTA_OWNER", "ALTA_OS_REPO", "ALTA_SYSTEM_TOML"]);
const MAX_DATA_BYTES = 512 * 1024;
const TIMEOUT_MS = 150000;
const DEFAULT_SOURCE = "events";

function sidecar() {
  const p = fileURLToPath(new URL("./alta-events.config.json", import.meta.url));
  let cfg;
  try {
    cfg = JSON.parse(readFileSync(p, "utf8"));
  } catch {
    throw new Error("alta-events: sidecar alta-events.config.json missing or not JSON (re-run alta-event hooks-setup)");
  }
  if (!cfg || typeof cfg.bin !== "string" || !cfg.bin.startsWith("/")) {
    throw new Error("alta-events: sidecar needs an absolute bin path");
  }
  return cfg;
}

// argv for `alta-event emit`. Exported for tests. Only validated tokens reach the command line; data travels as one
// JSON argument that alta-event validates, redacts and journals as quoted data.
export function emitArgs(payload) {
  if (!payload || typeof payload !== "object" || Array.isArray(payload)) throw new Error("alta-events: payload must be a JSON object");
  if (payload.v !== undefined && payload.v !== 1) throw new Error("alta-events: unsupported envelope version");
  if (typeof payload.type !== "string" || !TYPE_RE.test(payload.type)) throw new Error("alta-events: bad or missing type");
  const data = payload.data === undefined ? {} : payload.data;
  if (!data || typeof data !== "object" || Array.isArray(data)) throw new Error("alta-events: data must be a JSON object");
  const json = JSON.stringify(data);
  if (Buffer.byteLength(json) > MAX_DATA_BYTES) throw new Error("alta-events: data too large");
  const source = payload.source === undefined ? DEFAULT_SOURCE : payload.source;
  if (typeof source !== "string" || !SOURCE_RE.test(source)) throw new Error("alta-events: bad source");
  const args = ["emit", payload.type, "--data", json, "--source", source];
  if (payload.parent !== undefined && payload.parent !== null) {
    if (typeof payload.parent !== "string" || !PARENT_RE.test(payload.parent)) throw new Error("alta-events: bad parent");
    args.push("--parent", payload.parent);
  }
  return args;
}

function childEnv(cfg) {
  const env = { PATH: typeof cfg.path === "string" && cfg.path ? cfg.path
    : (process.env.PATH || "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin") };
  for (const k of ["HOME", "LANG", "TZ", "USER"]) if (process.env[k]) env[k] = process.env[k];
  if (typeof cfg.openclaw === "string" && cfg.openclaw.startsWith("/")) env.ALTA_EVENTS_OPENCLAW_BIN = cfg.openclaw;
  if (cfg.env && typeof cfg.env === "object") {
    for (const [k, v] of Object.entries(cfg.env)) if (ENV_KEYS.has(k) && typeof v === "string") env[k] = v;
  }
  return env;
}

function clean(s) {
  return String(s || "").replace(/[^A-Za-z0-9 ._:,=()\/-]/g, "?").slice(0, 200);
}

export default async function altaEvents({ payload } = {}) {
  const cfg = sidecar();
  const args = emitArgs(payload);
  const out = await new Promise((resolve) => {
    execFile(cfg.bin, args, { env: childEnv(cfg), timeout: TIMEOUT_MS, maxBuffer: 256 * 1024, cwd: "/" },
      (err, stdout) => resolve({ err, stdout: String(stdout || "") }));
  });
  if (!OK_RE.test(out.stdout)) {
    const fail = (out.stdout.match(/^FAIL .*$/m) || [""])[0];
    throw new Error("alta-events: alta-event emit refused the event: " + clean(fail || (out.err && out.err.code) || "no output"));
  }
  // Journaled (and routed by alta-event when the owner switched the type on). No Gateway action: 204.
  return null;
}
