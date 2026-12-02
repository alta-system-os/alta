// Daemon · rhythm: condition trigger (module rhythms). One exec of alta-rhythm due (no model, no network).
// Fires when a checkpoint is due (today's local date, or the last 36 h), has no record yet and its skill is installed.
// Once per event and checkpoint; a run that left no record is tried once more after 6 h, then left to the owner.
const st = trigger.state || {};
const r = await exec({command: "{{home}}/.local/bin/alta-rhythm due --json"});
const raw = typeof r === 'string' ? r : String((r && (r.stdout ?? r.aggregated)) ?? JSON.stringify(r));
const i = raw.indexOf('{'), j = raw.lastIndexOf('}');
let res; try { res = JSON.parse(raw.slice(i, j + 1)); } catch (e) { throw new Error('alta-rhythm due unreadable: ' + raw.slice(0, 200)); }
const now = Date.now(), fired = {};
for (const [k, v] of Object.entries(st.fired || {})) if (v && now - v.at < 4 * 86400000) fired[k] = v;   // 4 days kept
const go = [], missing = [];
for (const e of res.due || []) {
  for (const s of e.pending || []) {
    const f = fired[e.id + '/' + s];
    if (!f || (f.n < 2 && now - f.at > 6 * 3600000)) go.push({event: e.id, label: e.label, at: e.at, skill: s});
  }
  for (const s of e.missing || []) missing.push(s);
}
for (const g of go) { const k = g.event + '/' + g.skill; fired[k] = {at: now, n: ((fired[k] || {}).n || 0) + 1}; }
const state = {at: now, fired, last: (res.date + ' ' + (go.length ? 'FIRE ' + go.map(g => g.skill).join(',') : 'QUIET')
               + (missing.length ? ' no-skill ' + missing.join(',') : '')).slice(0, 200)};
if (!go.length) return {fire: false, state};
return {fire: true, state, message: 'RHYTHM ' + res.date + ' (' + res.line + ')\n'
        + go.map(g => '- ' + g.skill + ' for ' + g.event + ' (' + g.label + ', ' + g.at + ')').join('\n')};
