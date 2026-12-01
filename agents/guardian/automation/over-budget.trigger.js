// Guardian · operator over budget: condition trigger (module agent-guardian). Read-only: one exec of guardian-act.
// Fires when pulse.py's status.json reports escalation.budget.over, at most once per 6 h (state.fired_at).
// No model call while the Operator is within budget. The exec runs under the guardian agent's policy: guardian-act is
// its only allowlisted binary (absolute path, no shell expansion). Never a brake: the cap itself is enforced by
// pulse.py (and the Operator's own act script) whether or not this fires. guardian-act ledgers status only when the
// warning set changes, so this 10-min poll adds no ledger line while the warnings stay the same (clean or not).
const DEDUPE_MS = 6 * 3600e3;
const st = trigger.state || {};
const r = await exec({command: "{{home}}/.local/bin/guardian-act status --json --no-board"});
const raw = typeof r === 'string' ? r : String((r && (r.aggregated ?? r.stdout)) ?? JSON.stringify(r));
const i = raw.indexOf('{');
let res;
try { res = JSON.parse(raw.slice(i)); } catch (e) { throw new Error('guardian-act status unreadable: ' + raw.slice(0, 200)); }
const s = res.status_json || {};
const b = s.operator_budget || {};
const now = Date.now();
const base = {fired_at: st.fired_at || 0, at: now, pulse_ts: s.ts || null,
              last: (b.over ? 'OVER ' : 'OK ') + (b.count ?? '?') + '/' + (b.max ?? '?')};
if (!s.available || s.stale) return {fire: false, state: Object.assign(base, {last: 'STATUS-STALE'})};
if (!b.over || now - (st.fired_at || 0) < DEDUPE_MS) return {fire: false, state: base};
base.fired_at = now;
return {fire: true, state: base,
        message: 'Operator budget over at pulse ' + (s.ts || '?') + ': wakes ' + b.count + '/' + b.max
                 + ', tokens ' + b.tokens + '/' + b.max_tokens + ' over ' + b.window_h + ' h.'};
