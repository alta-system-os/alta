---
name: dji-ingest
description: When the owner connects the DJI camera or asks to import/transcribe DJI videos: copy a day's MP4s to data_collection, extract audio, transcribe+summarize via Plaud Web.
---

# DJI ingest: copy, audio, Plaud transcript + summary

Output layout, one folder per day, files side by side:
`~/alta_system/data_collection/dji/YYYY/YYYY-MM-DD/`
- `DJI_<ts>_<n>_D.MP4` video
- `DJI_<ts>_<n>_D.m4a` audio (stream copy, no re-encode)
- `DJI_<ts>_<n>_D.transcript.md` Plaud transcript
- `DJI_<ts>_<n>_D.summary.md` Plaud summary

## 1. Confirm scope
- Default day is today in the owner's time zone; use another day only when the owner names one.
- Only `.MP4` files; ignore `.LRF`, `.JPG`, `.WAV` and other DJI sidecars.
- When triggered by the DJI-connected watcher, use the Auto section below: run without asking (the owner wants detection → import → transcription → task summary with no prompt).

## Auto (watcher or "importe la DJI"): WhisperX first, Plaud in parallel (A/B)
The owner A/B tests transcription: WhisperX gives the fast answer, Plaud a second transcript and summary to compare.
0. Right after the copy (first `CLIP` line), start Plaud in parallel: spawn a hidden subagent that does sections 3-4 (upload the `.m4a` to Plaud Web, then the section 4 `plaud-pull.py --days 1` command (with `PLAUD_PULL_ROOT`) until `<clip>.transcript.md` and `<clip>.summary.md` exist; Plaud login page → report, never type a password). Do not wait for it before step 2-3.
1. `~/.local/bin/dji-auto.sh [YYYY-MM-DD]` (exec, timeout 7200, wait for the end): copies the day's MP4s, extracts audio, transcribes each new clip with WhisperX large-v3 locally into `<clip>.whisperx.md` (Plaud owns `<clip>.transcript.md` / `.summary.md`; never write those names yourself). Check the last line `END <ok> <failed>`; report every `COPYFAIL`/`AUDIOFAIL`/`WXFAIL`. No new clip (all `SKIP`, `END 0 0`) → send nothing.
2. For each new WhisperX transcript, write `<clip>.notes.md` next to it (French: 3-5 line summary, then `## Actions à mener`) and add the tasks to `~/alta_system/data_collection/dji/YYYY/YYYY-MM-DD/tasks.md` as `- [ ] <task> · <clip> · <owner if said>`. Only tasks the owner actually stated or clearly committed to; no invented ones.
   - First check the WhisperX text is in the spoken language: on music-heavy clips it can misdetect the language (Korean, Russian) and loop hallucinations ("다음 영상에서 만나요", "Sous-titres par…"). Then mark it unusable in the `.notes.md` and summarize from Plaud instead, because those loops look like content but carry none.
   - In setup or onboarding clips, list each remaining setup step stated for the person being set up as a task with that person as owner, because these steps were missed twice.
   - Before listing a task, check the daily notes, open-loops, backlog and the deployment playbook; mark items already done or tracked as such instead of re-asking.
3. Send the owner on their main channel (the chat bound to the main agent): number of clips and duration, then the numbered tasks you understood (one line each), and ask which ones to start ("Je commence lesquelles ? ex. 1, 3"). Start nothing before their answer. Validated tasks follow the normal flow (each becomes a Workboard card; the dispatcher runs internal ones under R-042); refused ones are struck in `tasks.md`.
4. The morning briefing's À faire reads `tasks.md` like the Plaud "Actions à mener".
5. Comparison, when the Plaud subagent returns: write `<clip>.ab.md` (French): transcript differences that change meaning (names, figures, misheard terms; quote both versions), tasks or ideas Plaud's summary caught that yours missed and the reverse, verdict per clip (which transcript is more faithful). Add tasks you missed to `tasks.md` and send the owner only those new tasks for validation (nothing if none). Append one line per clip to `~/alta_system/data_collection/dji/ab-log.md` (date, clip, duration, WhisperX vs Plaud verdict, what you missed) and turn any recurring miss into a rule in this step, so your own extraction improves.

## 2. Copy and extract audio
Run `~/.local/bin/dji-ingest.sh [YYYY-MM-DD]` with exec, `background=true`, long timeout (a day of 4K footage is 10-20 GB). It is idempotent: re-running skips copied files and existing audio.
- Check: each output line `CLIP <video> <audio> <status>`; `pending` clips still need Plaud. `COPYFAIL`/`AUDIOFAIL` lines must be reported.
- Never delete anything from the DJI card; the owner manages the card.

## 3. Upload audio to Plaud Web
- Browser tool, managed `openclaw` profile (headed; Plaud is signed in there), open `https://web.plaud.ai/`. If it lands on `/login`, ask the owner to sign in in that Chrome window; never type their password.
- Browser uploads only accept files directly in `~/.openclaw/media/inbound/`: `cp` the pending `.m4a` files there (no subfolder).
- Click **Add audio** > **Import audio**, then browser `upload` with `element: "input[type=file]"` and all staged paths in one call. Check with a screenshot that each file shows Uploading/Processing.
- In the owner's real Chrome (profile `user`, existing-session), `upload` rejects every path: it requires inbound, and Chrome MCP requires its workspace roots. Instead, serve the staged files from a temporary `127.0.0.1` HTTP server (CORS header `Access-Control-Allow-Origin: https://web.plaud.ai`) and, in the Import audio dialog, use `evaluate` to `fetch` them into `File` objects on `window` (start the fetch and return right away, then poll). Then assign them to `input[type=file]` through a `DataTransfer` and dispatch `change` once. If a "Duplicate file" dialog appears, the import already went through: click Cancel import. Kill the server afterwards.
- After upload, move the staged copies to `~/.Trash/`.

## 4. Pull transcript and summary next to the video
- Plaud transcribes and summarizes uploads within minutes. Run the plaud-pull skill: `PLAUD_PULL_ROOT=${ALTA_DATA_COLLECTION:-$HOME/alta_system/data_collection} python3 -I ~/.local/bin/plaud-pull.py --days 1` (package plaud-pull 0.2: without `PLAUD_PULL_ROOT` it files under its own default root, not the data collection); DJI-named recordings are filed next to their video automatically.
- If a clip comes back without transcript/summary, wait a few minutes and re-run (idempotent).
- Check: re-run `dji-ingest.sh` and confirm every clip shows `done`.

## 5. Report
Send the owner: clips processed, total duration, per-clip one-line summary, folder path, and any clip that failed with the reason.
