---
name: bedtime-briefing
description: Daily bedtime briefing, evening recap, or night shift: day summary, blockers for overnight work, evening self-check + free writing, coach; A5 PDF on the owner's tablet.
---

# Bedtime briefing (workflow briefing)

Owner part first: read `$ALTA_OS_REPO/overlays/briefing/bedtime-briefing.md` (owner repo from `ALTA_OS_REPO`, else `os_repo` in `~/.config/alta/system.toml`). When it exists, it wins over this file on layout, sections, language, channel and owner records; this file gives the generic procedure.

## 1. Collect
- Title and folder first: `T=$(~/.local/bin/alta-hook run briefing title bedtime <YYYY-MM-DD>)`, `J=$(~/.local/bin/alta-hook param briefing journal_folder)`. reMarkable target: `~/.local/bin/rmapi ls "$J" | grep -F "$T"`; if today's brief is already there, do nothing and send nothing.
- Run `~/.local/bin/bedtime-collect.sh` (exec, timeout 300). It writes `~/.local/share/bedtime-briefing/<date>/inputs.md`: calendar today + tomorrow morning, mails needing a decision, git commits of the day (param `git_repos`), Plaud recordings and watch activity (optional tools), sunrise tomorrow, the owner's hook sections (`evening-trend`, `evening-routine`), daily note, open loops.
- Owner parts come only through hooks: `~/.local/bin/alta-hook run briefing <point> [args...]`; a failing hook leaves its section out, a record prints `FAIL briefing.<point> ...`. Owner values: `~/.local/bin/alta-hook param briefing <name>`.
- Add what the assistant did with the owner today: `sessions_list` (today) and `sessions_history`; gbrain `recall` since "today 00:00". Facts only.

## 2. Write `<date dir>/body.html`
- Language: param `language`. Default layout without an owner overlay: header, the day in at most 8 bullets, "Pour la nuit" (night questions from Workboard cards labelled `wait:<owner>`, at most 4, each answerable by oui/non), Demain (first line sunrise from the `## Sunrise tomorrow` input), a short coach block, `.foot` sources, then a page break and an evening check page with ruled lines for free writing.

## 3. Render and deliver
- `BRIEFING_DELIVERY_TARGET=$(~/.local/bin/alta-hook param briefing delivery_target) ~/.local/bin/briefing-render.sh <body.html> "$T" "$J"`; the output must be a PDF path, not `UPLOADFAIL`.
- Ping the owner on the channel named in the owner overlay: one line + the number of night questions.

## 4. Read the answers
- Pull: `~/.local/share/rmc-venv/bin/python ~/.local/bin/rm-pull-annotations.py "$J/$T" <tmpdir>` (or `ipad-deliver pull`); `NONE` = not synced yet, stay silent. Read `page-N.png` with `view_image` (copy into `~/.openclaw/media/inbound/` first).
- Self-scores go only through the owner's record hooks (`evening-log`, `passion-log`, ...): `OK ...` = recorded, `FAIL ...` = say so. Unreadable number: ask, never guess.
- Free writing is private: transcribe where the owner overlay says; never into gbrain or any shared surface.
- Night questions: each "oui" or written instruction becomes a Workboard card (`workboard_create`, status `ready`, labels `module:<id>` and `source:bedtime-<date>`, notes = task + constraints + source). No `night` label (R-042).
- Reply in 2-3 lines: scores logged, N cards created.

## 5. Night work (R-042)
- Unattended work is the Workboard dispatcher: internal cards only; no third-party contact, no irreversible action or spending, no external production, no protected-branch push outside the Reviewer flow, no secret, auth or scheduler change. Send nothing at night; the morning brief reports board activity since bedtime.
