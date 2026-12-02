// Operator · disk cleanup: condition trigger (module agent-operator). One exec of operator-act per hour; the script
// itself decides when to act (inside disk.window, once a night) and deletes only the safe class, each path passed by
// the Guardian veto. {{home}} is rendered at install (triggers do no ~ expansion).
// Fires (one model turn) only when the night's proposal holds items not asked in the last 7 days, or once a day when
// the run failed. No model call on a quiet night: the deletions are a ledger line (operator/actions.jsonl).
const ASK_AGAIN_MS = 7 * 86400e3;
const st = trigger.state || {};
const r = await exec({command: "{{home}}/.local/bin/operator-act disk-clean --nightly --json"});
const raw = typeof r === 'string' ? r : String((r && (r.aggregated ?? r.stdout)) ?? JSON.stringify(r));
const i = raw.indexOf('{');
let res;
try { res = JSON.parse(raw.slice(i)); } catch (e) { throw new Error('operator-act disk-clean unreadable: ' + raw.slice(0, 200)); }
const now = Date.now();
const day = new Date(now).toISOString().slice(0, 10);
const asked = {};
for (const [k, t] of Object.entries(st.asked || {})) if (now - t < ASK_AGAIN_MS) asked[k] = t;
const base = {asked, at: now, failDay: st.failDay || null, last: String(res.marker || '?') + ' ' + String(res.text || '').slice(0, 90)};
if (res.marker === 'SKIP') return {fire: false, state: base};
if (res.marker === 'FAIL' || res.marker === 'ESCALATE') {
  if (st.failDay === day) return {fire: false, state: base};
  return {fire: true, state: Object.assign(base, {failDay: day}),
          message: 'Disk cleanup ' + res.marker + ': ' + String(res.text || '').slice(0, 300)};
}
const items = ((res.proposal || {}).items) || [];
const fresh = items.filter(x => !asked[x.path + '|' + x.why]);
if (!fresh.length) return {fire: false, state: base};
for (const x of items) asked[x.path + '|' + x.why] = now;
const lines = items.map(x => x.n + ' | ' + x.size + ' | ' + String(x.path).slice(0, 120) + ' | ' + String(x.why).slice(0, 160));
return {fire: true, state: base,
        message: 'Disk cleanup ' + String(res.text || '').slice(0, 300) + '\nProposal ' + res.proposal.id + ':\n' + lines.join('\n')};
