// Architect · improve monthly: condition trigger (module improve, R-057). Refreshes today's collect (alta-improve collect,
// read-only except its own state) so the pass reads fresh 7-day counts, then always fires, once per date.
const st = trigger.state || {};
const r = await exec({command: "{{home}}/.local/bin/alta-improve collect --json"});
const raw = typeof r === 'string' ? r : String((r && (r.aggregated ?? r.stdout)) ?? JSON.stringify(r));
const i = raw.lastIndexOf('{"date"');
let res;
try { res = JSON.parse(raw.slice(i < 0 ? raw.indexOf('{') : i)); } catch (e) { throw new Error('alta-improve collect unreadable: ' + raw.slice(0, 200)); }
const base = {at: Date.now(), firedDate: st.firedDate || null,
              last: (res.date + ' open ' + res.signals + ' total ' + res.total).slice(0, 200)};
if (st.firedDate === res.date) return {fire: false, state: base};
base.firedDate = res.date;
return {fire: true, state: base,
        message: 'IMPROVE-MONTHLY ' + res.date + ': ' + res.signals + ' open signals, ' + res.total + ' seen today.'};
