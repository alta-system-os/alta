// Memory · state verify: condition trigger (module daemon-memory). Read-only: one exec of state-act.
// Fires only on a WARN/FAIL not seen in the last 24 h (state.seen). No model call when every collection is OK.
const DEDUPE_MS = 24 * 3600e3;
const st = trigger.state || {};
const r = await exec({command: "{{home}}/.local/bin/state-act verify --json"});
// state-act exits 1 on any FAIL: the exec result then appends an exit note (and stderr) after the JSON, so read
// stdout first and parse only from the first '{' to the last '}' (card 849431a3).
const raw = typeof r === 'string' ? r : String((r && (r.stdout ?? r.aggregated)) ?? JSON.stringify(r));
const i = raw.indexOf('{'), j = raw.lastIndexOf('}');
let res;
try { res = JSON.parse(raw.slice(i, j + 1)); } catch (e) { throw new Error('state-act verify unreadable: ' + raw.slice(0, 200)); }
const now = Date.now();
const seen = {};
for (const [k, t] of Object.entries(st.seen || {})) if (now - t < DEDUPE_MS) seen[k] = t;
const fresh = [];
for (const x of (res.results || [])) {
  if (x.level === 'OK') continue;
  const key = x.id + '|' + x.level + '|' + (x.issues || []).join(';').slice(0, 120);
  if (seen[key]) continue;
  seen[key] = now;
  fresh.push(x.level + ' ' + x.id + ': ' + (x.issues || []).join('; ').slice(0, 200));
}
const base = {seen, at: now, last: (fresh.length ? 'FIRE ' + fresh.length : 'QUIET').slice(0, 60)};
if (!fresh.length) return {fire: false, state: base};
return {fire: true, message: 'state-act verify, new findings:\n' + fresh.slice(0, 15).join('\n'), state: base};
