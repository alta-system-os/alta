#!/usr/bin/env python3
"""task-dispatch.py next [--json] [--board ID] [--max-night 4] [--max-day 1] [--backoff-job NAME|ID] [--watch-pulse] [--no-review]
                 | review [--json] | review-stale [--hours 24] | check [--agents-file F] [--template F] | selftest

Task board dispatcher (module task-board). Read-only: picks the next Workboard card that may start now and prints
one marker line. It never claims, moves, spawns or writes anything; the automation "Task board · dispatcher" acts on
the marker.

Boards (plan 2026-11-24-task-board.md section 2.1, card d2a86235): every mode reads only the agents' board and passes
it explicitly (`workboard list --json --board <id>`), because `workboard list` without --board returns the cards of
every board; a card's board is read from metadata.automation.boardId (absent = default). So a card on the owner's own
board is never started or handed to review. Ids from lib/alta_owner.task_boards: lifecycle.json task_board.boards
{agents, owner} when recorded (alta-bootstrap M2), else `default` and the owner slug; labels owner:<slug> and
wait:<slug> from the owner slug. --board ID overrides the agents' board for one run.

Markers (last line; --json prints one object with the same `marker`):
  OK <cardId> <agentId> <priority>   a slot is free and this card is eligible
  NONE <reason>                      gate open but no eligible card
  SKIP <reason>                      gate closed (ram, heavy job, no free slot, backoff, build-hold)
  FAIL <reason>                      an input could not be read (exit 1)
  PULSE_STALE <reason>               (--watch-pulse only) the hourly pulse is stale or failing; takes precedence
Exit 0 except FAIL.

Review pass (rule R-054, card 1e6aa784; also run by `next`, skipped on FAIL, PULSE_STALE and backoff):
  REVIEW <cardId>[,<cardId>...]     cards to hand to the Reviewer in ONE message, comma-separated full card ids, no
                                    spaces, in merge order (a stacked chain is contiguous, predecessor first).
  Text mode of `next`: the REVIEW line is printed BEFORE the todo marker, so the todo marker stays the last line; no
  REVIEW line when nothing is due. --json: the object gains `review` = {marker: "REVIEW ..."|null, reason, cards:
  [{id, title, agentId, head, headSource, branch, worktree, after, boardId}], skipped, reviewer_busy}. The todo
  marker, its fields and the exit codes are unchanged; an unreadable review input never FAILs, it skips (marker null).
  `review` prints only this pass: `REVIEW ...` or `NONE <reason>` (exit 0; FAIL exit 1 when the cards are unreadable).
  A card is due when: status review; no wait:* label; it has a head; no verdict after that head; the head is at least
  10 min old; no dispatcher review hand-off for that same head in the last 3 h.
  Head (machine-readable, latest wins, a comment wins a tie): the notes line `Head SHA: <sha>` (also `Head: <sha>`),
  timed at the card's latest move into review (else createdAt); or a comment whose first line starts
  `NEW HEAD: <sha>`, timed at its createdAt. `Branch:` / `Worktree:` lines are read from that comment, else the notes.
  Verdict: a comment starting MERGED, SENT BACK, NOT MERGED or ACK posted after the latest head (`workboard list`
  carries no comment author: the prefix is the contract).
  Dedup per (card, head): the automation comments "review handed to reviewer by Task board · dispatcher at <time>,
  head <sha>" on each card; a matching comment younger than 3 h skips that head, a new head is handed off again.
  (These comments do not start with "handed to", so the todo pass's hand-off guard ignores them.)
  Stacking: label `after:<first 8 chars of the base card id>`. While the base is unmerged (not done/archived, no MERGED
  verdict after its head) the card goes out only behind it in the same REVIEW line; base not due, unknown or held ->
  the card is held (after-unmerged).
  Rate: one REVIEW line per run; while the Reviewer has a session in a non-terminal status (`openclaw sessions --agent
  reviewer --json`), at most one hand-off per 30 min (latest review hand-off comment on the board). Sessions
  unreadable -> no REVIEW (fail closed).
  `review-stale` prints `STALE-REVIEW <card8> <hours>h <head|no-head> [verdict] [wait:*] | <title>` for cards in review
  for more than --hours (24) since their latest move into review, or `OK ...`; read by reviewer-daily.sh.

--watch-pulse (watchdog half of the pair pulse <-> dispatcher, module lifecycle): PULSE_STALE when the LaunchAgent
ai.altasystem.pulse is installed and the last line of ~/.local/share/lifecycle/pulse.jsonl is older than 70 min, or
status.json records a non-zero exit, or pulse.log shows an error after its last `PULSE` line. Not installed -> ignored.

Gate (`alta-protocol idle --json`): block only on reasons starting with `ram` or `heavy-job` (local heavy work:
WhisperX, ffmpeg, renders). cpu, gpu, user-active, ollama-in-use and outside-night-window are ignored: Claude workers
are cloud work (owner decision 2026-11-25), the RAM gate covers their footprint.
Slots (soft, R-016 amendment, fail closed: unknown hid_idle_s -> day limit, unknown mem_free_pct -> 0 slots): night or user away (hid_idle_s >= 600) -> --max-night (4); day with the user active ->
--max-day (1). Also bounded by RAM headroom (free above alta-protocol min_mem_free_pct, ~130 MB per Claude CLI) and by
alta-protocol max_claude_procs minus the Claude CLI processes alive. Used slots = cards in status running on the board.

Eligibility (opt-out, owner decision 2026-11-25): every internal todo card is eligible except
  - labels external, irreversible, prod, private, owner:*, wait:*; a future due: (label due:YYYY-MM-DD[THH:MM] or a
    card due/dueAt field); a personal-domain agent (medicine, spirit-guide; R-020); an agent that already has a
    running card;
  - a dispatcher hand-off comment ("handed to|dispatched ... by Task board · dispatcher") younger than 3 h
    (second guard after the claim the automation takes for every agent);
  - keyword screen on title + notes (send, email, message to, invite, publish, deploy, buy/pay, delete, push (bare or
    to a remote), create repo/remote, tag, flip, merge, protect, remove, hand/share with a client or a named peer (names from config
    task_board.handoff_names, none by default), and the
    French verbs envoyer, publier, supprimer, effacer, pousser, déployer, payer, acheter, inviter, partager, fusionner,
    retirer, protéger): the card is skipped with reason needs-label-review, never started.
    A human (or the Architect) clears it by adding the label `internal` (screen bypassed) or an exclusion label.
Order: urgent > high > normal > low, then position, then createdAt.

check: the inputs above are readable (FAIL otherwise), then the main workspace block (card 0db1d253): the main
agent's AGENTS.md ($ALTA_MAIN_WORKSPACE, default ~/.openclaw/workspace) holds the managed block
`<!-- alta-engine:task-board BEGIN ref=... -->` ... `<!-- alta-engine:task-board END -->` written by alta-bootstrap step
M1 from templates/main-workspace/task-board.md (lib/alta_blocks.py; {{owner_name}} matches any text). OK = equal to
the template; WARN = drift; NEED = no block but an unmarked "Task board" section (the owner converts it by hand; not a
FAIL); FAIL = no block and no unmarked section, broken markers, or the file unreadable. Then the boards
(card d2a86235): both boards exist (FAIL otherwise, or when workboard.boards.list is unreadable); no card on the
owner's board has an agentId and no open card on the agents' board carries owner:<owner> (WARN with the card ids: board
data to triage, not a reason to block a commit). Exit 1 on any FAIL. Test inputs for this part: --boards-file F
(workboard.boards.list JSON), --owner-cards-file F, --cards-file F (agents' board).
The dispatcher automation itself is checked by alta-bootstrap check (Architect ruling 3/3), not here.

Build hold (module agent-operator, card 19c7f44a): while $ALTA_LIFECYCLE_DIR/holds/builds.json exists (default
~/.local/share/lifecycle; written by `operator-act hold-builds`), `next` answers `SKIP build-hold(...)` before any other
gate except PULSE_STALE and backoff. The review pass still runs (it starts no build). Presence is the hold.

--backoff-job NAME|ID: read that automation's state (consecutiveErrors, lastRunAtMs) and SKIP while inside the
backoff window 5/10/20/60 min after its last failed run.
Test inputs: --cards-file F (workboard list JSON), --idle-file F (alta-protocol idle JSON), --sessions-file F
(openclaw sessions JSON), --now-ms N.

Alta Engine code: no owner values in the code. Optional config ~/.config/alta/lifecycle.json (or $ALTA_LIFECYCLE_CONFIG),
key "task_board": {"personal_agents": [...], "max_night": N, "max_day": N, "exclude_labels": [...],
"reviewed_label": "internal", "claude_mb": 130, "handoff_names": ["<peer first name>", ...], "reviewer_agent": "reviewer"}. handoff_names (default
empty) adds peer names to the hand/share keyword screen, case-insensitive. Defaults match alta-protocol content_gate (medicine, spirit-guide).
Dates without an offset use the machine's local time zone. Runs under python3 >= 3.9, stdlib only.
"""
import json, os, re, shutil, subprocess, sys, time

