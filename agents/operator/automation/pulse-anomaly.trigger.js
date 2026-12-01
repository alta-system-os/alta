// Operator · pulse anomaly: condition trigger (module agent-operator). Read-only: one exec of operator-act. {{home}} is
// rendered at install (triggers do no ~ expansion; approvals match the resolved operator-act path).
// Fires only on a NEW pulse anomaly (pulse.py marks it new with its own 6 h dedup), and at most once per anomaly per
// 6 h here (state.seen). No model call when the system is healthy or nothing is new.
// Excluded: anomalies about the Operator itself (operator-run-missing, or its own automation failing): those wake
// main (pulse.py fallback), never the Operator (rule R-043: no holder watches itself).
// The exec runs under the operator agent's policy: operator-act is its only allowlisted binary (absolute path, no
// shell expansion).
const JOB = "Operator · pulse anomaly";
const DEDUPE_MS = 6 * 3600e3;
const st = trigger.state || {};
const r = await exec({command: "{{home}}/.local/bin/operator-act anomalies --json"});
const raw = typeof r === 'string' ? r : String((r && (r.aggregated ?? r.stdout)) ?? JSON.stringify(r));
const i = raw.indexOf('{');
let res;
try { res = JSON.parse(raw.slice(i)); } catch (e) { throw new Error('operator-act anomalies unreadable: ' + raw.slice(0, 200)); }
const now = Date.now();
const seen = {};
for (const [k, t] of Object.entries(st.seen || {})) if (now - t < DEDUPE_MS) seen[k] = t;
const fresh = [];
for (const a of (res.anomalies || [])) {
  if (!a.new) continue;
  const name = String(a.anomaly || '');
  if (name.startsWith('operator-run-missing') || a.target === JOB) continue;
  const key = (a.kind || 'unknown') + '|' + (a.kind === 'unknown' ? name : (a.target || ''));
  if (seen[key]) continue;
  seen[key] = now;
  fresh.push(a);
}
const base = {seen, at: now, pulse_ts: res.ts || null,
              last: (fresh.length ? 'FIRE ' + fresh.length : 'QUIET ' + (res.anomalies || []).length).slice(0, 100)};
if (!fresh.length) return {fire: false, state: base};
const lines = fresh.slice(0, 10).map(a => 'ANOMALY ' + (a.kind || 'unknown') + ' | ' + String(a.target || '-').slice(0, 120)
  + ' | runbook=' + (a.runbook || 'none') + ' | raw=' + String(a.anomaly || '').slice(0, 160));
return {fire: true, message: 'Pulse ' + (res.ts || '?') + ', new anomalies:\n' + lines.join('\n'), state: base};
