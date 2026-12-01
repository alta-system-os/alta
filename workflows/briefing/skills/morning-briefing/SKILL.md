---
name: morning-briefing
description: Daily morning briefing or when the owner asks for a briefing: AI news, calendar, important mail, systems, to-dos; A5 PDF on the owner's tablet + a one-line ping.
---

# Morning briefing (workflow briefing)

Owner part first: read `$ALTA_OS_REPO/overlays/briefing/morning-briefing.md` (owner repo from `ALTA_OS_REPO`, else `os_repo` in `~/.config/alta/system.toml`). When it exists, it wins over this file on page layout, sections, language, channel and owner records; this file gives the generic procedure. Without it, use the defaults below.

## 1. Collect
- Run `~/.local/bin/briefing-collect.sh` (exec, timeout 300). It writes `~/.local/share/morning-briefing/<date>/inputs.md`: sunrise, weather, AI headlines (`ai-news.py`, last 30h), Gmail + Google Calendar through headless Claude Code connectors (read-only), data-collection status, the owner's hook sections, and `~/.openclaw/workspace/memory/open-loops.md`.
- Owner parts come only through hooks: `~/.local/bin/alta-hook run briefing <point> [args...]` (points and contracts in the workflow's `module.toml` (alta-system/workflows/briefing)). A hook never fails the brief: a section is absent, a title falls back to its default, a record prints `FAIL briefing.<point> ...` (then tell the owner that item was not recorded). Owner values: `~/.local/bin/alta-hook param briefing <name>` (`journal_folder`, `timezone`, `language`, `delivery_target`).
- `NO_CALENDAR` in inputs: no Google Calendar connector yet; keep the Agenda section with one line saying so.
- Tasks: `openclaw workboard list --json`, cards labelled `wait:<owner>` (blocked or review), urgent first. Read the board, never memory.
- Optional tools, each skipped when its `~/.local/bin` command is missing: `people-digest.py` (networking), `health-receiver.py brief` (health lines).

## 2. Write `<date dir>/body.html`
- Language: param `language`. No em dashes. Default layout when the owner has no overlay: header (date, weather icon + temperature), News IA (3-6 items, one-line why each), Agenda, Mails qui comptent (sender names only, security alerts in `<span class="flag">`), Systèmes, À faire (`<ul class="ck">`, max 7, done-checked against today's notes and sessions before printing), a `.box` Focus line, `.foot` sources. Fit on 2 A5 pages; cut news first, never the to-dos.

## 3. Render and deliver
- Title: `T=$(~/.local/bin/alta-hook run briefing title morning <YYYY-MM-DD>)`. Folder: `J=$(~/.local/bin/alta-hook param briefing journal_folder)`.
- reMarkable target: before rendering, `~/.local/bin/rmapi ls "$J" | grep -F "$T"`; if it exists (manual early run), stop and send nothing; never overwrite a brief that may carry handwriting.
- `BRIEFING_DELIVERY_TARGET=$(~/.local/bin/alta-hook param briefing delivery_target) ~/.local/bin/briefing-render.sh <body.html> "$T" "$J"`; the output must be a PDF path, not `UPLOADFAIL`.
- Ping the owner on the channel named in the owner overlay: one line (brief delivered) + the Focus line + any security flag.

## 4. Read the handwritten replies
- When the owner says they annotated it: `~/.local/share/rmc-venv/bin/python ~/.local/bin/rm-pull-annotations.py "$J/$T" <tmpdir>` (reMarkable) or `~/.local/bin/ipad-deliver pull "$J" "$T" <tmpdir>` (iPad). `NONE` = not synced yet.
- Copy `page-N.png` into `~/.openclaw/media/inbound/` and read them with `view_image`. Check mark = done, strike-through = drop, handwriting = instruction or reply. Act, update `open-loops.md`, report in 3-5 lines.
- Journal text is private: never into gbrain, MEMORY.md or any shared surface.
- Owner records (scores and the like) go only through record hooks (`alta-hook run briefing <record point> ...`), as the owner overlay says. Unreadable number: ask, never guess.

## 5. Upkeep
- Remove finished items from `open-loops.md`; add open decisions the owner leaves pending.
