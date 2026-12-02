---
name: mail-calendar
description: Read the owner's Gmail and Google Calendar, write drafts and add events, through the alta-google MCP tools. Use for anything about email, inbox, replies, meetings, schedule, agenda, availability.
---

# Mail and calendar (alta-google)

The owner's Gmail and Google Calendar are reached through the MCP server `alta-google`, the same for every model.
Tools: `google_status`, `gmail_search`, `gmail_read`, `gmail_draft`, `calendar_events`, `calendar_create`.

Rules:
- Reading is free: search, read, list events, summarize, prepare.
- Nothing leaves without the owner's yes. `gmail_draft` only saves a draft; say it is a draft and where to find it
  (Gmail, Drafts). There is no send tool. `calendar_create` adds to the owner's own calendar and invites nobody.
- Never paste mail content into another channel or tool the owner did not ask for.
- If a tool says Google is not connected or access was revoked, tell the owner in one line and give the fix:
  `alta-google connect` (or `alta-google connect --write` for drafts and new events).

Useful searches: `is:unread newer_than:1d`, `from:<name>`, `subject:<word>`, `has:attachment`, `is:starred`.
Times: `calendar_events` takes `days` (1 to 31) or `start`/`end` in ISO; `calendar_create` takes `2026-12-02` (all day)
or `2026-12-02T14:00` (local time zone).
