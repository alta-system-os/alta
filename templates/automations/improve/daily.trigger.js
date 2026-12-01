// Architect · improve daily: condition trigger (module improve, R-057). One exec of alta-improve collect, which is
// read-only everywhere except its own state (~/.local/share/improve/). {{home}} is rendered at install (triggers do no
// ~ expansion; the Architect's allowlist matches the resolved alta-improve path).
// Fires only when collect reports open (undecided) signals > 0: a quiet day costs no model call. At most once per date.
const st = trigger.state || {};
const r = await exec({command: "{{home}}/.local/bin/alta-improve collect --json"});
const raw = typeof r === 'string' ? r : String((r && (r.aggregated ?? r.stdout)) ?? JSON.stringify(r));
const i = raw.lastIndexOf('{"date"');
let res;
try { res = JSON.parse(raw.slice(i < 0 ? raw.indexOf('{') : i)); } catch (e) { throw new Error('alta-improve collect unreadable: ' + raw.slice(0, 200)); }
const now = Date.now();
const base = {at: now, firedDate: st.firedDate || null,
              last: (res.date + ' open ' + res.signals + ' new ' + res.new + ' total ' + res.total
                     + ((res.warns || []).length ? ' warns ' + res.warns.length : '')).slice(0, 200)};
if (!(Number(res.signals) > 0)) return {fire: false, state: base};
if (st.firedDate === res.date) return {fire: false, state: base};
base.firedDate = res.date;
const warns = (res.warns || []).slice(0, 5).map(w => 'WARN ' + String(w).slice(0, 160));
return {fire: true, state: base,
        message: ['IMPROVE ' + res.date + ': ' + res.signals + ' open signals (' + res.new + ' first seen today, '
                  + res.total + ' total).'].concat(warns).join('\n')};
