# Runbook: Gateway unhealthy or tailnet unreachable
Anomaly: `gateway_unhealthy` or `tailnet_down`.
1. `operator-act probe gateway` / `operator-act probe tailnet` → state and since when.
2. Tailnet down and the machine has no internet: nothing to repair; card comment, stop (the morning retry covers briefs).
3. Gateway degraded but answering (I am running, so it answers): incident card for main (P0) with the probe output.
   I do not restart the Gateway: it hosts my own session and a restart is an owner or main action.
4. Tell the owner if it lasts more than two pulses.
