// Daemon · night consolidation: condition trigger (module daemon-memory). One exec of intake-act consolidate.
// Fires only when there is something to promote to long-term memory (no model call otherwise).
const r = await exec({command: "{{home}}/.local/bin/intake-act consolidate --json"});
const raw = typeof r === 'string' ? r : String((r && (r.stdout ?? r.aggregated)) ?? JSON.stringify(r));
const i = raw.indexOf('{'), j = raw.lastIndexOf('}');
let res; try { res = JSON.parse(raw.slice(i, j + 1)); } catch (e) { throw new Error('intake-act consolidate unreadable: ' + raw.slice(0, 200)); }
const n = (res.promote || []).length + (res.habits || []).length;
const state = {at: Date.now(), last: n ? 'FIRE ' + n : 'QUIET', archived: (res.archived || []).length};
if (!n) return {fire: false, state};
return {fire: true, state, message: 'Night consolidation: ' + (res.promote || []).length + ' digest(s) to promote, ' + (res.habits || []).length + ' habit(s):\n' + (res.promote || []).slice(0, 30).map(x => x.digest).join('\n') + ((res.habits || []).length ? '\nHabits: ' + res.habits.map(h => h.pattern + ' x' + h.count).join('; ') : '')};
