# Runbook: RAM pressure
Anomaly: `ram_low <free pct>`.
1. `operator-act status` → idle readings, heavy jobs, limits.
2. Below the start gate, above 20%: `operator-act hold-builds` (Alta Protocol starts no new job); card comment.
3. Below 20% (firm brake, R-016): `operator-act brake` → pauses the local job and unloads Ollama. Nothing else.
4. A local LLM running next to WhisperX or ffmpeg (firm guard): `operator-act brake`, incident card (P0), tell the owner.
5. Back above the gate for two pulses: `operator-act release-builds`.
Never: kill a Claude session, WhisperX started by the owner's voice note, or any process not listed as a heavy job.