HOME = os.path.expanduser("~")
ENV = dict(os.environ, PATH=f"{HOME}/.local/bin:{HOME}/.openclaw/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin")
PRIO = {"urgent": 0, "high": 1, "normal": 2, "low": 3}
EXCLUDE_LABELS = {"external", "irreversible", "prod", "private"}
EXCLUDE_PREFIXES = ("owner:", "wait:")
PERSONAL_AGENTS = {"medicine", "spirit-guide"}
REVIEWED_LABEL = "internal"
CLAUDE_MB = 130
BACKOFF_MIN = [5, 10, 20, 60]
AWAY_S = 600
HANDOFF_PATTERN = r"\b(hand|give|share|send|deliver)\w*\b[^.\n]{0,40}\b(clients?)\b"
KEYWORDS = [
    (r"\bsend(s|ing)?\b", "send"),
    (r"\be-?mail(s|ed|ing)?\b", "email"),
    (r"\bmessage\s+to\b", "message to"),
    (r"\binvit(e|es|ed|ing)\b", "invite"),
    (r"\bpublish(es|ed|ing)?\b", "publish"),
    (r"\bdeploy(s|ed|ing|ment)?\b", "deploy"),
    (r"\b(buy|pay|purchase|subscribe)(s|ing|ed)?\b", "spend"),
    (r"\bdelet(e|es|ed|ing)\b", "delete"),
    (r"(--push\b|\bpush(es|ed|ing)?\b[^.\n]{0,40}\b(to|origin|remote|github|gitlab)\b)", "push to remote"),
    (HANDOFF_PATTERN, "hand to peer/client"),
    (r"\bpush(es|ed|ing)?\b", "push"),
    (r"\b(creat\w*|new|add\w*)\b[^.\n]{0,30}\b(repo|repository|remote)s?\b|\bgh\s+repo\s+create\b|\bremote\s+add\b", "create repo/remote"),
    (r"\btag(s|ged|ging)?\b", "tag"),
    (r"\bflip(s|ped|ping)?\b", "flip"),
    (r"\bmerg(e|es|ed|ing)\b", "merge"),
    (r"\bprotect(s|ed|ing|ion)?\b", "protect"),
    (r"\bremov(e|es|ed|ing|al)\b", "remove"),
    # French verbs (owner writes cards in French too)
    (r"\b(envo(i|y)\w*|publi(er|e|é|ez|ons)\w*|supprim\w*|effac\w*|pouss\w*|d[ée]ploi\w*|d[ée]ploy\w*|"
     r"pa(ie|yer|yé)\w*|achet\w*|ach[eè]te\w*|invit\w*|partag\w*|fusionn\w*|retir\w*|prot[ée]g\w*)\b", "verbe FR"),
]
KW_RE = [(re.compile(p, re.I), n) for p, n in KEYWORDS]


def set_handoff_names(names):
    """Rebuild the hand/share screen with peer names from config (task_board.handoff_names)."""
    global KW_RE
    alts = [re.escape(str(n).strip()) for n in names or [] if str(n).strip()] + [r"clients?"]
    pat = HANDOFF_PATTERN.replace(r"(clients?)", "(" + "|".join(alts) + ")")
    KW_RE = [(re.compile(pat if p == HANDOFF_PATTERN else p, re.I), n) for p, n in KEYWORDS]

CONFIG_PATH = os.environ.get("ALTA_LIFECYCLE_CONFIG") or os.path.join(HOME, ".config/alta/lifecycle.json")


def load_config():
    global PERSONAL_AGENTS, EXCLUDE_LABELS, REVIEWED_LABEL, CLAUDE_MB, REVIEWER_AGENT
    try:
        cfg = (json.load(open(CONFIG_PATH)) or {}).get("task_board") or {}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        raise Fail(f"{CONFIG_PATH}: {e.__class__.__name__}")
    PERSONAL_AGENTS = set(cfg.get("personal_agents", PERSONAL_AGENTS))
    EXCLUDE_LABELS = set(cfg.get("exclude_labels", EXCLUDE_LABELS))
    REVIEWED_LABEL = cfg.get("reviewed_label", REVIEWED_LABEL)
    CLAUDE_MB = int(cfg.get("claude_mb", CLAUDE_MB))
    REVIEWER_AGENT = str(cfg.get("reviewer_agent", REVIEWER_AGENT))
    set_handoff_names(cfg.get("handoff_names") or [])
    return cfg


class Fail(Exception):
    pass


AP_MISSING = ("alta-protocol not installed (OS repo module alta-protocol, not shipped in the Engine): no idle gate, "
              "nothing is dispatched; keep 'Task board \u00b7 dispatcher' disabled")


def alta_protocol_bin(path=None):
    """The alta-protocol command on the dispatcher's PATH, or None. shutil.which skips unreadable PATH dirs (a root
    0700 /usr/local/bin raised PermissionError from subprocess on the M4 Pro clean install)."""
    return shutil.which("alta-protocol", path=path or ENV["PATH"])


# Whole-run deadline for the external reads (card cd425e12). The dispatcher automation's trigger runs this script inside
# a 30 s code-mode budget, but `next` makes up to four sequential CLI reads of 25 s each. On a slow gateway (27/11
# 14:38, before the restarts) the trigger died with the opaque "code mode timeout exceeded". With the deadline the
# script ends first with `FAIL <cmd>: deadline (<n> s)`, a readable reason the trigger reports. TASK_DISPATCH_BUDGET_S
# overrides it; 0 disables it (manual runs).
BUDGET_S = float(os.environ.get("TASK_DISPATCH_BUDGET_S", "24"))
_DEADLINE = [None]


def start_deadline(budget_s=None):
    b = BUDGET_S if budget_s is None else budget_s
    _DEADLINE[0] = time.monotonic() + b if b and b > 0 else None


def time_left(timeout):
    """Timeout for the next read: the smaller of its own bound and the time left before the deadline (None = expired)."""
    if _DEADLINE[0] is None:
        return timeout
    left = _DEADLINE[0] - time.monotonic()
    return None if left < 1 else min(timeout, left)


def run_json(cmd, timeout=25):
    t = time_left(timeout)
    name = os.path.basename(cmd[0]) + (f" {cmd[1]}" if len(cmd) > 1 else "")
    if t is None:
        raise Fail(f"{name}: deadline ({BUDGET_S:g} s)")
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=t, env=ENV)
    except subprocess.TimeoutExpired as e:
        raise Fail(f"{name}: {'deadline (%g s)' % BUDGET_S if t < timeout else e.__class__.__name__}")
    except OSError as e:
        raise Fail(f"{os.path.basename(cmd[0])}: {e.__class__.__name__}")
    out = r.stdout.strip()
    try:
        return json.loads(out[out.index("{"):]) if "{" in out else json.loads(out)
    except ValueError:
        raise Fail(f"{os.path.basename(cmd[0])} {' '.join(cmd[1:3])}: unreadable output (rc {r.returncode})")


def load_file(p):
    try:
        return json.load(open(p))
    except (OSError, ValueError) as e:
        raise Fail(f"{p}: {e.__class__.__name__}")


def total_mem_mb():
    try:
        r = subprocess.run(["/usr/sbin/sysctl", "-n", "hw.memsize"], capture_output=True, text=True, timeout=5)
        return int(r.stdout.strip()) // (1024 * 1024)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return 16384


def claude_procs():
    try:
        r = subprocess.run(["/bin/ps", "-axo", "command="], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return 0
    return sum(1 for line in r.stdout.splitlines() if re.match(r"\S*/claude(\s|$)", line.strip())
               and "--chrome-native-host" not in line)


def parse_due(v):
    """ms epoch, ISO date or ISO datetime (local time when no offset) -> ms epoch, or None."""
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return int(v if v > 1e11 else v * 1000)
    s = str(v).strip()
    if s.isdigit():
        return parse_due(int(s))
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2}))?", s)
    if not m:
        return None
    y, mo, d = int(m[1]), int(m[2]), int(m[3])
    hh, mm = (int(m[4]), int(m[5])) if m[4] else (0, 0)
    return int(time.mktime((y, mo, d, hh, mm, 0, 0, 0, -1)) * 1000)


def card_due(card):
    for k in ("dueAt", "due", "dueDate"):
        if card.get(k) not in (None, ""):
            return parse_due(card.get(k))
    for lab in card.get("labels") or []:
        if lab.lower().startswith("due:"):
            return parse_due(lab[4:])
    return None


HANDOFF_MARK = "by Task board · dispatcher"
HANDOFF_TTL_MS = 3 * 3600 * 1000


def handed_recently(card, now_ms):
    """Second guard against re-dispatch: a dispatcher hand-off comment younger than 3 h (the claim is the first)."""
    for cm in (card.get("metadata") or {}).get("comments") or []:
        body = str(cm.get("body") or "")
        if HANDOFF_MARK in body and (body.startswith("handed to") or body.startswith("dispatched")) \
                and now_ms - int(cm.get("createdAt") or 0) < HANDOFF_TTL_MS:
            return True
    return False


def keyword_hits(card):
    text = f"{card.get('title') or ''}\n{card.get('notes') or ''}"
    return sorted({n for rx, n in KW_RE if rx.search(text)})


def gate(idle):
    reasons = [r for r in idle.get("reasons") or [] if r.startswith("ram") or r.startswith("heavy-job")]
    return reasons


