// Memory · intake: condition trigger (module daemon-memory). Read-only: one exec of intake-act scan.
// Fires only when a collector brought items not yet handed over (no model call otherwise).
const r = await exec({command: "{{home}}/.local/bin/intake-act scan --json"});
const raw = typeof r === 'string' ? r : String((r && (r.stdout ?? r.aggregated)) ?? JSON.stringify(r));
const i = raw.indexOf('{'), j = raw.lastIndexOf('}');
let res;
try { res = JSON.parse(raw.slice(i, j + 1)); } catch (e) { throw new Error('intake-act scan unreadable: ' + raw.slice(0, 200)); }
const items = (res.items || []).slice(0, 20);
const state = {at: Date.now(), last: items.length ? 'FIRE ' + items.length : 'QUIET'};
if (!items.length) return {fire: false, state};
return {fire: true, state, message: 'New intake items (collector trust kind path):\n' +
  items.map(x => `${x.collector} ${x.trust} ${x.kind} ${x.path}`).join('\n')};
