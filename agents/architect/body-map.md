# Body/brain map of Alta System

Status: approved by the owner 2026-11-24 09:18. One of the three views of one
system (charter §9): **Galaxy** = what exists and runs (daily view); **Body** = function and wiring (who does what, who is
in charge, how parts connect); **Cycles** = maintenance and long-term stability (TCM clock, five elements, lunar rhythms).
Per-module mapping: `architect/views.yaml` (owner OS repo). Why decisions sit in the basal ganglia: design source in the owner addendum `architect/owner.md`.

| Body / brain | Function | Alta System |
|---|---|---|
| Senses (eyes, ears, skin) | perceive | devices and collectors: recorders, cameras, tablets and wearables (the owner's devices: owner addendum), `data-collection-sort`, data receivers, network collect, ai-news / model watch |
| Thalamus | relay and filter what reaches awareness | Gateway channel routing, smart DND (Alta Notification) |
| Hippocampus | episodic memory, consolidation in sleep | short-term memory (daily notes) + Memory Dreaming 03:00 |
| Neocortex | long-term semantic memory | gbrain, knowledge_base, library |
| Basal ganglia | habits, cached action values | **decision cache** |
| Prefrontal cortex | deliberation, planning, re-evaluation | main agent reasoning; renewal tests (model-based check) |
| Cerebellum | fine-tuned automatic correction | Alta Protocol self-tuning limits (error → one step) |
| Brainstem / hypothalamus | vital regulation, homeostasis | pulse.py (hourly vitals), RAM brake, LaunchAgents keepalive |
| Autonomic nervous system | sympathetic = act, parasympathetic = rest | day automations vs the night window (Water / RESERVE) |
| Immune system | detect and remove what does not belong | operator (planned), gbrain-serve-reaper, secret guards, alta-os-check |
| Liver | detox, storage, planning (TCM: Liver plans) | backups (3-2-1), heavy-job queue 01-03 |
| Kidneys | filter, reserves | retention pass, archive before purge, budget/credit policy |
| Heart / circulation | move resources everywhere | Gateway, sessions_send, Alta Protocol fleet (jobs to other machines) |
| Mouth / voice | speak | briefings, podcast (TTS), Talk, Alta app |
| Hands | act on the world | node commands, exec, the Alta app on the phone |
| Prefrontal "executive" + conscience | review, rules | Reviewer (merge gate, reviews), Architect (rules registry, conventions) |
| Sleep | consolidate, repair | night window: Dreaming, Alta Protocol builds, backups, unattended Workboard cards (R-042, no night shift) |

## Wiring (how the organs connect)
- Senses → thalamus (routing, DND) → hippocampus (daily notes) → sleep (Dreaming) → neocortex (gbrain).
- Basal ganglia (decision cache) answer "which option" without deliberation; the prefrontal cortex (main agent, renewal
  tests) re-evaluates only on expiry or surprise.
- Cerebellum (self-tuning) corrects limits from the night's error; brainstem (pulse, RAM brake) keeps vitals.
- Immune (operator, reaper, alta-os-check) removes what does not belong; the executive (Reviewer) weighs creation against its design, which the Architect writes.
- Heart (Gateway, Alta Protocol fleet) moves work to where there is capacity.
