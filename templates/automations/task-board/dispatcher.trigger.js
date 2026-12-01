// Task board · dispatcher: condition trigger (module task-board). Read-only: one exec of task-dispatch.py.
// Fires on OK (a card to start), on REVIEW (review cards to hand to the Reviewer, R-054) or PULSE_STALE (watchdog of the
// hourly pulse, takes precedence). NONE / SKIP without REVIEW (gate closed, no slot, backoff 5/10/20/60 min after failed
// runs of this job) -> no model call. The same REVIEW line is not re-fired within 30 min (the per-head hand-off comments
// are the real dedup; this covers the gap before they are written).
const st = trigger.state || {};
const r = await exec({command: "$HOME/.local/bin/task-dispatch.py next --json --watch-pulse --backoff-job 'Task board · dispatcher'"});
const raw = typeof r === 'string' ? r : String((r && (r.stdout ?? r.aggregated)) ?? JSON.stringify(r));
const i = raw.indexOf('{');
let res;
try { res = JSON.parse(raw.slice(i)); } catch (e) { throw new Error('task-dispatch unreadable: ' + raw.slice(0, 200)); }
if (res.marker === 'FAIL') throw new Error('task-dispatch FAIL: ' + (res.reason || ''));
const now = Date.now();
const rv = (res.review && res.review.marker) || null;
const base = {last: (res.marker + ' ' + (res.reason || (res.card && res.card.id) || '')).slice(0, 300), at: now,
              backoff: res.backoff || null, pulse: st.pulse || null, review: st.review || null,
              reviewLast: rv || (res.review && res.review.reason) || null};
if (res.marker === 'PULSE_STALE') {
  const p = st.pulse || {};
  if (p.reason === res.reason && now - (p.at || 0) < 3600e3) return {fire: false, state: base};
  return {fire: true, message: 'PULSE_STALE ' + res.reason, state: Object.assign({}, base, {pulse: {reason: res.reason, at: now}})};
}
const lines = [];
let state = base;
if (rv) {
  const prev = st.review || {};
  if (!(prev.marker === rv && now - (prev.at || 0) < 1800e3)) {
    lines.push(rv);
    state = Object.assign({}, base, {review: {marker: rv, at: now}});
  }
}
if (res.marker === 'OK') {
  const c = res.card;
  lines.push('OK ' + c.id + ' ' + c.agentId + ' ' + c.priority + ' | ' + String(c.title || '').slice(0, 200));
}
if (!lines.length) return {fire: false, state: state};
return {fire: true, message: lines.join('\n'), state: state};