def slots(idle, running, max_night, max_day, mem_total_mb, claudes):
    night = bool(idle.get("night"))
    hid = idle.get("hid_idle_s")
    away = hid is not None and hid >= AWAY_S  # unknown -> fail closed (day limit)
    limit = max_night if (night or away) else max_day
    lim = idle.get("limits") or {}
    free_pct = idle.get("mem_free_pct")
    min_pct = lim.get("min_mem_free_pct") or 30
    ram_slots = 0 if free_pct is None else max(0, int((free_pct - min_pct) / 100 * mem_total_mb // CLAUDE_MB))
    max_claude = lim.get("max_claude_procs") or 12
    claude_slots = max(0, max_claude - claudes)
    free = max(0, min(limit - running, ram_slots, claude_slots))
    return {"mode": "night" if night else ("day-away" if away else "day-active"), "limit": limit, "running": running,
            "ram_slots": ram_slots, "claude_procs": claudes, "claude_slots": claude_slots, "free": free}


def card_parents(c):
    """Parent card ids: `parents` (tool shape) or metadata.links type=parent (CLI list --json shape)."""
    ids = [str(p) for p in c.get("parents") or []]
    ids += [str(l.get("targetCardId")) for l in ((c.get("metadata") or {}).get("links") or [])
            if isinstance(l, dict) and l.get("type") == "parent" and l.get("targetCardId")]
    return list(dict.fromkeys(ids))


STALE_RUNNING_MS = 6 * 3600 * 1000


def candidates(cards, now_ms):
    # a running card with no update for STALE_RUNNING_MS (its session died) no longer holds its agent busy: the
    # whole board stood still one night behind two such cards (2026-11-30)
    running_agents = {(c.get("agentId") or "main") for c in cards if c.get("status") == "running"
                      and now_ms - int(c.get("updatedAt") or now_ms) < STALE_RUNNING_MS}
    status_of = {c.get("id"): c.get("status") for c in cards}
    ok, skipped = [], []
    for c in cards:
        if c.get("status") != "todo" or c.get("archivedAt"):
            continue
        cid, agent = c.get("id"), (c.get("agentId") or "main")
        labels = [str(l).lower() for l in c.get("labels") or []]
        why = None
        bad = sorted(set(labels) & EXCLUDE_LABELS) + [l for l in labels if l.startswith(EXCLUDE_PREFIXES)]
        if bad:
            why = "label:" + ",".join(bad)
        elif agent in PERSONAL_AGENTS:
            why = "personal-agent"
        elif (card_due(c) or 0) > now_ms:
            why = "due-in-future"
        elif [p for p in card_parents(c) if status_of.get(p, "done") != "done"]:
            # the Workboard refuses to claim a card whose dependencies are not done; skip it so the next card runs
            why = "deps-not-done(" + ",".join(p[:8] for p in card_parents(c) if status_of.get(p, "done") != "done") + ")"
        elif agent in running_agents:
            why = "agent-busy"
        elif ((c.get("metadata") or {}).get("claim") or {}).get("token"):
            why = "claimed"
        elif handed_recently(c, now_ms):
            why = "handed-recently"
        elif REVIEWED_LABEL not in labels:
            hits = keyword_hits(c)
            if hits:
                why = "needs-label-review(" + ",".join(hits) + ")"
        if why:
            skipped.append({"id": cid, "agentId": agent, "reason": why})
        else:
            ok.append(c)
    ok.sort(key=lambda c: (PRIO.get(c.get("priority") or "normal", 2), c.get("position") or 0, c.get("createdAt") or 0))
    return ok, skipped


def backoff(job_ref, now_ms):
    d = run_json(["openclaw", "automations", "list", "--json"])
    jobs = d.get("jobs") if isinstance(d, dict) else d
    job = next((j for j in jobs or [] if j.get("id") == job_ref or j.get("name") == job_ref), None)
    if not job:
        return None, {"job": job_ref, "found": False}
    st = job.get("state") or {}
    n = int(st.get("consecutiveErrors") or 0)
    info = {"job": job.get("id"), "consecutiveErrors": n}
    if n <= 0:
        return None, info
    wait = BACKOFF_MIN[min(n, len(BACKOFF_MIN)) - 1] * 60000
    end = int(st.get("lastRunAtMs") or 0) + int(st.get("lastDurationMs") or 0) + wait
    info["until_ms"] = end
    if now_ms < end:
        return f"backoff({n} failed, {int((end - now_ms) / 60000) + 1} min left)", info
    return None, info


# ---- Review pass (rule R-054, card 1e6aa784): hand cards in `review` to the Reviewer, deterministic, read-only.
REVIEWER_AGENT = "reviewer"
HEAD_NOTE_RE = re.compile(r"^\s*(?:[-*]\s*)?Head(?: SHA)?:\s*`?([0-9a-f]{7,40})\b", re.I | re.M)
NEW_HEAD_RE = re.compile(r"^\s*NEW HEAD:\s*`?([0-9a-f]{7,40})\b", re.I)
VERDICT_RE = re.compile(r"^\s*(MERGED|SENT BACK|NOT MERGED|ACK)\b")
BRANCH_RE = re.compile(r"^\s*(?:[-*]\s*)?Branch:\s*`?([\w./-]+)", re.I | re.M)
WORKTREE_RE = re.compile(r"^\s*(?:[-*]\s*)?Worktree:\s*`?(\S+?)`?\s*$", re.I | re.M)
REVIEW_HANDOFF_PREFIX = "review handed to "
REVIEW_HANDOFF_HEAD_RE = re.compile(r"\bhead ([0-9a-f]{7,40})\b")
REVIEW_MIN_AGE_MS = 10 * 60000
REVIEW_BUSY_GAP_MS = 30 * 60000
REVIEW_STALE_H = 24
IDLE_SESSION_STATUS = {"done", "idle", "completed", "complete", "failed", "error", "aborted", "cancelled",
                       "canceled", "timeout", "timed_out", "ended", "closed",
                       ""}   # no status = no run yet (a session reset by reviewer-fresh.sh): idle, not busy


def _comments(card):
    cms = [cm for cm in (card.get("metadata") or {}).get("comments") or [] if isinstance(cm, dict)]
    return sorted(cms, key=lambda cm: int(cm.get("createdAt") or 0))


def review_entered_at(card):
    """Time of the latest move into `review` (card events), else None."""
    ts = [int(e.get("at") or 0) for e in card.get("events") or []
          if isinstance(e, dict) and e.get("kind") == "moved" and e.get("toStatus") == "review"]
    return max(ts) if ts else None


def card_head(card):
    """Latest head: {sha, at, source, branch, worktree} or None.
    Sources: the `Head SHA: <sha>` (or `Head: <sha>`) line of the notes, timed at the latest move into review (else
    createdAt); a comment whose first line starts `NEW HEAD: <sha>`, timed at its createdAt. Latest wins (a comment wins
    a tie). Branch/Worktree come from `Branch:` / `Worktree:` lines of the winning comment, else of the notes."""
    notes = str(card.get("notes") or "")
    nb, nw = BRANCH_RE.search(notes), WORKTREE_RE.search(notes)
    base = {"branch": nb.group(1) if nb else None, "worktree": nw.group(1) if nw else None}
    best = None
    m = HEAD_NOTE_RE.search(notes)
    if m:
        best = dict(base, sha=m.group(1).lower(), source="notes",
                    at=review_entered_at(card) or int(card.get("createdAt") or 0))
    for cm in _comments(card):
        body = str(cm.get("body") or "")
        m = NEW_HEAD_RE.match(body.split("\n", 1)[0])
        if not m:
            continue
        at = int(cm.get("createdAt") or 0)
        if best is None or at >= best["at"]:
            b, w = BRANCH_RE.search(body), WORKTREE_RE.search(body)
            best = {"sha": m.group(1).lower(), "source": "comment", "at": at,
                    "branch": b.group(1) if b else base["branch"], "worktree": w.group(1) if w else base["worktree"]}
    return best


def verdict_after(card, at):
    """Latest verdict word (MERGED, SENT BACK, NOT MERGED, ACK) of a comment posted after `at`, else None.
    Comments carry no author in `workboard list --json`: the prefix is the contract (REVIEWER.md section 2)."""
    v = None
    for cm in _comments(card):
        m = VERDICT_RE.match(str(cm.get("body") or ""))
        if m and int(cm.get("createdAt") or 0) > at:
            v = m.group(1)
    return v


def _same_sha(a, b):
    a, b = (a or "").lower(), (b or "").lower()
    return bool(a and b) and (a.startswith(b) or b.startswith(a))


def review_handoffs(card):
    """[(createdAt, head sha)] of dispatcher review hand-off comments on this card."""
    out = []
    for cm in _comments(card):
        body = str(cm.get("body") or "")
        if body.startswith(REVIEW_HANDOFF_PREFIX) and HANDOFF_MARK in body:
            m = REVIEW_HANDOFF_HEAD_RE.search(body)
            out.append((int(cm.get("createdAt") or 0), m.group(1).lower() if m else ""))
    return out


def after_refs(card):
    return [l.split(":", 1)[1].strip().lower() for l in (str(x).lower() for x in card.get("labels") or [])
            if l.startswith("after:") and l.split(":", 1)[1].strip()]


def _resolve(ref, cards):
    hits = [c for c in cards if str(c.get("id") or "").lower().startswith(ref)]
    return hits[0] if len(hits) == 1 else None


def is_merged(card):
    """A predecessor no longer blocks: done or archived, or a MERGED verdict after its latest head."""
    if card.get("status") == "done" or card.get("archivedAt"):
        return True
    h = card_head(card)
    return verdict_after(card, h["at"] if h else 0) == "MERGED"


def _key(c):
    return (PRIO.get(c.get("priority") or "normal", 2), c.get("position") or 0, c.get("createdAt") or 0)


def review_pass(cards, now_ms, reviewer_busy, reviewer_err=None):
    """Pure selection. reviewer_busy: True/False, or None when the Reviewer's runs could not be read (fail closed)."""
    due, skipped = {}, []
    last_handoff = 0
    for c in cards:
        for at, _ in review_handoffs(c):
            last_handoff = max(last_handoff, at)
        if c.get("status") != "review" or c.get("archivedAt"):
            continue
        cid = c.get("id")
        labels = [str(l).lower() for l in c.get("labels") or []]
        h = card_head(c)
        why = None
        waits = [l for l in labels if l.startswith("wait:")]
        if waits:
            why = "label:" + ",".join(waits)
        elif not h:
            why = "no-head"
        elif verdict_after(c, h["at"]):
            why = "verdict:" + verdict_after(c, h["at"])
        elif now_ms - h["at"] < REVIEW_MIN_AGE_MS:
            why = "head-young"
        elif any(_same_sha(sha, h["sha"]) and now_ms - at < HANDOFF_TTL_MS for at, sha in review_handoffs(c)):
            why = "handed-recently(head " + h["sha"][:8] + ")"
        if why:
            skipped.append({"id": cid, "reason": why})
        else:
            due[cid] = (c, h)
    # stacking: a card whose after: predecessor is unmerged goes out only behind it, in the same message
    preds = {}
    for cid, (c, _) in due.items():
        preds[cid] = []
        for ref in after_refs(c):
            p = _resolve(ref, cards)
            if p is None:
                preds[cid].append((ref, None))
            elif not is_merged(p):
                preds[cid].append((ref, p.get("id")))
    held = {}
    changed = True
    while changed:
        changed = False
        for cid in list(due):
            if cid in held:
                continue
            bad = [ref for ref, pid in preds[cid] if pid is None or pid not in due or pid in held]
            if bad:
                held[cid] = "after-unmerged(" + ",".join(bad) + ")"
                changed = True
    for cid, why in held.items():
        skipped.append({"id": cid, "reason": why})
    inc = {cid: v for cid, v in due.items() if cid not in held}
    # merge order: roots by priority/position/createdAt, each followed depth-first by its chain
    children = {cid: [] for cid in inc}
    for cid in inc:
        for _, pid in preds[cid]:
            children[pid].append(cid)
    order, done = [], set()

    def emit(cid):
        if cid in done or any(pid not in done for _, pid in preds[cid]):
            return
        done.add(cid)
        order.append(cid)
        for k in sorted(children[cid], key=lambda x: _key(inc[x][0])):
            emit(k)

    for cid in sorted(inc, key=lambda x: (bool(preds[x]), _key(inc[x][0]))):
        emit(cid)
    for cid in sorted(inc, key=lambda x: _key(inc[x][0])):  # cycles: break by key
        if cid not in done:
            done.add(cid)
            order.append(cid)
    res = {"skipped": skipped, "due": len(order), "reviewer_busy": reviewer_busy, "last_handoff_ms": last_handoff or None}
    if not order:
        return dict(res, marker=None, reason=f"no-due-review-card(review skipped {len(skipped)})")
    if reviewer_busy is None:
        return dict(res, marker=None, reason="reviewer-runs-unreadable" + (f"({reviewer_err})" if reviewer_err else ""))
    if reviewer_busy and last_handoff and now_ms - last_handoff < REVIEW_BUSY_GAP_MS:
        return dict(res, marker=None,
                    reason=f"reviewer-busy(last hand-off {int((now_ms - last_handoff) / 60000)} min ago < 30)")
    res["cards"] = []
    for cid in order:
        c, h = inc[cid]
        res["cards"].append({"id": cid, "title": c.get("title"), "agentId": c.get("agentId") or "main",
                             "head": h["sha"], "headSource": h["source"], "branch": h["branch"],
                             "worktree": h["worktree"], "after": [pid for _, pid in preds[cid]],
                             "boardId": card_board(c)})
    return dict(res, marker="REVIEW " + ",".join(order))


def reviewer_busy_from(data):
    """True when a session of the Reviewer is in a non-terminal status. Raises Fail when unreadable."""
    sess = data.get("sessions") if isinstance(data, dict) else None
    if not isinstance(sess, list):
        raise Fail("sessions: no sessions array")
    return any(str(s.get("status") or "").lower() not in IDLE_SESSION_STATUS for s in sess if isinstance(s, dict))


def review_stale(cards, now_ms, hours=REVIEW_STALE_H):
    """Cards in review for more than `hours` (since the latest move into review, else updatedAt)."""
    out = []
    for c in cards:
        if c.get("status") != "review" or c.get("archivedAt"):
            continue
        since = review_entered_at(c) or int(c.get("updatedAt") or c.get("createdAt") or now_ms)
        age_h = (now_ms - since) / 3600000
        if age_h < hours:
            continue
        h = card_head(c)
        v = verdict_after(c, h["at"]) if h else None
        state = ("head " + h["sha"][:12]) if h else "no-head"
        if v:
            state += " verdict " + v.replace(" ", "-")
        waits = [str(l) for l in c.get("labels") or [] if str(l).lower().startswith("wait:")]
        if waits:
            state += " " + ",".join(waits)
        out.append((age_h, f"STALE-REVIEW {str(c.get('id'))[:8]} {int(age_h)}h {state} | {str(c.get('title') or '')[:70]}"))
    return [l for _, l in sorted(out, reverse=True)]


LIFE = os.environ.get("ALTA_LIFECYCLE_DIR") or os.path.join(HOME, ".local/share/lifecycle")
PULSE_PLIST = os.path.join(HOME, "Library/LaunchAgents/ai.altasystem.pulse.plist")
PULSE_MAX_AGE_S = 70 * 60


def build_hold(life=None):
    """None when no build hold marker, else the SKIP reason. Presence of holds/builds.json is the hold."""
    p = os.path.join(life or LIFE, "holds", "builds.json")
    if not os.path.exists(p):
        return None
    try:
        return f"build-hold(by {json.load(open(p)).get('by') or '?'})"
    except (OSError, ValueError, AttributeError):
        return "build-hold(marker unreadable)"


def pulse_stale(now_s, life=LIFE, plist=PULSE_PLIST):
    """None when fresh or not installed, else a short reason."""
    if not os.path.exists(plist):
        return None
    jl = os.path.join(life, "pulse.jsonl")
    try:
        with open(jl, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 8192))
            last = [l for l in f.read().decode("utf-8", "replace").splitlines() if l.strip()][-1]
        ts = json.loads(last).get("ts_s") or 0
    except (OSError, IndexError, ValueError):
        return "no-pulse-line"
    if now_s - ts > PULSE_MAX_AGE_S:
        return f"last-pulse-{int((now_s - ts) / 60)}-min-ago"
    try:
        st = json.load(open(os.path.join(life, "status.json")))
        if int(st.get("exit", 0)) != 0:
            return f"last-exit-{st.get('exit')}"
    except (OSError, ValueError):
        return "status-json-unreadable"
    try:
        with open(os.path.join(life, "pulse.log"), "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 16384))
            lines = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return None
    idx = max([i for i, l in enumerate(lines) if l.startswith("PULSE ")] or [-1])
    if any(re.search(r"Traceback|\bERROR\b|Error:", l) for l in lines[idx + 1:]):
        return "log-errors-after-last-pulse"
    return None


# ---- Board ids (plan 2026-11-24-task-board.md section 2.1, card d2a86235): the dispatcher reads only the agents'
# board, passed explicitly, because `workboard list` without --board returns every board's cards. Ids and owner
# labels come from lib/alta_owner (lifecycle.json task_board.boards, else default and the owner slug).
_BOARDS = {}


def mode_lib():
    lib = os.path.join(ENGINE, "lib")
    if lib not in sys.path:
        sys.path.insert(0, lib)
    import alta_mode
    return alta_mode


def system_mode(opts):
    """The system mode (lib/alta_mode.py); --mode overrides it (tests). Unreadable = prod."""
    try:
        m = mode_lib()
        return dict(m.MODES[opts["mode"]], mode=opts["mode"]) if opts.get("mode") in m.MODES else m.get()
    except Exception:
        return {"mode": "prod", "max_night": None, "max_day": None, "start": "any"}


def owner_lib():
    lib = os.path.join(ENGINE, "lib")
    if lib not in sys.path:
        sys.path.insert(0, lib)
    try:
        import alta_owner
    except ImportError as e:
        raise Fail(f"lib/alta_owner.py not importable from {ENGINE} ({e})")
    return alta_owner


def boards():
    """{agents, owner, owner_label, wait_label} for this machine (cached)."""
    if not _BOARDS:
        ao = owner_lib()
        try:
            _BOARDS.update(ao.task_boards(ao.owner(ao.os_repo(ENGINE))))
        except (SystemExit, ValueError, OSError) as e:
            raise Fail(f"task board ids unresolved ({e})")
    return _BOARDS


def card_board(c):
    return owner_lib().card_board(c)


def list_board(board, cards_file=None):
    data = load_file(cards_file) if cards_file else run_json(["openclaw", "workboard", "list", "--json", "--board", board])
    cards = data.get("cards") if isinstance(data, dict) else data
    if not isinstance(cards, list):
        raise Fail("workboard list: no cards array")
    return [c for c in cards if card_board(c) == board]   # second guard: a test file or an older CLI may mix boards


def load_cards(opts):
    opts["board"] = opts.get("board") or boards()["agents"]
    cards = list_board(opts["board"], opts.get("cards_file"))
    opts["_cards"] = cards
    return cards


def board_check(board_list, owner_cards, agent_cards, b):
    """[(level, text)]: both boards exist (FAIL otherwise); no card on the owner's board has an agentId and no open
    card on the agents' board carries owner:<owner> (WARN: board data to triage, never a reason to block a commit)."""
    have = {x.get("id") for x in board_list or [] if isinstance(x, dict)}
    out = []
    for role in ("agents", "owner"):
        out.append(("OK", f"board {role} = {b[role]} exists") if b[role] in have else
                   ("FAIL", f"board {role} = {b[role]} missing (alta-bootstrap M2 creates it; ids in lifecycle.json task_board.boards)"))
    live = lambda c: not c.get("archivedAt") and not (c.get("metadata") or {}).get("archivedAt")
    bad = [str(c.get("id"))[:8] for c in owner_cards if live(c) and card_board(c) == b["owner"] and c.get("agentId")]
    out.append(("WARN", f"{len(bad)} card(s) on the owner board {b['owner']} have an agentId (an agent's card stays on "
                        f"{b['agents']}, with {b['wait_label']} while it waits): {','.join(bad[:10])}") if bad else
               ("OK", f"no card on the owner board {b['owner']} has an agentId"))
    lab = b["owner_label"]
    bad = [str(c.get("id"))[:8] for c in agent_cards if live(c) and card_board(c) == b["agents"] and c.get("status") != "done"
           and lab in [str(l).lower() for l in c.get("labels") or []]]
    out.append(("WARN", f"{len(bad)} open card(s) on {b['agents']} carry {lab} (move them to {b['owner']} in place, "
                        f"cards.update patch boardId): {','.join(bad[:10])}") if bad else
               ("OK", f"no open card on {b['agents']} carries {lab}"))
    return out


def boards_live_check(opts):
    b = boards()
    data = load_file(opts["boards_file"]) if opts.get("boards_file") else \
        run_json(["openclaw", "gateway", "call", "workboard.boards.list", "--json"])
    bl = data.get("boards") if isinstance(data, dict) else None
    if not isinstance(bl, list):
        raise Fail("workboard.boards.list: no boards array")
    owner_cards = list_board(b["owner"], opts.get("owner_cards_file")) if b["owner"] in {x.get("id") for x in bl} else []
    agent_cards = list_board(b["agents"], opts.get("cards_file"))
    return board_check(bl, owner_cards, agent_cards, b)


def decide_review(opts, now_ms):
    """Review pass result (never raises: an unreadable input gives marker None and a reason, i.e. skip)."""
    try:
        cards = opts.get("_cards")
        if cards is None:
            cards = load_cards(opts)
    except Fail as e:
        return {"marker": None, "reason": f"cards-unreadable({e})"}
    busy, err = None, None
    try:
        data = load_file(opts["sessions_file"]) if opts.get("sessions_file") else \
            run_json(["openclaw", "sessions", "--agent", REVIEWER_AGENT, "--json", "--limit", "50"])
        busy = reviewer_busy_from(data)
    except Fail as e:
        err = str(e)
    return review_pass(cards, now_ms, busy, err)


def decide(opts):
    """Todo pass (unchanged marker) plus the review pass in res['review'] unless the todo pass FAILed, the pulse is
    stale or this job is in backoff."""
    res = decide_todo(opts)
    if opts.get("review", True) and res["marker"] not in ("FAIL", "PULSE_STALE") \
            and not str(res.get("reason") or "").startswith("backoff("):
        res["review"] = decide_review(opts, res["at_ms"])
    return res


def decide_todo(opts):
    now_ms = int(opts.get("now_ms") or time.time() * 1000)
    out = {"at_ms": now_ms}
    if opts.get("watch_pulse"):
        p = pulse_stale(now_ms / 1000)
        out["pulse"] = p or "fresh-or-not-installed"
        if p:
            return dict(out, marker="PULSE_STALE", reason=p)
    if opts.get("backoff_job"):
        b, info = backoff(opts["backoff_job"], now_ms)
        out["backoff"] = info
        if b:
            return dict(out, marker="SKIP", reason=b)
    bh = build_hold(opts.get("life_dir"))
    if bh:
        return dict(out, marker="SKIP", reason=bh)
    if opts.get("idle_file"):
        idle = load_file(opts["idle_file"])
    else:
        ap = alta_protocol_bin()
        if not ap:
            raise Fail(AP_MISSING)
        idle = run_json([ap, "idle", "--json"])
    if not isinstance(idle, dict) or "reasons" not in idle:
        raise Fail("alta-protocol idle: no reasons field")
    out["idle"] = {k: idle.get(k) for k in ("night", "hid_idle_s", "mem_free_pct", "heavy", "reasons")}
    blocked = gate(idle)
    if blocked:
        return dict(out, marker="SKIP", reason=",".join(blocked))
    cards = load_cards(opts)
    mode = system_mode(opts)
    out["mode"] = mode["mode"]
    mx_n = mode["max_night"] if mode.get("max_night") is not None else opts["max_night"]
    mx_d = mode["max_day"] if mode.get("max_day") is not None else opts["max_day"]
    running = sum(1 for c in cards if c.get("status") == "running"
                  and now_ms - int(c.get("updatedAt") or now_ms) < STALE_RUNNING_MS)
    s = slots(idle, running, mx_n, mx_d,
              opts.get("mem_total_mb") or total_mem_mb(),
              opts["claudes"] if opts.get("claudes") is not None else claude_procs())
    out["slots"] = s
    ok, skipped = candidates(cards, now_ms)
    if mode["start"] != "any":
        held = [c for c in ok if not mode_lib().may_start(mode, c)]
        ok = [c for c in ok if c not in held]
        skipped += [{"id": c.get("id"), "agentId": c.get("agentId") or "main", "reason": f"mode:{mode['mode']}"} for c in held]
    out["skipped"] = skipped
    out["eligible"] = len(ok)
    if s["free"] <= 0:
        return dict(out, marker="SKIP",
                    reason=f"no-slot({s['mode']} running {s['running']}/{s['limit']}, ram {s['ram_slots']}, claude {s['claude_slots']})")
    if not ok:
        review = sum(1 for x in skipped if x["reason"].startswith("needs-label-review"))
        return dict(out, marker="NONE", reason=f"no-eligible-card(todo skipped {len(skipped)}, needs-label-review {review})")
    c = ok[0]
    out["card"] = {"id": c.get("id"), "agentId": c.get("agentId") or "main", "priority": c.get("priority") or "normal",
                   "title": c.get("title"), "labels": c.get("labels") or [], "boardId": card_board(c)}
    return dict(out, marker="OK")


def line(res):
    if res["marker"] == "OK":
        c = res["card"]
        return f"OK {c['id']} {c['agentId']} {c['priority']}"
    return f"{res['marker']} {res.get('reason', '')}".strip()


def parse(argv):
    cfg = load_config()
    o = {"max_night": int(cfg.get("max_night", 4)), "max_day": int(cfg.get("max_day", 1)), "json": False}
    it = iter(argv)
    for a in it:
        if a == "--json":
            o["json"] = True
        elif a == "--watch-pulse":
            o["watch_pulse"] = True
        elif a == "--no-review":
            o["review"] = False
        elif a in ("--board", "--backoff-job", "--cards-file", "--idle-file", "--sessions-file", "--agents-file",
                   "--template", "--boards-file", "--owner-cards-file"):
            o[a[2:].replace("-", "_")] = next(it, None)
        elif a == "--mode":
            o["mode"] = next(it, None)
        elif a in ("--max-night", "--max-day", "--now-ms", "--hours"):
            o[a[2:].replace("-", "_")] = int(next(it, "0"))
        else:
            raise SystemExit(f"unknown option {a}\n" + __doc__)
    return o


# ---- Main workspace block (card 0db1d253, Architect ruling 2026-11-27): the task-board rules ship as a managed block
# in the main agent's AGENTS.md, written by alta-bootstrap step M1 (lib/alta_blocks.py). `check` verifies it.
ENGINE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
BLOCK_MODULE = "task-board"


def blocks_lib():
    sys.path.insert(0, os.path.join(ENGINE, "lib"))
    try:
        import alta_blocks
    except ImportError as e:
        raise Fail(f"lib/alta_blocks.py not importable from {ENGINE} ({e})")
    return alta_blocks


def block_check(agents_file=None, template=None):
    """(level, text): OK block matches the template; WARN drift; NEED an unmarked "Task board" section (convert by
    hand, never a FAIL); FAIL block missing with no unmarked section, broken markers, unreadable files."""
    lib = blocks_lib()
    template = template or os.path.join(ENGINE, "templates", "main-workspace", BLOCK_MODULE + ".md")
    ws = os.path.expanduser(os.environ.get("ALTA_MAIN_WORKSPACE") or os.path.join(HOME, ".openclaw", "workspace"))
    agents_file = agents_file or os.path.join(ws, "AGENTS.md")
    try:
        raw = open(template, encoding="utf-8").read()
    except OSError as e:
        return "FAIL", f"main workspace block: template {template} unreadable ({e.__class__.__name__})"
    try:
        text = open(agents_file, encoding="utf-8").read()
    except OSError as e:
        return "FAIL", f"main workspace block: {agents_file} unreadable ({e.__class__.__name__}); alta-bootstrap apply writes the block"
    state, detail = lib.compare(text, BLOCK_MODULE, raw)
    level = {"ok": "OK", "drift": "WARN", "unmarked": "NEED", "missing": "FAIL", "malformed": "FAIL"}[state]
    hint = {"drift": "; alta-bootstrap apply rewrites the block", "missing": "; run alta-bootstrap apply",
            "unmarked": " into the managed block (alta-bootstrap step M1 inserts nothing meanwhile)"}.get(state, "")
    return level, f"main workspace block {BLOCK_MODULE} in {agents_file}: {detail}{hint}"


BLOCK_CASES = [0]


def block_selftest():
    """Managed block cases: append, replace, unmarked-skip, idempotent re-run, and the check levels."""
    import tempfile
    lib = blocks_lib()
    fails = []

    def expect(name, got, want):
        BLOCK_CASES[0] += 1
        if got != want:
            fails.append(f"block {name}: got {got!r} want {want!r}")
    raw = open(os.path.join(ENGINE, "templates", "main-workspace", BLOCK_MODULE + ".md"), encoding="utf-8").read()
    detect, body, missing = lib.render(raw, {"owner_name": "Test Owner"})
    expect("template placeholders", (lib.placeholders(raw), missing), (["owner_name"], []))
    stock = "# AGENTS.md\n\n## Red Lines\n- owner text\n"
    act, new, _ = lib.plan(stock, BLOCK_MODULE, body, detect)
    expect("append", (act, new.startswith(stock), lib.find(new, BLOCK_MODULE)[0]), ("append", True, "ok"))
    act2, new2, _ = lib.plan(new, BLOCK_MODULE, body, detect)
    expect("idempotent re-run", (act2, new2 == new), ("ok", True))
    span = lib.find(new, BLOCK_MODULE)[1]
    ls = new.splitlines(keepends=True)
    drift = "".join(ls[:span[1]]) + "- hand edit\n" + "".join(ls[span[1]:]) + "\n## After\n- kept\n"
    act3, new3, _ = lib.plan(drift, BLOCK_MODULE, body, detect)
    expect("replace only the block", (act3, new3 == new + "\n## After\n- kept\n"), ("replace", True))
    unm = stock + "\n## Task board (Workboard, owner go 2026-01-01)\n- hand-written\n"
    act4, new4, _ = lib.plan(unm, BLOCK_MODULE, body, detect)
    expect("unmarked-skip", (act4, new4), ("unmarked", None))
    with tempfile.TemporaryDirectory() as td:
        f = os.path.join(td, "AGENTS.md")
        for name, text, want in (("check ok", new, "OK"), ("check drift", drift, "WARN"), ("check unmarked", unm, "NEED"),
                                 ("check missing", stock, "FAIL"),
                                 ("check broken markers", stock + lib.begin_line(BLOCK_MODULE, "x") + "\n", "FAIL")):
            open(f, "w").write(text)
            expect(name, block_check(f)[0], want)
        expect("check no AGENTS.md", block_check(os.path.join(td, "none.md"))[0], "FAIL")
    return fails


def selftest():
    now = parse_due("2026-11-25T12:00")
    idle = {"reasons": ["cpu(load 9/12)", "user-active(hid 3s<10m)"], "night": False, "hid_idle_s": 3,
            "mem_free_pct": 45, "limits": {"min_mem_free_pct": 30, "max_claude_procs": 12}}
    cards = [
        {"id": "a", "status": "todo", "priority": "low", "position": 1, "createdAt": 1, "agentId": "main", "title": "tidy docs"},
        {"id": "b", "status": "todo", "priority": "high", "position": 5, "createdAt": 1, "agentId": "main", "title": "Send the bundle to Alex"},
        {"id": "c", "status": "todo", "priority": "high", "position": 9, "createdAt": 1, "agentId": "architect", "title": "refactor check"},
        {"id": "d", "status": "todo", "priority": "urgent", "position": 1, "createdAt": 1, "agentId": "main", "title": "x", "labels": ["wait:owner"]},
        {"id": "e", "status": "todo", "priority": "urgent", "position": 1, "createdAt": 1, "agentId": "main", "title": "y", "labels": ["due:2026-12-01"]},
        {"id": "f", "status": "todo", "priority": "high", "position": 2, "createdAt": 1, "agentId": "main", "title": "delete tmp", "labels": ["internal"]},
        {"id": "g", "status": "todo", "priority": "urgent", "position": 1, "createdAt": 1, "agentId": "medicine", "title": "z"},
        {"id": "h", "status": "todo", "priority": "urgent", "position": 1, "createdAt": 1, "agentId": "main", "title": "p", "labels": ["private"]},
        {"id": "i", "status": "todo", "priority": "urgent", "position": 1, "createdAt": 1, "agentId": "architect", "title": "q",
         "metadata": {"comments": [{"body": "handed to architect by Task board · dispatcher at 11:55", "createdAt": now - 60000}]}},
    ]
    fails = []

    def expect(name, got, want):
        if got != want:
            fails.append(f"{name}: got {got!r} want {want!r}")

    ok, sk = candidates(cards, now)
    expect("order", [c["id"] for c in ok], ["f", "c", "a"])
    reasons = {x["id"]: x["reason"] for x in sk}
    expect("keyword", reasons.get("b", "")[:18], "needs-label-review")
    expect("wait", reasons.get("d"), "label:wait:owner")
    expect("due", reasons.get("e"), "due-in-future")
    expect("personal", reasons.get("g"), "personal-agent")
    expect("private", reasons.get("h"), "label:private")
    expect("handed", reasons.get("i"), "handed-recently")
    dep = [{"id": "p", "status": "review", "agentId": "architect"},
           {"id": "c1", "status": "todo", "priority": "urgent", "position": 0, "createdAt": 1, "agentId": "main",
            "title": "child", "parents": ["p"]},
           {"id": "c2", "status": "todo", "priority": "low", "position": 9, "createdAt": 2, "agentId": "main", "title": "free"}]
    dok, dsk = candidates(dep, now)
    assert [c["id"] for c in dok] == ["c2"], dok
    assert any(x["id"] == "c1" and x["reason"].startswith("deps-not-done") for x in dsk), dsk
    dep[1] = dict(dep[1], parents=None, metadata={"links": [{"type": "parent", "targetCardId": "p"}]})
    assert [c["id"] for c in candidates(dep, now)[0]] == ["c2"], "links shape"
    dep[0]["status"] = "done"
    assert [c["id"] for c in candidates(dep, now)[0]] == ["c1", "c2"]
    busy = cards + [{"id": "r", "status": "running", "agentId": "main"}]
    ok2, _ = candidates(busy, now)
    expect("agent-busy", [c["id"] for c in ok2], ["c"])
    expect("gate ignores cpu/user", gate(idle), [])
    expect("gate ram", gate({"reasons": ["ram(free 20%<30%)", "cpu(x)"]}), ["ram(free 20%<30%)"])
    expect("gate heavy", gate({"reasons": ["heavy-job(whisperx)"]}), ["heavy-job(whisperx)"])
    s = slots(idle, 0, 4, 1, 16384, 2)
    expect("day-active slots", (s["mode"], s["free"]), ("day-active", 1))
    s = slots(dict(idle, night=True), 1, 4, 1, 16384, 2)
    expect("night slots", (s["mode"], s["free"]), ("night", 3))
    s = slots(dict(idle, night=True, mem_free_pct=31), 0, 4, 1, 16384, 2)
    expect("ram bound", s["free"], 1)
    s = slots(dict(idle, hid_idle_s=900), 0, 4, 1, 16384, 11)
    expect("claude bound", (s["mode"], s["free"]), ("day-away", 1))
    expect("push kw", keyword_hits({"title": "push main to origin"}), ["push", "push to remote"])
    expect("flip kw", keyword_hits({"title": "Alta Engine flip: extraction"}), ["flip"])
    expect("repo kw", keyword_hits({"title": "creates a repo and tags v1"}), ["create repo/remote", "tag"])
    expect("protect kw", keyword_hits({"title": "main protected like a shared repo"}), ["protect"])
    expect("fr kw", keyword_hits({"title": "Supprimer les vieux fichiers"}), ["verbe FR"])
    s = slots({"night": False, "hid_idle_s": None, "mem_free_pct": 45, "limits": {}}, 0, 4, 1, 16384, 0)
    expect("unknown hid -> day limit", (s["mode"], s["limit"]), ("day-active", 1))
    s = slots({"night": True, "hid_idle_s": 900, "mem_free_pct": None, "limits": {}}, 0, 4, 1, 16384, 0)
    expect("unknown mem -> 0 slots", (s["ram_slots"], s["free"]), (0, 0))
    expect("no kw", keyword_hits({"title": "MANIFEST entries agent-health"}), [])
    expect("handoff client", keyword_hits({"title": "hand the bundle over to the client"}), ["hand to peer/client"])
    expect("handoff no names", keyword_hits({"title": "hand the bundle over to Alex"}), [])
    set_handoff_names(["alex"])
    expect("handoff named peer", keyword_hits({"title": "hand the bundle over to Alex"}), ["hand to peer/client"])
    set_handoff_names([])
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        pl = os.path.join(td, "p.plist")
        expect("pulse not installed", pulse_stale(1000, td, pl), None)
        open(pl, "w").close()
        expect("pulse missing", pulse_stale(1000, td, pl), "no-pulse-line")
        open(os.path.join(td, "pulse.jsonl"), "w").write(json.dumps({"ts_s": 1000}) + "\n")
        json.dump({"exit": 0}, open(os.path.join(td, "status.json"), "w"))
        expect("pulse fresh", pulse_stale(1000 + 60, td, pl), None)
        expect("pulse old", pulse_stale(1000 + 71 * 60, td, pl), "last-pulse-71-min-ago")
        open(os.path.join(td, "pulse.log"), "w").write("PULSE x ok\nTraceback (most recent call last):\n")
        expect("pulse log err", pulse_stale(1060, td, pl), "log-errors-after-last-pulse")
        json.dump({"exit": 1}, open(os.path.join(td, "status.json"), "w"))
        expect("pulse exit", pulse_stale(1060, td, pl), "last-exit-1")
    with tempfile.TemporaryDirectory() as td:
        expect("alta-protocol missing", alta_protocol_bin(td), None)
        ap = os.path.join(td, "alta-protocol")
        open(ap, "w").write("#!/bin/sh\n"); os.chmod(ap, 0o755)
        expect("alta-protocol found", alta_protocol_bin(td), ap)
    with tempfile.TemporaryDirectory() as td:
        idle_ok = os.path.join(td, "idle.json")
        json.dump({"reasons": [], "night": True, "hid_idle_s": 900, "mem_free_pct": 60, "limits": {}}, open(idle_ok, "w"))
        cf = os.path.join(td, "cards.json")
        json.dump({"cards": [{"id": "bh1", "status": "todo", "priority": "high", "position": 1, "createdAt": 1,
                              "agentId": "main", "title": "tidy docs"}]}, open(cf, "w"))
        o = {"max_night": 4, "max_day": 1, "idle_file": idle_ok, "cards_file": cf, "mem_total_mb": 16384, "claudes": 0,
             "life_dir": td, "now_ms": now, "review": False}
        expect("no build hold -> OK", decide(dict(o))["marker"], "OK")
        os.makedirs(os.path.join(td, "holds"))
        json.dump({"by": "operator"}, open(os.path.join(td, "holds", "builds.json"), "w"))
        r = decide(dict(o))
        expect("build hold -> SKIP", (r["marker"], r.get("reason")), ("SKIP", "build-hold(by operator)"))
        open(os.path.join(td, "holds", "builds.json"), "w").write("{bad")
        expect("unreadable hold -> SKIP", decide(dict(o)).get("reason"), "build-hold(marker unreadable)")
        r = decide(dict(o, review=True, sessions_file=os.path.join(td, "none.json")))
        expect("build hold keeps review pass", "review" in r, True)
    fails += boards_selftest(now)
    fails += review_selftest(now, cards, idle)
    fails += block_selftest()
    fails += deadline_selftest()
    for f in fails:
        print("FAIL " + f)
    print(f"OK selftest ({REVIEW_CASES[0]} review cases, {BLOCK_CASES[0]} main workspace block cases, "
          f"{BOARD_CASES[0]} board cases)" if not fails else f"FAIL selftest {len(fails)}")
    return 1 if fails else 0


REVIEW_CASES = [0]
BOARD_CASES = [0]


def boards_selftest(now):
    """Two boards (card d2a86235): a card on the owner's board is never picked; ids and labels come from the owner
    slug (another slug than this machine's) or from lifecycle.json task_board.boards."""
    import tempfile
    fails = []

    def expect(name, got, want):
        BOARD_CASES[0] += 1
        if got != want:
            fails.append(f"boards {name}: got {got!r} want {want!r}")

    saved = {k: os.environ.get(k) for k in ("ALTA_OWNER", "ALTA_LIFECYCLE_CONFIG")}
    with tempfile.TemporaryDirectory() as td:
        try:
            os.environ["ALTA_OWNER"] = "ana"
            os.environ["ALTA_LIFECYCLE_CONFIG"] = os.path.join(td, "absent.json")
            _BOARDS.clear()
            b = boards()
            expect("slug fallback", (b["agents"], b["owner"], b["owner_label"], b["wait_label"]),
                   ("default", "ana", "owner:ana", "wait:ana"))
            # CLI shape: the board is in metadata.automation.boardId; a card without one is on default
            mixed = [
                {"id": "own1", "status": "todo", "priority": "urgent", "position": 0, "createdAt": 1, "title": "tidy",
                 "metadata": {"automation": {"boardId": "ana"}}},
                {"id": "own2", "status": "todo", "priority": "urgent", "position": 0, "createdAt": 1, "title": "tidy",
                 "boardId": "ana"},
                {"id": "ag1", "status": "todo", "priority": "low", "position": 9, "createdAt": 2, "agentId": "main",
                 "title": "tidy docs"},
                {"id": "ag2", "status": "todo", "priority": "normal", "position": 5, "createdAt": 2, "agentId": "main",
                 "title": "tidy", "metadata": {"automation": {"boardId": "default"}}},
            ]
            cf = os.path.join(td, "cards.json")
            json.dump({"cards": mixed}, open(cf, "w"))
            o = {"cards_file": cf}
            got = load_cards(o)
            expect("default board passed", o["board"], "default")
            expect("owner cards filtered out", sorted(c["id"] for c in got), ["ag1", "ag2"])
            expect("owner card never picked", [c["id"] for c in candidates(got, now)[0]], ["ag2", "ag1"])
            expect("card_board shapes", [card_board(c) for c in mixed], ["ana", "ana", "default", "default"])
            bl = [{"id": "default"}, {"id": "ana"}]
            own = [{"id": "own1aaaa", "status": "todo", "metadata": {"automation": {"boardId": "ana"}}, "labels": ["owner:ana"]}]
            ag = [{"id": "ag1", "status": "blocked", "agentId": "main", "labels": ["wait:ana"]},
                  {"id": "ag3", "status": "done", "labels": ["owner:ana"]}]
            expect("check clean", [l for l, _ in board_check(bl, own, ag, b)], ["OK", "OK", "OK", "OK"])
            expect("check owner board missing", [l for l, _ in board_check(bl[:1], [], ag, b)], ["OK", "FAIL", "OK", "OK"])
            own_bad = own + [{"id": "own2bbbb", "status": "todo", "agentId": "main", "boardId": "ana"}]
            ag_bad = ag + [{"id": "ag4ccccc", "status": "todo", "labels": ["owner:ana"]}]
            r = board_check(bl, own_bad, ag_bad, b)
            expect("check agentId on owner board", (r[2][0], "own2bbbb" in r[2][1]), ("WARN", True))
            expect("check owner label on agents board", (r[3][0], "ag4ccccc" in r[3][1]), ("WARN", True))
            bf = os.path.join(td, "boards.json")
            json.dump({"boards": bl}, open(bf, "w"))
            of = os.path.join(td, "own.json")
            json.dump({"cards": own_bad}, open(of, "w"))
            r = boards_live_check({"boards_file": bf, "owner_cards_file": of, "cards_file": cf})
            expect("live check from files", [l for l, _ in r], ["OK", "OK", "WARN", "OK"])
            lc = os.path.join(td, "lifecycle.json")
            json.dump({"task_board": {"boards": {"agents": "agents", "owner": "owner"}}}, open(lc, "w"))
            os.environ["ALTA_LIFECYCLE_CONFIG"] = lc
            _BOARDS.clear()
            b = boards()
            expect("recorded ids win, labels keep the slug", (b["agents"], b["owner"], b["owner_label"]),
                   ("agents", "owner", "owner:ana"))
            o = {"cards_file": cf}
            expect("recorded agents board passed", (len(load_cards(o)), o["board"]), (0, "agents"))
            open(lc, "w").write("{not json")
            _BOARDS.clear()
            try:
                boards()
                expect("bad lifecycle.json fails", "no error", "Fail")
            except Fail:
                expect("bad lifecycle.json fails", "Fail", "Fail")
        finally:
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
            _BOARDS.clear()
    return fails


def deadline_selftest():
    fails = []
    def expect(name, got, want):
        if got != want:
            fails.append(name)
            print(f"FAIL deadline {name}: {got!r} != {want!r}")
    saved = _DEADLINE[0]
    try:
        start_deadline(0)
        expect("disabled keeps own timeout", time_left(25), 25)
        start_deadline(100)
        expect("far deadline keeps own timeout", time_left(25), 25)
        start_deadline(10)
        t = time_left(25)
        expect("near deadline caps timeout", t is not None and 8 < t <= 10, True)
        start_deadline(0.5)
        expect("expired deadline", time_left(25), None)
        try:
            run_json(["/bin/echo", "{}"])
            expect("expired run_json raises", "no raise", "Fail")
        except Fail as e:
            expect("expired run_json reason", "deadline" in str(e), True)
        start_deadline(2)
        try:
            run_json(["/bin/sleep", "5"])
            expect("slow read raises", "no raise", "Fail")
        except Fail as e:
            expect("slow read reason", str(e).startswith("sleep 5: deadline"), True)
    finally:
        _DEADLINE[0] = saved
    return fails


def review_selftest(now, todo_cards, idle):
    fails = []

    def expect(name, got, want):
        REVIEW_CASES[0] += 1
        if got != want:
            fails.append(f"review {name}: got {got!r} want {want!r}")

    M = 60000
    mv = lambda at: [{"kind": "moved", "toStatus": "review", "at": at}]
    cm = lambda body, at: {"body": body, "createdAt": at}
    ho = lambda sha, at: cm(f"review handed to reviewer by Task board · dispatcher at 11:00, head {sha}", at)
    rc = lambda cid, **kw: dict({"id": cid, "status": "review", "priority": "normal", "position": 1, "createdAt": 1,
                                 "agentId": "main", "title": cid}, **kw)
    due = rc("due00001", notes="Branch: build/x\nHead SHA: aaaaaaa1 (one commit)\nWorktree: ~/wt/x", events=mv(now - 20 * M))
    wait = rc("wait0001", notes="Head SHA: bbbbbbb1", events=mv(now - 20 * M), labels=["wait:owner"])
    verd = rc("verd0001", notes="Head SHA: ccccccc1", events=mv(now - 60 * M),
              metadata={"comments": [cm("MERGED by Reviewer at ccccccc1", now - 30 * M)]})
    renew = rc("renw0001", notes="Head SHA: ddddddd1", events=mv(now - 120 * M),
               metadata={"comments": [cm("SENT BACK: fix X", now - 90 * M),
                                      cm("NEW HEAD: ddddddd2\nBranch: build/r", now - 15 * M)]})
    young = rc("yung0001", notes="Head SHA: eeeeeee1", events=mv(now - 3 * M))
    nohead = rc("nohd0001", notes="no sha here", events=mv(now - 99 * M))
    idle_rv = {"sessions": [{"status": "done"}]}
    r = review_pass([due, wait, verd, renew, young, nohead], now, reviewer_busy_from(idle_rv))
    expect("due + new head after verdict", r["marker"], "REVIEW due00001,renw0001")
    sk = {x["id"]: x["reason"] for x in r["skipped"]}
    expect("wait skipped", sk.get("wait0001"), "label:wait:owner")
    expect("verdict skipped", sk.get("verd0001"), "verdict:MERGED")
    expect("young skipped", sk.get("yung0001"), "head-young")
    expect("no head skipped", sk.get("nohd0001"), "no-head")
    c0 = r["cards"][0]
    expect("fields", (c0["head"], c0["branch"], c0["worktree"], c0["headSource"]),
           ("aaaaaaa1", "build/x", "~/wt/x", "notes"))
    expect("comment head fields", (r["cards"][1]["head"], r["cards"][1]["branch"]), ("ddddddd2", "build/r"))
    # per-head dedup: same head handed 1 h ago -> skipped; 4 h ago -> due again; a new head -> due again
    d1 = dict(due, metadata={"comments": [ho("aaaaaaa1", now - 60 * M)]})
    expect("dedup holds", review_pass([d1], now, False)["marker"], None)
    d2 = dict(due, metadata={"comments": [ho("aaaaaaa1", now - 240 * M)]})
    expect("dedup expires 3h", review_pass([d2], now, False)["marker"], "REVIEW due00001")
    d3 = dict(due, metadata={"comments": [ho("aaaaaaa1", now - 60 * M), cm("NEW HEAD: aaaaaaa2", now - 12 * M)]})
    expect("new head re-handed", review_pass([d3], now, False)["marker"], "REVIEW due00001")
    d4 = dict(due, metadata={"comments": [ho("aaaaaaa2bc3d4e5f60718293a4b5c6d7e8f9012", now - 5 * M), cm("NEW HEAD: aaaaaaa2", now - 12 * M)]})
    expect("dedup short vs full sha", review_pass([d4], now, False)["marker"], None)
    expect("ack after head", review_pass([dict(due, metadata={"comments": [cm("ACK, reviewing", now - M)]})], now,
                                          False)["marker"], None)
    # stacking: chain base <- mid <- top, given out of order, goes out in merge order in one line
    base = rc("base0001", priority="low", notes="Head SHA: 1111111", events=mv(now - 30 * M))
    mid = rc("midd0001", priority="urgent", notes="Head SHA: 2222222", events=mv(now - 30 * M), labels=["after:base0001"])
    top = rc("topp0001", priority="urgent", notes="Head SHA: 3333333", events=mv(now - 30 * M), labels=["after:midd0001"])
    solo = rc("solo0001", priority="high", notes="Head SHA: 4444444", events=mv(now - 30 * M))
    r = review_pass([top, solo, mid, base], now, False)
    expect("chain order", r["marker"], "REVIEW solo0001,base0001,midd0001,topp0001")
    # base already handed (dedup) and unmerged -> the stacked cards are held behind it
    based = dict(base, metadata={"comments": [ho("1111111", now - 20 * M)]})
    r = review_pass([top, mid, based], now, False)
    expect("held behind unmerged base", (r["marker"], {x["id"]: x["reason"] for x in r["skipped"]}.get("topp0001")),
           (None, "after-unmerged(midd0001)"))
    basem = dict(base, metadata={"comments": [cm("MERGED at 1111111", now - 10 * M)]})
    expect("base merged frees chain", review_pass([top, mid, basem], now, False)["marker"], "REVIEW midd0001,topp0001")
    expect("base done frees", review_pass([mid, dict(base, status="done")], now, False)["marker"], "REVIEW midd0001")
    expect("unknown base holds", review_pass([dict(mid, labels=["after:zzzz9999"])], now, False)["marker"], None)
    # rate limit and fail closed
    recent = dict(verd, metadata={"comments": [ho("ccccccc0", now - 10 * M), cm("MERGED", now - 5 * M)]})
    expect("busy within 30 min", review_pass([due, recent], now, True)["marker"], None)
    expect("idle within 30 min", review_pass([due, recent], now, False)["marker"], "REVIEW due00001")
    old = dict(recent, metadata={"comments": [ho("ccccccc0", now - 40 * M), cm("MERGED", now - 35 * M)]})
    expect("busy after 30 min", review_pass([due, old], now, True)["marker"], "REVIEW due00001")
    expect("sessions unreadable -> skip", review_pass([due], now, None, "x")["marker"], None)
    expect("busy status", reviewer_busy_from({"sessions": [{"status": "done"}, {"status": "running"}]}), True)
    try:
        reviewer_busy_from({"nope": 1})
        fails.append("review sessions shape: no Fail")
    except Fail:
        pass
    # todo pass unchanged: review cards and review hand-off comments do not alter the todo selection
    mixed = todo_cards + [due, renew, dict(todo_cards[0], id="a2", metadata={"comments": [ho("aaaaaaa1", now - M)]})]
    expect("todo unchanged", [c["id"] for c in candidates(mixed, now)[0]], ["f", "c", "a", "a2"])
    # end to end through next: the todo marker is identical, the review rides along
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        cf, idf, sf = (os.path.join(td, n) for n in ("c.json", "i.json", "s.json"))
        json.dump({"cards": todo_cards + [due]}, open(cf, "w"))
        json.dump(idle, open(idf, "w"))
        json.dump(idle_rv, open(sf, "w"))
        o = {"max_night": 4, "max_day": 1, "cards_file": cf, "idle_file": idf, "sessions_file": sf, "now_ms": now,
             "mem_total_mb": 16384, "claudes": 0}
        a = decide(dict(o, review=False))
        b = decide(dict(o))
        expect("next marker unchanged", (line(b), b.get("card")), (line(a), a.get("card")))
        expect("next review", (b["review"]["marker"], "review" in a), ("REVIEW due00001", False))
        json.dump(dict(idle, reasons=["ram(free 20%<30%)"]), open(idf, "w"))
        g = decide(dict(o))
        expect("review runs when gate closed", (g["marker"], g["review"]["marker"]), ("SKIP", "REVIEW due00001"))
        os.remove(sf)
        h = decide(dict(o))
        expect("sessions file missing -> skip", (h["marker"], h["review"]["marker"]), ("SKIP", None))
    # stale list for the daily review
    st = review_stale([dict(due, events=mv(now - 30 * 3600000)), due], now)
    expect("stale 24h", [l.split(" | ")[0] for l in st], ["STALE-REVIEW due00001 30h head aaaaaaa1"])
    return fails


def main(argv):
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    cmd, rest = argv[0], argv[1:]
    start_deadline()
    if cmd == "selftest":
        return selftest()
    if cmd in ("review", "review-stale"):
        try:
            opts = parse(rest)
            now_ms = int(opts.get("now_ms") or time.time() * 1000)
            if cmd == "review-stale":
                lines = review_stale(load_cards(opts), now_ms, opts.get("hours") or REVIEW_STALE_H)
                print("\n".join(lines) if lines else f"OK no card in review for more than {opts.get('hours') or REVIEW_STALE_H} h")
                return 0
            load_cards(opts)
            rv = decide_review(opts, now_ms)
        except Fail as e:
            print(f"FAIL {e}")
            return 1
        if "--json" in rest:
            print(json.dumps(rv, ensure_ascii=False))
        else:
            print(rv["marker"] or f"NONE {rv.get('reason', '')}".strip())
        return 0
    if cmd not in ("next", "check"):
        print(__doc__)
        return 2
    try:
        opts = parse(rest)
        res = decide(opts)
    except Fail as e:
        res = {"marker": "FAIL", "reason": str(e)}
    if cmd == "check":
        rc = 0
        if res["marker"] == "FAIL" and res.get("reason") == AP_MISSING:
            print(f"WARN task-dispatch: {AP_MISSING}")   # a system without the module: `next` still stops with FAIL
        elif res["marker"] == "FAIL":
            print(line(res))
            rc = 1
        else:
            print(f"OK task-dispatch inputs readable (would print: {line(res)[:120]})")
        try:
            level, text = block_check(opts.get("agents_file"), opts.get("template"))
        except Fail as e:
            level, text = "FAIL", f"main workspace block: {e}"
        print(f"{level} {text}")
        if level == "FAIL":
            rc = 1
        try:
            checks = boards_live_check(opts)
        except Fail as e:
            checks = [("FAIL", f"task boards: {e}")]
        for level, text in checks:
            print(f"{level} {text}")
            if level == "FAIL":
                rc = 1
        return rc
    if "--json" in rest:
        print(json.dumps(res, ensure_ascii=False))
    else:
        if (res.get("review") or {}).get("marker"):
            print(res["review"]["marker"])  # before the todo marker, which stays the last line
        print(line(res))
    return 1 if res["marker"] == "FAIL" else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
