#!/usr/bin/env python3
"""pulse.py --once | gateway-watch [--dry-run] | gateway-recover [--dry-run] | check | status | selftest   (module lifecycle, no LLM)

--once    take one pulse: vital signs + the organ check of the current meridian slot + calendar facts, append one line
          to ~/.local/share/lifecycle/pulse.jsonl and rewrite status.json (atomic). Prints `PULSE <iso> ok|anomalies=N`.
          Exit 0 on a completed pulse (anomalies are data, not errors); exit 1 when the pulse itself failed, and that
          exit is written to status.json too (`exit`, `error`).
gateway-watch [--dry-run]
          every 5 min (LaunchAgent ai.altasystem.gateway-watch): probe `openclaw gateway health --json` (same probe as
          the pulse), compare `hostname` with pulse.expected_hostname, update ~/.local/share/lifecycle/gateway-watch.json
          (consecutive failures, down since, last alert). After `watch_threshold` (2) consecutive failures it sends one
          alert, repeats it at most every `watch_repeat_min` (60) while the Gateway stays down, and sends one
          'recovered' message when it is back. Alert only, never a restart. The alert leaves the machine by direct
          HTTPS to the alert channel, never through the OpenClaw Gateway (the thing being watched). Channel and
          credentials: ~/.config/alta/alert.json, mode 600, read at send time only and never
          logged: {"channel": "telegram-bot"|"ntfy", "telegram-bot": {"chat_id": ..., "thread_id": optional,
          "token_source": ...}, "ntfy": {"server": "https://...", "topic": ..., "token_source": optional}}.
          alert.json never holds a token: token_source points to where it lives (env:NAME, file:/path mode 600,
          keychain:<service>[/<account>]) and is resolved at send time. Telegram: sendMessage only.
          One line per run, markers: OK (healthy, or down below the threshold, or already alerted within the hour),
          ALERT (alert or recovered message sent; with --dry-run: would be sent), SKIP (an alert is due but alert.json
          is missing: channel not chosen yet; state is not marked so the alert goes out once the file exists), FAIL
          (send failed, alert.json not mode 600 or unreadable, internal error; exit 1). --dry-run: probe only, no send,
          no state write. Exit 0 otherwise (a down Gateway is data, not a failure of the watcher).
gateway-recover [--dry-run]
          repair of a dead Gateway lock holder (incident 2026-11-26: holder pid died, every restart refused with
          "cannot verify Gateway ownership"). gateway-watch calls it only when lifecycle.json gateway_watch.auto_recover
          is "on" or "dry-run" (default "dry-run": inspect and alert "would recover", never act; "off": not called) and
          after watch_threshold consecutive down ticks; run by hand it acts unless --dry-run. Steps: `openclaw gateway
          recover-lock --json` (inspect only); no lock holder (present false) -> refused "no lock held, nothing to
          recover", alert only, never a restart; then every check must hold, else alert only: one holder PID; holder
          lines are this state dir's lock files or the SQLite owner lease (PostgreSQL never); heartbeat >=
          min_heartbeat_age_s (600); every lock record has that PID, role gateway (else gateway-maintenance-busy), this
          state dir, and the machine digest + PID namespace pinned from the lock record on the last healthy tick, in the
          same boot (never the live hostname); the holder PID is gone or is no openclaw/bun process (PID reuse); no
          openclaw gateway process, no `openclaw update|doctor`, no listener on the port, /healthz failing; the printed
          command is exactly `openclaw gateway recover-lock --confirm <hex fingerprint>`. Then it runs that command once
          per outage (gateway-watch.json recover_outage), restarts through the supervisor, the macOS app that hosts the
          Gateway (a loaded managed Gateway LaunchAgent is refused, manual): wait app_grace_s for the app's own respawn,
          then quit and reopen the app; never a hand-started Gateway, never a launchd restart) and re-probes
          health for restart_wait_s. The watcher alerts the result (AUTO-RECOVERED, or refused/failed with the reason and
          the redacted holders: PID, host, heartbeat age) and appends the same redacted record to
          gateway-recover.jsonl (not pulse.jsonl, whose last line the dispatcher reads as the last pulse; a line only
          when mode, decision or reason change; append-only, rotated to .1 at 500 lines). On its first run in an outage
          it also saves the raw recover-lock --json output, plus whether `sysctl kern.bootsessionuuid` was readable (rc,
          duration), to gateway-recover-raw.jsonl (mode 0600, local evidence only, never alerted; rotated at 50).
          Markers:
          OK, DRY, RECOVERED, REFUSED (exit 3), FAIL (exit 1). Keys under lifecycle.json "gateway_watch":
          auto_recover, min_heartbeat_age_s, recover_timeout_s, restart_wait_s, app_grace_s, app_quit_wait_s,
          app_bundle_id (default ai.openclaw.mac), port (default: the lock record's).
check     read-only: `pulse_fresh` line (age of the last pulse and its exit). Not installed -> OK not-installed.
          Installed and older than 70 min or last exit != 0 -> FAIL (exit 1). Then `gateway_watch` lines: repo plist
          present, installed watcher fresh (last run < 15 min), alert.json mode 600 when present (content never read).
selftest  offline tests (meridian, moon, dedup, check, hostname drift, launchd-disabled agent = paused, watcher debounce / repeat / recovered, Operator
          activity budget: under, at cap, over -> anomaly + main card + alert, recovery after the 24 h window).
status    print status.json.

Budget: < 5 s and < 50 MB for this process (external reads run in parallel: alta-protocol idle, openclaw gateway
health, openclaw automations list, tailscale status, launchctl list; each one bounded by a timeout).
Vital signs: RAM free and swap, disk free, failed or overdue automations, LaunchAgents not loaded or last exit != 0,
Gateway health, tailnet, heavy jobs (and overlaps), modules in phase build (R-037), the idle verdict, and the dispatcher
automation's last trigger evaluation (watchdog pair: the dispatcher watches the pulse, the pulse watches the dispatcher).
Escalation (Fire agent proposal of 2026-11-25 (architect/proposals/), step 6, rule R-043): anomalies are listed in status.json with a 6 h dedup
(`new_anomalies`). The escalation target is the Operator agent: its automation "Operator · pulse anomaly" reads
status.json every 5 min and wakes it on a new anomaly (`escalation: {target: operator}`). Main is the fallback (the
Operator's mother in the watch matrix): when the Operator's automation failed, fired and never ran, or has been running
longer than pulse.operator_run_max_min (default 30; its run timeout is 10 min: the watch matrix checks that the run
happened AND ended), the pulse adds `operator-run-missing(failed|not-started|stuck)` and, once per 6 h (the same
dedup), opens one Workboard card for main (P1, labels module:agent-operator, src:pulse, pulse:<kind>) that the task
dispatcher hands to main. Operator job absent (`not-installed`), disabled (the rollback switch, warning
`operator-disabled`) or automation list unreadable -> target main, and any new anomaly opens one card for main
(kind `unavailable`). At most one open card per kind (run-missing, over-budget, unavailable): while a not-done card of
that kind exists (label pulse:<kind>, or the title prefix for cards opened before the label), no new card is made and
status.json records `woken: card <id> already open`; an unreadable board creates the card (a duplicate beats a
missed wake).
Operator activity budget (Water's control on Fire, Architect 2026-11-25): each pulse counts the Operator's wakes over a
rolling 24 h from `openclaw automations runs <operator job> --json` (finished runs whose trigger fired, status not
skipped) and writes `escalation.budget` = {count, max, over, tokens, max_tokens, window_h} into status.json. Caps:
~/.config/alta/lifecycle.json key "operator": max_wakes_24h (default 12), max_tokens_24h (default null = no token cap;
the run records carry usage.total_tokens). over = count >= max (the cap is the number of wakes allowed), or tokens >=
max_tokens when set. Over budget: anomaly `operator-over-budget(<count>/<max>)`, escalation target main (reason
over-budget), one P1 card for main through wake_main and one alert to the owner through the gateway-watch sender
(direct HTTPS, never the Gateway; SKIP line when alert.json is missing), both at most once per 6 h (the anomaly dedup).
`operator-act anomalies` reads escalation.budget.over and marks no anomaly as new while it is set, so the Operator's
trigger stops firing on its next 5 min evaluation. Recovery is automatic once wakes age out of the 24 h window.
Run history unreadable -> budget {count: null, over: false, error}, warning operator-budget-unreadable.
A down Gateway is escalated outside the Gateway by the gateway-watch mode above. `hostname-drift(<now>!=<expected>)` is
an anomaly when pulse.expected_hostname is set and the machine name changed (incident 2026-11-25: a hostname flip made
the Gateway ownership lock unverifiable).
Calendar facts (moon phase, season, weekday) are recorded only. The checkpoints that run on the lunar phases and the
seasons are module rhythms: `alta-rhythm` (lib/alta_rhythm.py, exact to the minute) and the automation "Daemon · rhythm".

Alta Engine code: no owner values here. Optional config ~/.config/alta/lifecycle.json (or $ALTA_LIFECYCLE_CONFIG), key
"pulse": {"launchagent_prefix": "ai.altasystem.", "dispatcher_job": "Task board · dispatcher", "hemisphere": "north",
"disk_min_free_pct": 10, "overdue_grace_min": 15, "dispatcher_stale_min": 15, "dedup_hours": 6, "expected_hostname": null,
"watch_threshold": 2, "watch_repeat_min": 60, "watch_timeout_s": 20}.
State dir: $ALTA_LIFECYCLE_DIR or ~/.local/share/lifecycle. Local time zone of the machine. python3 >= 3.9, stdlib.
"""
import json, math, os, re, shutil, socket, stat, subprocess, sys, time, traceback
import urllib.error, urllib.parse, urllib.request

HOME = os.path.expanduser("~")
LIFE = os.environ.get("ALTA_LIFECYCLE_DIR") or os.path.join(HOME, ".local/share/lifecycle")
CONFIG_PATH = os.environ.get("ALTA_LIFECYCLE_CONFIG") or os.path.join(HOME, ".config/alta/lifecycle.json")
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
PLIST = os.path.join(HOME, "Library/LaunchAgents/ai.altasystem.pulse.plist")
WATCH_LABEL = "ai.altasystem.gateway-watch"
WATCH_PLIST = os.path.join(HOME, f"Library/LaunchAgents/{WATCH_LABEL}.plist")
WATCH_REPO_PLIST = os.path.join(REPO, "launchagents", f"{WATCH_LABEL}.plist")
ALERT_PATH = os.path.join(HOME, ".config/alta/alert.json")  # no env override: an env var must not redirect alerts
GATEWAY_CMD = ["openclaw", "gateway", "health", "--json"]
WATCH_FRESH_S = 15 * 60
ENV = dict(os.environ, PATH=f"{HOME}/.local/bin:{HOME}/.openclaw/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin")
FRESH_S = 70 * 60
LOG_MAX = 1024 * 1024
DEFAULTS = {"launchagent_prefix": "ai.altasystem.", "dispatcher_job": "Task board · dispatcher", "hemisphere": "north",
            "disk_min_free_pct": 10, "overdue_grace_min": 15, "dispatcher_stale_min": 15, "dedup_hours": 6,
            "ram_warn_free_pct": 15, "escalation_agent": "operator", "escalation_fallback": "main",
            "operator_job": "Operator · pulse anomaly", "operator_run_grace_min": 20, "operator_run_max_min": 30,
            "expected_hostname": None, "watch_threshold": 2, "watch_repeat_min": 60, "watch_timeout_s": 20,
            "operator_max_wakes_24h": 12, "operator_max_tokens_24h": None}
BUDGET_WINDOW_S = 24 * 3600

# Meridian clock (lifecycle plan v2 §3.2). start hour -> (slot, organ, element, role, light check name)
MERIDIAN = [
    (23, "23-01", "Gall bladder", "Wood", "decide and repair", "dispatcher"),
    (1, "01-03", "Liver", "Wood", "plan tomorrow, heavy queue", "heavy-queue"),
    (3, "03-05", "Lung", "Metal", "consolidate", None),
    (5, "05-07", "Large intestine", "Metal", "clean", None),
    (7, "07-09", "Stomach", "Earth", "ingest", None),
    (9, "09-11", "Spleen", "Earth", "index, distribute", None),
    (11, "11-13", "Heart", "Fire", "peak execution", "status-published"),
    (13, "13-15", "Small intestine", "Fire", "quality of outputs", None),
    (15, "15-17", "Bladder", "Water", "queues, disk", "disk"),
    (17, "17-19", "Kidney", "Water", "reserves", "ram-trend"),
    (19, "19-21", "Pericardium", "Fire", "security", None),
    (21, "21-23", "Triple burner", "Fire", "coordinate", "heavy-overlap"),
]
SYNODIC = 29.530588853
NEW_MOON_REF = 947182440  # 2000-01-06 18:14 UTC


def cfg(path=None):
    """Key pulse, plus the Operator budget caps from key operator (max_wakes_24h, max_tokens_24h), the same section
    operator-act reads."""
    try:
        raw = json.load(open(path or CONFIG_PATH)) or {}
    except (OSError, ValueError):
        raw = {}
    c = dict(DEFAULTS, **(raw.get("pulse") or {}))
    g = raw.get("operator") or {}
    if "max_wakes_24h" in g:
        c["operator_max_wakes_24h"] = g["max_wakes_24h"]
    if "max_tokens_24h" in g:
        c["operator_max_tokens_24h"] = g["max_tokens_24h"]
    return c


def slot_for(hour):
    for start, *rest in MERIDIAN:
        if start == 23 and hour in (23, 0):
            return (start, *rest)
        if start != 23 and start <= hour < start + 2:
            return (start, *rest)
    return MERIDIAN[0]


def moon(now_s):
    age = ((now_s - NEW_MOON_REF) / 86400) % SYNODIC
    names = ["new", "waxing crescent", "first quarter", "waxing gibbous", "full", "waning gibbous", "last quarter",
             "waning crescent"]
    return {"age_days": round(age, 2), "phase": names[int((age / SYNODIC) * 8 + 0.5) % 8],
            "illumination": round((1 - math.cos(2 * math.pi * age / SYNODIC)) / 2, 2)}


def season(tm, hemisphere):
    md = tm.tm_mon * 100 + tm.tm_mday
    north = ("winter" if md < 320 or md >= 1221 else "spring" if md < 621 else "summer" if md < 922 else "autumn")
    flip = {"winter": "summer", "summer": "winter", "spring": "autumn", "autumn": "spring"}
    return north if hemisphere != "south" else flip[north]


def start(cmd, err=False):
    try:
        return subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE if err else subprocess.DEVNULL,
                                text=True, env=ENV)
    except OSError:
        return None


def finish(p, timeout, err=False):
    if p is None:
        return (None, "not-found", "") if err else (None, "not-found")
    try:
        out, e = p.communicate(timeout=timeout)
        return (out, p.returncode, e or "") if err else (out, p.returncode)
    except subprocess.TimeoutExpired:
        p.kill()
        p.communicate()
        return (None, "timeout", "") if err else (None, "timeout")


def gateway_verdict(out, rc, err=""):
    """(ok, error) from one `openclaw gateway health --json` run; error is a short one-line reason when not ok."""
    gw = js(out) or {}
    if gw.get("ok"):
        return True, None
    reason = gw.get("error") or gw.get("message")
    if isinstance(reason, dict):
        reason = reason.get("message") or json.dumps(reason)[:200]
    if not reason:
        lines = [l.strip() for l in (err or "").splitlines() if l.strip()]
        reason = lines[-1] if lines else None
    reason = f"rc={rc}" + (f": {reason}" if reason else "")
    return False, re.sub(r"\s+", " ", reason)[:300]


def norm_host(h):
    h = (h or "").strip().lower()
    return h[:-6] if h.endswith(".local") else h


def current_hostname():
    try:
        r = subprocess.run(["/bin/hostname"], capture_output=True, text=True, timeout=2)
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        pass
    return socket.gethostname()


def hostname_drift(current, expected):
    """Anomaly string when the machine name differs from the configured one, None otherwise (or when unset)."""
    if not expected:
        return None
    if norm_host(current) == norm_host(expected):
        return None
    return f"hostname-drift({norm_host(current)}!={norm_host(expected)})"


def js(out):
    if not out or "{" not in out:
        return None
    try:
        return json.loads(out[out.index("{"):])
    except ValueError:
        return None


def swap_used_mb():
    try:
        r = subprocess.run(["/usr/sbin/sysctl", "-n", "vm.swapusage"], capture_output=True, text=True, timeout=2)
        m = re.search(r"used = ([\d.]+)M", r.stdout)
        return float(m.group(1)) if m else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def build_modules():
    try:
        return len(re.findall(r"^\s+phase:\s*build\b", open(os.path.join(REPO, "MANIFEST.yaml")).read(), re.M))
    except OSError:
        return None


def disabled_labels(text):
    """Labels marked disabled in `launchctl print-disabled gui/<uid>` output (`"label" => disabled`, or `=> true` on
    older macOS). Unreadable output gives an empty set, so nothing is excused and the old not-loaded check stands."""
    return {m.group(1) for m in re.finditer(r'"([^"]+)"\s*=>\s*(?:disabled|true)\b', text or "")}


def launchagents(listing, prefix, disabled=None):
    """Installed vs loaded LaunchAgents under prefix. An installed plist that is not loaded but launchd-disabled
    (`launchctl disable`, how an owner pauses a module while keeping its plist for its own check) is reported in
    `paused`, as info, not in `bad` (card 16dcbfdd: paused alta-protocol woke Operator every run; WP1)."""
    disabled = disabled or set()
    loaded = {}
    for line in (listing or "").splitlines()[1:]:
        parts = line.split(None, 2)
        if len(parts) == 3 and parts[2].startswith(prefix):
            loaded[parts[2]] = {"pid": None if parts[0] == "-" else parts[0], "last_exit": parts[1]}
    installed = []
    d = os.path.join(HOME, "Library/LaunchAgents")
    for f in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        if f.startswith(prefix) and f.endswith(".plist"):
            installed.append(f[:-6])
    bad, paused = [], []
    for lab in installed:
        if lab not in loaded and lab in disabled:
            paused.append(lab)
        elif lab not in loaded:
            bad.append(f"{lab}:not-loaded")
        elif loaded[lab]["last_exit"] not in ("0", "-") and not loaded[lab]["pid"]:
            bad.append(f"{lab}:exit-{loaded[lab]['last_exit']}")
    return {"installed": len(installed), "loaded": len(loaded), "bad": bad, "paused": paused}


# Error texts the cron runtime writes for a run that a gateway restart or a slow trigger evaluation cut short. On a
# trigger job (`every`+trigger) lastRunStatus only changes when the trigger fires again, so after one such error a
# healthy job that keeps returning fire:false would stay "failing" for days (card d7c39743: the 27/11 15:04-15:19
# restarts flagged reMarkable watcher, DJI import and the dispatcher, and woke main through operator-run-missing).
TRANSIENT_ERRORS = (("interrupted by gateway restart", "gateway-restart"),
                    ("trigger evaluation failed (timeout)", "trigger-timeout"),
                    ("cron trigger evaluation failed", "trigger-error"))


def error_class(st):
    """Reason class of a job's last error (no raw text: it can hold account names)."""
    err = str(st.get("lastError") or "").lower()
    # Specific actionable causes precede the generic trigger wrapper. Never emit raw errors.
    if any(n in err for n in ("quota", "usage limit", "rate limit", "rate_limit", "insufficient credits", "billing")):
        return "quota"
    if any(n in err for n in ("account", "unauthorized", "authentication", "invalid api key", "invalid_api_key", "oauth")):
        return "account"
    if "trigger" in err and any(n in err for n in ("syntaxerror", "syntax error", "parse", "unexpected token", "invalid json")):
        return "trigger-parse"
    for needle, cls in TRANSIENT_ERRORS:
        if needle in err:
            return cls
    if (st.get("consecutiveErrors") or 0) > 0 and not err:
        return "consecutive-errors"
    return "run-error" if err else "unknown"


def automation_failure_anomalies(autos):
    """Keep the anomaly prefix and name; add the job id and safe reason for runbook routing.

    Both the Operator and fallback incident notes consume these same strings.
    Legacy failing/failing_detail status fields remain available to existing readers.
    """
    return [f"automation-failing({d['name']}; id={d.get('id') or 'unknown'}; class={d['class']})"
            for d in autos["failing_detail"]]


def recovered_trigger_job(j, st):
    """True when the last error is a transient class and the trigger has been evaluated cleanly since that run ended
    (no consecutive errors): the job is healthy, only its last fired run was cut short. Real run errors stay failing."""
    if not j.get("trigger") or (st.get("consecutiveErrors") or 0) > 0:
        return False
    if error_class(st) not in ("gateway-restart", "trigger-timeout", "trigger-error"):
        return False
    end = (st.get("lastRunAtMs") or 0) + (st.get("lastDurationMs") or 0)
    ev = st.get("lastTriggerEvalAtMs") or 0
    return bool(ev) and ev > end


def automations(data, now_ms, c):
    jobs = (data or {}).get("jobs") or []
    failing, overdue, disp, detail = [], [], None, []
    grace = c["overdue_grace_min"] * 60000
    for j in jobs:
        st = j.get("state") or {}
        name = j.get("name") or j.get("id")
        if j.get("name") == c["dispatcher_job"] or j.get("id") == c["dispatcher_job"]:
            ev = st.get("lastTriggerEvalAtMs") or st.get("lastRunAtMs")
            disp = {"id": j.get("id"), "enabled": j.get("enabled"), "last_eval_ms": ev,
                    "consecutive_errors": st.get("consecutiveErrors", 0),
                    "stale": bool(j.get("enabled")) and (not ev or now_ms - ev > c["dispatcher_stale_min"] * 60000)}
        if not j.get("enabled") or name == c.get("operator_job"):
            continue  # the Operator's own job is judged by operator_state (operator-run-missing wakes main, not itself)
        if ((st.get("consecutiveErrors") or 0) > 0 or (st.get("lastRunStatus") or j.get("lastRunStatus")) == "error") \
                and not recovered_trigger_job(j, st):
            failing.append(name)
            detail.append({"name": name, "id": j.get("id"), "class": error_class(st)})
        nxt = st.get("nextRunAtMs")
        if nxt and now_ms - nxt > grace and (j.get("schedule") or {}).get("kind") != "at":
            overdue.append(name)
    return {"jobs": len(jobs), "failing": failing, "failing_detail": detail, "overdue": overdue}, disp


def operator_state(data, now_ms, c):
    """Escalation target from the Operator's wake automation (watch matrix R-043: pulse = its controller, main = its
    mother). Returns (escalation dict, anomaly or None, warning or None). No raw error text (it can hold account names)."""
    jobs = (data or {}).get("jobs") or []
    j = next((x for x in jobs if x.get("name") == c["operator_job"] or x.get("id") == c["operator_job"]), None)
    primary, fb = c["escalation_agent"], c["escalation_fallback"]
    if data is None:
        return {"target": fb, "reason": "automations-unreadable"}, None, None
    if j is None:
        return {"target": fb, "reason": "not-installed"}, None, None
    if not j.get("enabled"):
        return {"target": fb, "reason": "disabled", "job": j.get("id")}, None, "operator-disabled"
    st = j.get("state") or {}
    status = st.get("lastRunStatus") or st.get("lastStatus") or j.get("lastRunStatus")
    reason = None
    if ((st.get("consecutiveErrors") or 0) > 0 or status == "error") and not recovered_trigger_job(j, st):
        reason = "failed"
    else:
        fire = st.get("lastTriggerFireAtMs") or 0
        end = (st.get("lastRunAtMs") or 0) + (st.get("lastDurationMs") or 0)
        grace = c["operator_run_grace_min"] * 60000
        running = st.get("runningAtMs") or 0
        if running and now_ms - running > c["operator_run_max_min"] * 60000:
            reason = "stuck"  # watch matrix: the run must happen AND end; a run flag older than the bound is not health
        elif fire and not running and fire > end + 5 * 60000 and now_ms - fire > grace:
            reason = "not-started"
    if reason:
        return {"target": fb, "reason": reason, "job": j.get("id")}, f"operator-run-missing({reason})", None
    return {"target": primary, "job": j.get("id")}, None, None


def operator_runs_cmd(job_id):
    return ["openclaw", "automations", "runs", job_id, "--json", "--limit", "200", "--sort", "desc"]  # CLI max 200; saturates far above any cap


def operator_budget(runs, now_ms, c):
    """Activity budget of the Operator over the rolling 24 h window from its run records (None = unreadable).
    A wake = a finished run whose trigger fired and whose status is not skipped."""
    mx, mt = c["operator_max_wakes_24h"], c["operator_max_tokens_24h"]
    b = {"count": None, "max": mx, "over": False, "tokens": None, "max_tokens": mt, "window_h": BUDGET_WINDOW_S // 3600}
    if runs is None:
        return dict(b, error="runs-unreadable")
    since = now_ms - BUDGET_WINDOW_S * 1000
    wakes = [e for e in runs if e.get("action", "finished") == "finished" and e.get("triggerFired") is not False
             and e.get("status") != "skipped" and (e.get("runAtMs") or e.get("ts") or 0) >= since]
    tokens = sum(int(((e.get("usage") or {}).get("total_tokens")) or 0) for e in wakes)
    over = len(wakes) >= mx or (mt is not None and tokens >= mt)
    return dict(b, count=len(wakes), tokens=tokens, over=over)


def budget_anomaly(b):
    if not b.get("over"):
        return None
    if b["count"] >= b["max"]:
        return f"operator-over-budget({b['count']}/{b['max']})"
    return f"operator-over-budget({b['tokens']}/{b['max_tokens']} tokens)"


WAKE_TRIGGERS = ("operator-run-missing", "operator-over-budget")
# Escalation reasons where the Operator cannot be woken at all: main is the target and gets every new anomaly.
UNAVAILABLE = ("not-installed", "disabled", "automations-unreadable")
# One open card per wake kind: label (new cards) and title prefix (cards opened before the kind label existed).
WAKE_KINDS = {"over-budget": "Operator over budget", "run-missing": "Operator run missing",
              "unavailable": "Operator unavailable"}


def open_wake_card(kind, lister=None):
    """Id of a not-done Workboard card for this wake kind, None when there is none, "?" when the board is unreadable
    (the caller then creates the card: a duplicate is cheaper than a missed wake)."""
    cmd = ["openclaw", "workboard", "list", "--json"]
    try:
        if lister:
            out = lister(cmd)
        else:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=20, env=ENV)
            out = r.stdout if r.returncode == 0 else None
        d = js(out)
        cards = d.get("cards") if isinstance(d, dict) else d
        if not isinstance(cards, list):
            return "?"
    except Exception:
        return "?"
    for k in cards:
        labels = k.get("labels") or []
        if k.get("status") == "done" or k.get("archivedAt") or "src:pulse" not in labels:
            continue
        if f"pulse:{kind}" in labels or (k.get("title") or "").startswith(WAKE_KINDS[kind]):
            return k.get("id") or "?"
    return None


def wake_main(new_anomalies, esc, runner=None, lister=None):
    """Fallback wake of main: one Workboard card when a new operator-run-missing or operator-over-budget anomaly appears,
    or when the Operator is unavailable (not installed, disabled, automations unreadable) and any new anomaly appears
    (already deduped 6 h by the pulse). At most one open card per wake kind: when one is still open (not done), no new
    card is made. Returns the wake result text recorded in status.json; never raises."""
    if esc.get("target") == "operator" or not new_anomalies:
        return None
    miss = [a for a in new_anomalies if a.startswith(WAKE_TRIGGERS)]
    unavailable = esc.get("reason") in UNAVAILABLE
    if not miss and not unavailable:
        return None
    kind = "unavailable" if not miss else ("over-budget" if miss[0].startswith("operator-over-budget") else "run-missing")
    existing = open_wake_card(kind, lister)
    if existing and existing != "?":
        return f"card {existing} already open"
    others = [a for a in new_anomalies if not a.startswith(WAKE_TRIGGERS)][:10]
    pending = ("Pending new anomalies: " + (", ".join(others) or "none") + ". Rollback of the Operator: disable its "
               "automation, restore the openclaw.json backup taken before its last config change.")
    if kind == "unavailable":
        why = {"not-installed": "its wake automation is not installed", "disabled": "its wake automation is disabled "
               "(the rollback switch)", "automations-unreadable": "the automation list is unreadable"}[esc["reason"]]
        title = f"Operator unavailable ({esc['reason']}): handle {len(others)} new pulse anomalies"
        notes = ("Source: pulse.py fallback wake (watch matrix R-043: main is the Operator's mother). The Operator cannot "
                 f"be woken: {why}, so status.json targets main. Handle the anomalies yourself (status: `pulse.py "
                 "status`, runbooks in the Operator's repo) or re-enable the Operator. New anomalies: "
                 + (", ".join(others) or "none") + ". While this card is open, later anomalies stay in status.json "
                 "without a new card; close it when handled.")
    elif kind == "over-budget":
        b = esc.get("budget") or {}
        title = f"Operator over budget ({miss[0][21:-1]} in 24 h): take over its incidents"
        notes = ("Source: pulse.py Operator activity budget (Water controls Fire, Architect 2026-11-25). The Operator's "
                 f"automation \"{esc.get('job') or '?'}\" woke {b.get('count')} times in 24 h (cap {b.get('max')}, "
                 f"tokens {b.get('tokens')}, token cap {b.get('max_tokens')}). Its wakes are suppressed "
                 "(operator-act anomalies marks nothing new) until older wakes leave the 24 h window. Check why it "
                 "loops (`openclaw automations runs <job>`, its incident cards), then handle the anomalies yourself. "
                 + pending)
    else:
        title = f"Operator run missing ({miss[0][21:-1]}): take over its incidents"
        notes = ("Source: pulse.py fallback wake (Fire agent proposal of 2026-11-25 (architect/proposals/), step 6, R-043: main is the "
                 f"Operator's mother). The Operator's automation \"{esc.get('job') or '?'}\" {miss[0]}: its wake did "
                 "not produce a finished run. Check `openclaw automations runs <job>` and the operator agent (exec "
                 "allowlist, model account), then handle the pending anomalies yourself. " + pending)
    cmd = ["openclaw", "workboard", "create", title,
           "--agent", "main", "--priority", "high", "--labels", f"module:agent-operator,src:pulse,pulse:{kind}",
           "--notes", notes, "--json"]
    try:
        if runner:
            out = runner(cmd)
        else:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=20, env=ENV)
            if r.returncode != 0:
                return f"card-failed(exit {r.returncode})"
            out = r.stdout
        d = js(out) or {}
        cid = (d.get("card") or d).get("id")
        return f"card {cid}" if cid else "card-created(no id)"
    except Exception as e:  # the pulse records its own fallback failure; it never dies on it
        return f"card-failed({e.__class__.__name__})"


def budget_alert(new_anomalies, esc, now_s, alert_path=None, sender=None):
    """Tell the owner once per new operator-over-budget anomaly (6 h dedup) through the gateway-watch sender: direct
    HTTPS, never the Gateway. Returns the marker line (ALERT / SKIP / FAIL) or None when nothing is due."""
    over = [a for a in new_anomalies if a.startswith("operator-over-budget")]
    if not over:
        return None
    b = esc.get("budget") or {}
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(now_s))
    text = (f"[alta] Operator over its activity budget: {b.get('count')} wakes in 24 h (cap {b.get('max')}, tokens "
            f"{b.get('tokens')}). Its wakes are suspended until the window frees; main has a P1 card "
            f"({esc.get('woken') or 'card pending'}).")
    conf, problem = load_alert(alert_path)
    if problem == "missing":
        return f"SKIP {stamp} operator-over-budget alert due but alert channel unset (no alert.json, decision pending)"
    if problem:
        return f"FAIL {stamp} operator-over-budget alert due, alert.json {problem}"
    try:
        sent, why = (sender or send_alert)(conf, text)
    except Exception as e:
        sent, why = False, e.__class__.__name__
    return (f"ALERT {stamp} operator-over-budget sent ({why})" if sent
            else f"FAIL {stamp} operator-over-budget alert send failed ({why})")


OPERATOR_ACT = os.path.join(REPO, "agents", "operator", "operator-act")


def audit_anomalies(autos_data, now_s, loader=None):
    """Watcher of the AUDIT holder (R-043, Fire controls Metal; the pulse senses, the Operator acts). One identity
    anomaly `audit-missed(<kind>:<date>)` per missed Reviewer review (daily, weekly, monthly), computed by
    operator-act's own audit_state (single source of the due times, grace and report names). operator-act maps it to
    runbook audit-run-missed. Returns (anomalies, warning or None); never raises."""
    if not isinstance(autos_data, dict) or not isinstance(autos_data.get("jobs"), list):
        return [], None  # automations-unreadable is already an anomaly
    try:
        if loader:
            oa = loader()
        else:
            import importlib.machinery, importlib.util
            ld = importlib.machinery.SourceFileLoader("operator_act", OPERATOR_ACT)
            spec = importlib.util.spec_from_loader("operator_act", ld)
            oa = importlib.util.module_from_spec(spec)
            ld.exec_module(oa)
        c = oa.cfg()
        out = []
        for kind in c["audit"]["reviews"]:
            r = oa.audit_state(kind, c, now_s, autos_data["jobs"])
            if r and r.get("missed"):
                out.append(f"audit-missed({kind}:{r['date']})")
        return out, None
    except Exception as e:
        return [], f"audit-check-unavailable({e.__class__.__name__})"


def take_pulse(c, now_s=None):
    t0 = time.time()
    now_s = now_s or t0
    now_ms = int(now_s * 1000)
    tm = time.localtime(now_s)
    procs = {
        "idle": start(["alta-protocol", "idle", "--json"]),
        "gateway": start(GATEWAY_CMD),
        "autos": start(["openclaw", "automations", "list", "--all", "--json"]),   # --all: a disabled job is not a missing one
        "tail": start(["tailscale", "status", "--json"]) if shutil.which("tailscale", path=ENV["PATH"]) else None,
        "launchctl": start(["/bin/launchctl", "list"]),
        "disabled": start(["/bin/launchctl", "print-disabled", f"gui/{os.getuid()}"]),
    }
    deadline = t0 + 4.0
    res = {}
    for k, p in procs.items():
        res[k] = finish(p, max(0.2, deadline - time.time()))
    anomalies, warnings = [], []

    idle = js(res["idle"][0]) or {}
    if not idle and res["idle"][1] == "not-found":
        warnings.append("idle-not-installed")   # alta-protocol is an owner tool, not shipped by the Engine: no alarm
    elif not idle:
        anomalies.append(f"idle-unreadable({res['idle'][1]})")
    mem = idle.get("mem_free_pct")
    swap = swap_used_mb()
    if mem is not None and mem < c["ram_warn_free_pct"]:
        anomalies.append(f"ram-low({mem}%)")
    heavy = idle.get("heavy") or []
    if len(heavy) > 1:
        anomalies.append("heavy-overlap(" + ",".join(heavy) + ")")

    du = shutil.disk_usage(HOME)
    disk_pct = round(du.free * 100 / du.total, 1)
    if disk_pct < c["disk_min_free_pct"]:
        anomalies.append(f"disk-low({disk_pct}%)")

    gateway_ok, _ = gateway_verdict(*res["gateway"])
    if not gateway_ok:
        anomalies.append(f"gateway-down({res['gateway'][1]})")

    host = current_hostname()
    drift = hostname_drift(host, c.get("expected_hostname"))
    if drift:
        anomalies.append(drift)
    elif not c.get("expected_hostname"):
        warnings.append("expected-hostname-unset")

    autos_data = js(res["autos"][0])
    autos, disp = automations(autos_data, now_ms, c)
    esc, g_anom, g_warn = operator_state(autos_data, now_ms, c)
    if g_anom:
        anomalies.append(g_anom)
    if g_warn:
        warnings.append(g_warn)
    if esc.get("job"):
        rr = finish(start(operator_runs_cmd(esc["job"])), 3.0)
        rd = js(rr[0])
        budget = operator_budget(rd.get("entries") if isinstance(rd, dict) else None, now_ms, c)
        esc, b_anom = apply_budget(esc, budget, c)
        if b_anom:
            anomalies.append(b_anom)
        if budget.get("error"):
            warnings.append("operator-budget-unreadable")
    a_anoms, a_warn = audit_anomalies(autos_data, now_s)
    anomalies.extend(a_anoms)
    if a_warn:
        warnings.append(a_warn)
    if res["autos"][0] is None or not js(res["autos"][0]):
        anomalies.append(f"automations-unreadable({res['autos'][1]})")
    anomalies.extend(automation_failure_anomalies(autos))
    for n in autos["overdue"]:
        anomalies.append(f"automation-overdue({n})")
    if disp is None:
        warnings.append("dispatcher-not-installed")
    elif disp["stale"]:
        anomalies.append("dispatcher-stale")

    ts = js(res["tail"][0]) if res["tail"] else None
    tailnet = None
    if ts:
        tailnet = {"backend": ts.get("BackendState"), "online": (ts.get("Self") or {}).get("Online")}
        if ts.get("BackendState") != "Running":
            anomalies.append(f"tailnet-{ts.get('BackendState')}")
    la = launchagents(res["launchctl"][0], c["launchagent_prefix"], disabled_labels(res["disabled"][0]))
    for b in la["bad"]:
        anomalies.append(f"launchagent({b})")

    nb = build_modules()
    if nb is not None and nb > 2:
        warnings.append(f"build-slots({nb}>2, R-037)")

    start_h, slot, organ, element, role, check = slot_for(tm.tm_hour)
    organ_check = {"name": check or "planned-v2"}
    if check == "dispatcher":
        organ_check["result"] = "stale" if disp and disp["stale"] else ("ok" if disp else "not-installed")
    elif check == "heavy-queue":
        organ_check["result"] = "busy(" + ",".join(heavy) + ")" if heavy else "free"
    elif check == "status-published":
        organ_check["result"] = "planned-v2"  # nothing checked yet; never report ok without a probe
    elif check == "disk":
        organ_check["result"] = f"{disk_pct}% free"
    elif check == "ram-trend":
        organ_check["result"] = f"free {mem}%, swap {swap} MB"
    elif check == "heavy-overlap":
        organ_check["result"] = "overlap" if len(heavy) > 1 else "none"

    return {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z", tm), "ts_s": int(now_s),
        "slot": {"slot": slot, "organ": organ, "element": element, "role": role, "check": organ_check},
        "idle": {"idle": idle.get("idle"), "reasons": idle.get("reasons"), "night": idle.get("night"),
                 "hid_idle_s": idle.get("hid_idle_s")},
        "vitals": {"mem_free_pct": mem, "swap_used_mb": swap, "disk_free_pct": disk_pct, "heavy": heavy,
                   "gateway_ok": gateway_ok, "hostname": host, "tailnet": tailnet, "automations": autos, "launchagents": la,
                   "build_modules": nb, "dispatcher": disp},
        "calendar": {"weekday": time.strftime("%A", tm), "sunday": tm.tm_wday == 6, "moon": moon(now_s),
                     "season": season(tm, c["hemisphere"])},
        "anomalies": anomalies, "warnings": warnings, "escalation": esc,
        "duration_ms": int((time.time() - t0) * 1000),
    }


def apply_budget(esc, budget, c):
    """(escalation with budget, anomaly or None). Over budget moves the target to main: the Operator is suppressed."""
    esc = dict(esc, budget=budget)
    anom = budget_anomaly(budget)
    if anom and esc.get("target") == c["escalation_agent"]:
        esc.update(target=c["escalation_fallback"], reason="over-budget")
    return esc, anom


# Measured anomalies carry a value in parentheses (ram-low(12%)): dedup on the name only, so a changing value is not
# "new". Identity anomalies (automation-failing(X), launchagent(Y)) keep the argument: each X is its own anomaly.
MEASURED = {"ram-low", "disk-low", "heavy-overlap", "gateway-down", "idle-unreadable", "automations-unreadable",
            "hostname-drift", "operator-over-budget"}


def dedup_key(a):
    name = a.split("(", 1)[0]
    return name if name in MEASURED else a


def dedup(anoms, now_s, hours, life=None):
    p = os.path.join(life or LIFE, "seen.json")
    try:
        seen = json.load(open(p))
    except (OSError, ValueError):
        seen = {}
    key = dedup_key
    new = [a for a in anoms if now_s - seen.get(key(a), 0) > hours * 3600]
    for a in new:
        seen[key(a)] = int(now_s)
    seen = {k: v for k, v in seen.items() if now_s - v < 7 * 86400}
    write_atomic(p, json.dumps(seen))
    return new


def write_atomic(path, text):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        f.write(text)
    os.replace(tmp, path)


def rotate_log(name="pulse.log"):
    p = os.path.join(LIFE, name)
    try:
        if os.path.getsize(p) > LOG_MAX:
            os.replace(p, p + ".1")
    except OSError:
        pass


def once():
    os.makedirs(LIFE, exist_ok=True)
    rotate_log()
    c = cfg()
    now_s = time.time()
    try:
        rec = take_pulse(c, now_s)
        rec["new_anomalies"] = dedup(rec["anomalies"], now_s, c["dedup_hours"])
        woken = wake_main(rec["new_anomalies"], rec["escalation"])
        if woken:
            rec["escalation"] = dict(rec["escalation"], woken=woken)
        alert_line = budget_alert(rec["new_anomalies"], rec["escalation"], now_s)
        if alert_line:
            print(alert_line)
            rec["escalation"] = dict(rec["escalation"], alerted=alert_line.split(" ", 1)[0])
        rec["exit"] = 0
    except Exception as e:  # the pulse must record its own failure for the watchdog
        traceback.print_exc()
        rec = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(now_s)), "ts_s": int(now_s), "exit": 1,
               "error": f"{e.__class__.__name__}: {e}"[:300]}
    with open(os.path.join(LIFE, "pulse.jsonl"), "a") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    # a failed pulse has no escalation reading: the dispatcher's PULSE_STALE watchdog wakes main
    status = dict(rec, escalation=rec.get("escalation") or {"target": cfg()["escalation_fallback"], "reason": "pulse-failed"},
                  pulse_fresh={"last_ts": rec["ts"], "age_s": 0, "exit": rec["exit"]})
    write_atomic(os.path.join(LIFE, "status.json"), json.dumps(status, ensure_ascii=False, indent=1))
    if rec["exit"]:
        print(f"ERROR pulse failed: {rec.get('error')}", file=sys.stderr)
        return 1
    n = len(rec["anomalies"])
    print(f"PULSE {rec['ts']} {'ok' if not n else 'anomalies=' + str(n)} slot={rec['slot']['slot']} "
          f"{rec['duration_ms']}ms")
    return 0


# ---------------------------------------------------------------- gateway-watch (alert outside the Gateway)

def watch_decide(state, ok, error, now_s, threshold=2, repeat_s=3600):
    """Pure state machine. Returns (new_state, action), action in None | 'alert' | 'repeat' | 'recovered'.
    The caller marks the alert as delivered (mark_sent) only after a successful send, so an unsent alert is retried
    on the next run."""
    s = dict(state or {})
    s.setdefault("consecutive_failures", 0)
    s.setdefault("alerted", False)
    s["last_check_s"] = int(now_s)
    if ok:
        s["last_ok_s"] = int(now_s)
        action = "recovered" if s["alerted"] else None
        if not s["alerted"]:
            s["consecutive_failures"] = 0
            s["down_since_s"] = None
        return s, action
    s["consecutive_failures"] += 1
    s["last_error"] = error
    if not s.get("down_since_s") or s["consecutive_failures"] == 1:
        s["down_since_s"] = int(now_s)
    if s["consecutive_failures"] < threshold:
        return s, None
    if not s["alerted"]:
        return s, "alert"
    if now_s - (s.get("last_alert_s") or 0) >= repeat_s:
        return s, "repeat"
    return s, None


def mark_sent(s, action, now_s):
    s = dict(s)
    if action == "recovered":
        s.update(alerted=False, consecutive_failures=0, down_since_s=None, last_recovered_s=int(now_s))
    else:
        s.update(alerted=True, last_alert_s=int(now_s))
    return s


def hhmm(ts):
    return time.strftime("%H:%M", time.localtime(ts)) if ts else "?"


def alert_text(action, s, host, expected, now_s, note=None):
    exp = (f"expected {norm_host(expected)}" + (" (DRIFT)" if hostname_drift(host, expected) else " (match)")
           if expected else "expected hostname not configured")
    since = s.get("down_since_s")
    mins = int((now_s - since) // 60) if since else 0
    if action == "recovered":
        return (f"[alta] OpenClaw Gateway recovered on {norm_host(host)} at {hhmm(now_s)} "
                f"(down since {hhmm(since)}, about {mins} min). Hostname: {norm_host(host)}, {exp}.")
    head = "still DOWN" if action == "repeat" else "DOWN"
    return (f"[alta] OpenClaw Gateway {head} on {norm_host(host)} since {hhmm(since)} (about {mins} min, "
            f"{s.get('consecutive_failures')} failed checks). Hostname: {norm_host(host)}, {exp}. "
            f"Last health error: {s.get('last_error') or 'none'}. "
            + (note or "Alert only, no restart attempted."))


def recover_note(mode, rec):
    verb = {"would-recover": "would recover (dry-run, nothing done)"}.get(rec["decision"], rec["decision"])
    return (f"Auto-recovery ({mode}): {verb}: {rec['reason']}. Lock holders: {redact_holders(rec['holders'])}.")


def alert_file_mode(path=None):
    """Permission bits of alert.json without reading it; None when absent."""
    try:
        return stat.S_IMODE(os.stat(path or ALERT_PATH).st_mode)
    except FileNotFoundError:
        return None


def resolve_token(source):
    """(value, problem) for a token_source reference; the value is never printed or written anywhere.
    env:NAME | file:/abs/path (mode 600) | keychain:<service>[/<account>] (macOS login keychain, /usr/bin/security).
    openclaw-store:<id> is refused: OpenClaw protected store values are write-only by design (no reveal path), and
    this watcher does not read the Gateway's state database behind its back."""
    if not isinstance(source, str) or ":" not in source:
        return None, "token_source missing or not <scheme>:<ref>"
    scheme, ref = source.split(":", 1)
    val = None
    if scheme == "env":
        val = os.environ.get(ref)
    elif scheme == "file":
        p = os.path.expanduser(ref)
        try:
            if stat.S_IMODE(os.stat(p).st_mode) & 0o077:
                return None, "token_source file not mode 600"
            val = open(p).read()
        except OSError as e:
            return None, f"token_source file unreadable ({e.__class__.__name__})"
    elif scheme == "keychain":
        svc, _, acct = ref.partition("/")
        cmd = ["/usr/bin/security", "find-generic-password", "-s", svc] + (["-a", acct] if acct else []) + ["-w"]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
            val = r.stdout if r.returncode == 0 else None
        except (OSError, subprocess.TimeoutExpired) as e:
            return None, f"token_source keychain error ({e.__class__.__name__})"
    elif scheme == "openclaw-store":
        return None, "token_source openclaw-store is write-only (no reveal); use keychain:, file: or env:"
    else:
        return None, f"token_source scheme {scheme!r} unsupported"
    val = (val or "").strip()
    return (val, None) if val else (None, f"token_source {scheme}: resolves empty")


def load_alert(path=None):
    """(config, problem). problem is 'missing' or a short reason; content is never printed."""
    path = path or ALERT_PATH
    mode = alert_file_mode(path)
    if mode is None:
        return None, "missing"
    if mode & 0o077:
        return None, f"mode {mode:o}, must be 600"
    try:
        conf = json.load(open(path))
    except (OSError, ValueError) as e:
        return None, f"unreadable ({e.__class__.__name__})"
    ch = conf.get("channel") or "telegram-bot"
    if ch not in SENDERS:
        return None, f"unknown channel {ch!r}"
    sub = conf.get(ch) or {}
    if "token" in sub:
        return None, "inline token not allowed, use token_source"
    if ch == "telegram-bot" and (not sub.get("chat_id") or not sub.get("token_source")):
        return None, "telegram-bot needs chat_id and token_source"
    if ch == "ntfy" and not sub.get("topic"):
        return None, "ntfy needs a topic"
    return conf, None


def _secret_free(msg, secret):
    return msg.replace(secret, "***") if secret else msg


def telegram_request(c, token, text):
    """The only Telegram call in this file: sendMessage. Nothing here reads updates or touches the bot's webhook, so
    it never competes with the Gateway, which is the single reader of the same bot."""
    if not token or not c.get("chat_id"):
        raise ValueError("telegram-bot needs a token and chat_id")
    data = {"chat_id": str(c["chat_id"]), "text": text, "disable_web_page_preview": "true"}
    if c.get("thread_id"):
        data["message_thread_id"] = str(c["thread_id"])
    return urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage",
                                  data=urllib.parse.urlencode(data).encode(), method="POST")


def ntfy_request(c, token, text):
    server = (c.get("server") or "https://ntfy.sh").rstrip("/")
    if not server.startswith("https://") or not c.get("topic"):
        raise ValueError("ntfy needs an https server and a topic")
    h = {"Title": "Alta alert", "Priority": "high", "Tags": "rotating_light"}
    if token:
        h["Authorization"] = f"Bearer {token}"
    return urllib.request.Request(f"{server}/{urllib.parse.quote(str(c['topic']))}", data=text.encode(), headers=h,
                                  method="POST")


SENDERS = {"telegram-bot": telegram_request, "ntfy": ntfy_request}


def send_alert(conf, text, timeout=15):
    """Direct HTTPS to the alert channel (never through the OpenClaw Gateway). Returns (ok, reason). The token is
    resolved here, at send time, and never logged; reasons never include the URL or headers."""
    ch = conf.get("channel") or "telegram-bot"
    sub = conf.get(ch) or {}
    token = None
    if sub.get("token_source"):
        token, problem = resolve_token(sub["token_source"])
        if problem:
            return False, f"{ch} {problem}"
    try:
        req = SENDERS[ch](sub, token, text)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return 200 <= r.status < 300, f"{ch} http {r.status}"
    except urllib.error.HTTPError as e:
        return False, f"{ch} http {e.code}"
    except Exception as e:
        return False, _secret_free(f"{ch} {e.__class__.__name__}: {e}"[:200], token)


def probe_gateway(timeout):
    return gateway_verdict(*finish(start(GATEWAY_CMD, err=True), timeout, err=True))


def gateway_watch(dry_run=False, c=None, now_s=None, life=None, alert_path=None, probe=None, host=None, sender=None,
                  g=None, rio=None):
    c = c or cfg()
    g = g or dict(GW_DEFAULTS, auto_recover="off")  # watch_main passes gw_cfg(); callers without g stay alert-only
    life = life or LIFE
    now_s = now_s or time.time()
    sp = os.path.join(life, "gateway-watch.json")
    try:
        state = json.load(open(sp))
    except (OSError, ValueError):
        state = {}
    ok, err = (probe or probe_gateway)(c["watch_timeout_s"])
    host = host or current_hostname()
    expected = c.get("expected_hostname")
    drift = hostname_drift(host, expected)
    s, action = watch_decide(state, ok, err, now_s, int(c["watch_threshold"]), int(c["watch_repeat_min"]) * 60)
    s["hostname"] = host
    hs = f"host={norm_host(host)}" + (" DRIFT" if drift else "" if expected else " expected-unset")
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(now_s))
    rc = 0
    mode = g["auto_recover"]
    note, rec = None, None
    if mode != "off":
        rio = rio or RecoverIO(g)
        if ok:
            pin = pin_identity(rio)
            if pin:
                s["pinned"] = pin
        elif s["consecutive_failures"] >= int(c["watch_threshold"]):
            persist = None if dry_run else (lambda st: (os.makedirs(life, exist_ok=True),
                                                       write_atomic(sp, json.dumps(st, ensure_ascii=False, indent=1))))
            capture = None if dry_run else (lambda *a: save_raw(life, now_s, *a))
            rec, s = gateway_recover(g, s, dry_run=dry_run or mode == "dry-run", io=rio, persist=persist, capture=capture)
            if not dry_run:
                log_recover(life, now_s, mode, rec)
            if rec["decision"] == "recovered":
                action = "auto-recovered"
            elif rec["decision"] != "skipped":
                note = recover_note(mode, rec)
                key = f"{s.get('down_since_s')}|{rec['decision']}|{re.sub(r'[0-9]+', 'N', rec['reason'])}"
                if action is None and key != s.get("recover_notice"):
                    action = "recover-note"
    if action is None:
        if ok:
            line = f"OK {stamp} gateway healthy {hs}"
        elif s["consecutive_failures"] < int(c["watch_threshold"]):
            line = f"OK {stamp} gateway down {s['consecutive_failures']}/{c['watch_threshold']} (debounce) {hs} {err}"
        else:
            line = (f"OK {stamp} gateway down x{s['consecutive_failures']}, alerted at {hhmm(s.get('last_alert_s'))}"
                    f" (repeat every {c['watch_repeat_min']} min) {hs}")
    else:
        if action == "auto-recovered":
            since = s.get("down_since_s")
            text = (f"[alta] OpenClaw Gateway AUTO-RECOVERED on {norm_host(host)} at {hhmm(now_s)} (down since "
                    f"{hhmm(since)}, about {int((now_s - since) // 60) if since else 0} min): {rec['reason']}. "
                    f"Lock holders were: {redact_holders(rec['holders'])}.")
        elif action == "recover-note":
            text = alert_text("repeat", s, host, expected, now_s, note)
        else:
            text = alert_text(action, s, host, expected, now_s, note)
        if dry_run:
            line = f"ALERT {stamp} dry-run, not sent ({action}): {text}"
        else:
            conf, problem = load_alert(alert_path)
            if problem == "missing":
                line = f"SKIP {stamp} {action} due but alert channel unset (no alert.json, decision pending): {text}"
            elif problem:
                line, rc = f"FAIL {stamp} {action} due, alert.json {problem}", 1
            else:
                sent, why = (sender or send_alert)(conf, text)
                if sent:
                    if action == "auto-recovered":
                        s = mark_sent(s, "recovered", now_s)
                    elif action != "recover-note":
                        s = mark_sent(s, action, now_s)
                    if note:
                        s["recover_notice"] = key
                    line = f"ALERT {stamp} {action} sent ({why}) {hs}"
                else:
                    line, rc = f"FAIL {stamp} {action} send failed ({why}), retry next run", 1
    if not dry_run:
        os.makedirs(life, exist_ok=True)
        s["last_line"] = line[:400]
        write_atomic(sp, json.dumps(s, ensure_ascii=False, indent=1))
    print(line)
    return rc


# ---------------------------------------------------------------- gateway-recover BEGIN (the only restart path in this file)
# Repair of a dead Gateway lock holder (card 2d5c922e, Architect review 2026-11-26). gateway-watch above stays an
# alerting watcher; it calls gateway_recover() only when ~/.config/alta/lifecycle.json gateway_watch.auto_recover is
# "on" (act) or "dry-run" (default: inspect, alert "would recover", never act) and only after watch_threshold down ticks.
# Official procedure: docs/gateway/gateway-lock.md "Recover a crashed foreign owner" (openclaw gateway recover-lock).

OC_PORT_DEFAULT = 18789  # OpenClaw's default Gateway port; the lock record's own port wins
GW_DEFAULTS = {"auto_recover": "dry-run", "min_heartbeat_age_s": 600, "recover_timeout_s": 30, "restart_wait_s": 150,
               "app_grace_s": 20, "app_quit_wait_s": 30, "app_bundle_id": "ai.openclaw.mac", "port": None}
RECOVER_INSPECT = ["openclaw", "gateway", "recover-lock", "--json"]
HOLDER_RE = re.compile(r"holder (\d+) at ([^,\s]+), last renewed (\d+) s ago")
FP_RE = re.compile(r"^[0-9a-f]{16,128}$")
GW_PROC_RE = re.compile(r"openclaw-gateway|openclaw(?:\.mjs)?\s+gateway(?:\s+run\b|\s*$|\s+--)")
MAINT_PROC_RE = re.compile(r"openclaw(?:\.mjs)?\s+(?:update|doctor)\b")
OPENCLAW_PROC_RE = re.compile(r"openclaw|(?:^|/)bun(?:\s|$)", re.I)


def recover_mode(v):
    if v is True or str(v).strip().lower() in ("on", "true", "1", "yes"):
        return "on"
    if v is False or str(v).strip().lower() in ("off", "false", "0", "no"):
        return "off"
    return "dry-run"


def gw_cfg(path=None):
    """Key gateway_watch of lifecycle.json: auto_recover on|off|dry-run (default dry-run) and the recovery timings."""
    try:
        raw = json.load(open(path or CONFIG_PATH)) or {}
    except (OSError, ValueError):
        raw = {}
    g = dict(GW_DEFAULTS, **(raw.get("gateway_watch") or {}))
    g["auto_recover"] = recover_mode(g.get("auto_recover"))
    return g


def oc_state_dir():
    sd = os.environ.get("OPENCLAW_STATE_DIR")
    if sd:
        return os.path.expanduser(sd)
    prof = os.environ.get("OPENCLAW_PROFILE")
    return os.path.join(HOME, f".openclaw-{prof}" if prof and prof != "default" else ".openclaw")


def oc_lock_dir(state_dir=None):
    return os.path.join(state_dir or oc_state_dir(), "tmp", f"openclaw-{os.getuid()}")


def _last_line(t):
    lines = [l.strip() for l in (t or "").splitlines() if l.strip()]
    return (lines[-1] if lines else "")[:160]


class RecoverIO:
    """Real side effects of gateway-recover; the selftest swaps in a fake with the same methods."""

    def __init__(self, g):
        self.g = g
        self.state_dir = oc_state_dir()
        self.lock_dir = oc_lock_dir(self.state_dir)

    def now(self):
        return time.time()

    def sleep(self, s):
        time.sleep(s)

    def probe(self):
        return probe_gateway(cfg()["watch_timeout_s"])

    def inspect(self):
        return finish(start(RECOVER_INSPECT, err=True), self.g["recover_timeout_s"], err=True)

    def locks(self):
        """[(name, record or None)] for every *.lock in the state lock dir (gateway.state.lock first)."""
        try:
            names = sorted((n for n in os.listdir(self.lock_dir) if n.endswith(".lock")),
                           key=lambda n: (n != "gateway.state.lock", n))
        except OSError:
            return []
        out = []
        for n in names:
            try:
                out.append((n, json.load(open(os.path.join(self.lock_dir, n)))))
            except (OSError, ValueError):
                out.append((n, None))
        return out

    def procs(self):
        try:
            r = subprocess.run(["/bin/ps", "-axo", "pid=,args="], capture_output=True, text=True, timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            return None
        res = []
        for l in r.stdout.splitlines():
            p, _, a = l.strip().partition(" ")
            if p.isdigit():
                res.append((int(p), a.strip()))
        return res

    def listeners(self, port):
        try:
            r = subprocess.run(["/usr/sbin/lsof", "-nP", f"-iTCP:{int(port)}", "-sTCP:LISTEN", "-t"],
                               capture_output=True, text=True, timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            return None
        return [int(x) for x in r.stdout.split() if x.isdigit()]

    def healthz(self, port):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{int(port)}/healthz", timeout=3) as r:
                return 200 <= r.status < 300
        except Exception:
            return False

    def boot_s(self):
        try:
            r = subprocess.run(["/usr/sbin/sysctl", "-n", "kern.boottime"], capture_output=True, text=True, timeout=3)
            m = re.search(r"sec = (\d+)", r.stdout)
            return int(m.group(1)) if m else None
        except (OSError, subprocess.TimeoutExpired):
            return None

    def boot_session(self):
        """Is `sysctl kern.bootsessionuuid` readable? Evidence for the raw capture only (value not kept)."""
        t0 = time.monotonic()
        try:
            r = subprocess.run(["/usr/sbin/sysctl", "-n", "kern.bootsessionuuid"], capture_output=True, text=True,
                               timeout=3)
            rc, ok = r.returncode, r.returncode == 0 and bool(r.stdout.strip())
        except (OSError, subprocess.TimeoutExpired):
            rc, ok = None, False
        return {"readable": ok, "rc": rc, "duration_ms": int((time.monotonic() - t0) * 1000)}

    def confirm(self, argv):
        out, rc, err = finish(start(argv, err=True), self.g["recover_timeout_s"], err=True)
        return rc, _last_line(err) or _last_line(out)

    def service_loaded(self):
        out, rc = finish(start(["openclaw", "gateway", "status", "--json"]), self.g["recover_timeout_s"])
        try:
            return bool(((json.loads(out) or {}).get("service") or {}).get("loaded")) if rc == 0 else None
        except (TypeError, ValueError):
            return None

    def _osa(self, script):
        try:
            r = subprocess.run(["/usr/bin/osascript", "-e", script], capture_output=True, text=True, timeout=15)
            return r.returncode, r.stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            return "error", ""

    def app_running(self):
        rc, out = self._osa(f'application id "{self.g["app_bundle_id"]}" is running')
        return {"true": True, "false": False}.get(out) if rc == 0 else None

    def app_pids(self):
        """PIDs of the app's launchd job application.<bundle id>.* (read-only launchctl list)."""
        try:
            r = subprocess.run(["/bin/launchctl", "list"], capture_output=True, text=True, timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            return []
        pre = f"application.{self.g['app_bundle_id']}."
        return [int(f[0]) for f in (l.split("\t") for l in r.stdout.splitlines())
                if len(f) == 3 and f[2].startswith(pre) and f[0].isdigit()]

    def app_quit(self):
        rc, _ = self._osa(f'tell application id "{self.g["app_bundle_id"]}" to quit')
        if rc == 0:
            return True
        import signal  # Apple Events denied (no Automation grant): polite SIGTERM to the app's own launchd job PID
        pids = self.app_pids()
        for p in pids:
            try:
                os.kill(p, signal.SIGTERM)
            except OSError:
                pass
        return bool(pids)

    def app_open(self):
        try:
            return subprocess.run(["/usr/bin/open", "-g", "-b", self.g["app_bundle_id"]], capture_output=True,
                                  timeout=30).returncode
        except (OSError, subprocess.TimeoutExpired) as e:
            return e.__class__.__name__


def pin_identity(io):
    """Identity of the serving Gateway, read while it is healthy: machine digest, PID namespace, boot. Recovery later
    acts only on a holder record carrying this same identity in this same boot (never the live hostname)."""
    recs = io.locks()
    rec = next((r for n, r in recs if n == "gateway.state.lock" and r), None)
    if not rec or rec.get("role") != "gateway" or not (rec.get("processNamespace") or {}).get("identity"):
        return None
    ns = rec["processNamespace"]
    return {"machine": rec.get("machineIdentity"), "ns": ns.get("identity"), "host": ns.get("host"),
            "pid": rec.get("pid"), "boot_s": io.boot_s()}


def check_records(records, pid, pinned, boot_now, state_dir):
    """(reason or None, port). Every lock record must be the dead holder's, a Gateway (not maintenance), in the pinned
    machine and PID namespace, for this state dir, and the machine must not have rebooted since the pin."""
    if not pinned or not pinned.get("ns"):
        return "identity not pinned yet (no healthy tick recorded since auto-recover was enabled)", None
    if not records:
        return "no readable lock record", None
    port = None
    for name, rec in records:
        if rec is None:
            return f"lock record {name} unreadable", None
        if rec.get("pid") != pid:
            return f"lock record {name} pid {rec.get('pid')} != holder {pid}", None
        if rec.get("role") != "gateway":
            return f"gateway-maintenance-busy (lock role {rec.get('role')})", None
        ns = rec.get("processNamespace") or {}
        if ns.get("platform") != sys.platform:
            return f"lock record {name} platform {ns.get('platform')} is not {sys.platform}", None
        if ns.get("identity") != pinned["ns"]:
            return f"lock record {name} PID namespace differs from the pinned one", None
        if pinned.get("machine") and rec.get("machineIdentity") != pinned["machine"]:
            return f"lock record {name} machine identity differs from the pinned one", None
        sd = rec.get("stateDir")
        if sd and os.path.realpath(os.path.expanduser(sd)) != os.path.realpath(state_dir):
            return f"lock record {name} state dir differs from this watcher's", None
        port = port or rec.get("port")
    if boot_now is None or boot_now != pinned.get("boot_s"):
        return "machine rebooted since the pin (OpenClaw's own reboot check applies), manual", None
    return None, port


def redact_holders(hs):
    """'pid 7296 @ host, heartbeat 405 s (x3)': PID, host and heartbeat age only, no paths."""
    seen = {}
    for h in hs:
        k = (h["pid"], h["host"])
        seen[k] = (min(seen.get(k, (h["age_s"], 0))[0], h["age_s"]), seen.get(k, (0, 0))[1] + 1)
    return "; ".join(f"pid {p} @ {host}, heartbeat {age} s (x{n})" for (p, host), (age, n) in seen.items()) or "none"


def restart_via_supervisor(g, io):
    """(path, error or None). The supervisor is the macOS app (Architect 2026-11-26): it hosts the Gateway as its
    child, respawns a crash after 1, 2, 4, 8 s and gives up after five fast failures; the Gateway starts with the app.
    Give its own respawn app_grace_s, then quit and reopen the app. Never a hand-started Gateway, never launchd."""
    running = io.app_running()
    if running is None:
        return "app", "app state unknown (osascript failed)"
    if running:
        io.sleep(g["app_grace_s"])
        if io.probe()[0]:
            return "app (own respawn)", None
        if not io.app_quit():
            return "app", "app did not accept quit"
        t_end = io.now() + g["app_quit_wait_s"]
        while io.app_running() and io.now() < t_end:
            io.sleep(2)
        if io.app_running():
            return "app", f"app still running after {g['app_quit_wait_s']} s"
    rc = io.app_open()
    return "app (relaunch)", None if rc == 0 else f"open rc={rc}"


def gateway_recover(g, s, dry_run=False, io=None, persist=None, capture=None):
    """One recovery decision for the current outage. Returns (result, state). result: decision in recovered | failed |
    refused | would-recover | skipped, reason, holders (redacted), restart path. Every check must hold before the
    printed --confirm runs; any doubt is an alert, never an action. One confirm per outage (state recover_outage).
    capture(outage, raw, rc, err, boot) saves the raw inspect output once per outage (state raw_outage); never alerted."""
    io = io or RecoverIO(g)
    s = dict(s)
    res = {"decision": None, "reason": "", "holders": [], "restart": None}

    def out(decision, reason, **k):
        res.update(decision=decision, reason=reason[:300], **k)
        return res, s

    outage = s.get("down_since_s") or int(io.now())
    if s.get("recover_outage") == outage:
        return out("skipped", f"one confirm per outage, already run at {hhmm(s.get('recover_at_s'))} "
                              f"({s.get('recover_result')})")
    raw, rc, err = io.inspect()
    if capture and s.get("raw_outage") != outage:
        s["raw_outage"] = outage
        capture(outage, raw, rc, err, io.boot_session())
    if re.search(r"maintenance", f"{raw or ''}\n{err or ''}", re.I):
        return out("refused", "gateway-maintenance-busy")
    if rc != 0:
        return out("failed", f"recover-lock inspect rc={rc}: {_last_line(err) or _last_line(raw)}")
    try:
        data = json.loads(raw) or {}
    except (TypeError, ValueError):
        return out("failed", "recover-lock inspect output is not JSON")
    texts = data.get("holders") or []
    lock_dir = getattr(io, "lock_dir", oc_lock_dir())
    parsed = []
    for t in texts:
        if "postgres" in t.lower():
            return out("refused", "PostgreSQL state store, never auto-recovered")
        m = HOLDER_RE.search(t)
        kind = "sqlite-lease" if t.startswith("SQLite ") else "file" if t.startswith(lock_dir + os.sep) else None
        if not m or not kind:
            return out("refused", "unrecognised holder line, manual")
        parsed.append({"pid": int(m.group(1)), "host": m.group(2), "age_s": int(m.group(3)), "kind": kind})
    res["holders"] = parsed
    if not (data.get("present") and parsed):
        # Reviewer 2026-11-26 (option a): without a lock holder there is nothing to recover; a down Gateway with no
        # holder is a different fault, so alert only and never restart (dry-run or real run alike).
        return out("refused", "no lock held, nothing to recover")
    pids = sorted({h["pid"] for h in parsed})
    if len(pids) != 1:
        return out("refused", f"mixed holder PIDs {pids}, manual")
    pid = pids[0]
    young = min(h["age_s"] for h in parsed)
    if young < int(g["min_heartbeat_age_s"]):
        return out("refused", f"heartbeat {young} s old < {g['min_heartbeat_age_s']} s, re-inspect next tick")
    why, port = check_records(io.locks(), pid, s.get("pinned"), io.boot_s(),
                              getattr(io, "state_dir", oc_state_dir()))
    if why:
        return out("refused", why)
    procs = io.procs()
    if procs is None:
        return out("refused", "process table unreadable")
    hp = [a for p, a in procs if p == pid]
    if hp and OPENCLAW_PROC_RE.search(hp[0]):
        return out("refused", f"live holder pid {pid} ({hp[0][:60]}), manual")
    me = os.getpid()
    gw = [p for p, a in procs if p != me and GW_PROC_RE.search(a)]
    if gw:
        return out("refused", f"an openclaw gateway process is alive (pid {gw[0]}), manual")
    mt = [p for p, a in procs if p != me and MAINT_PROC_RE.search(a)]
    if mt:
        return out("refused", f"gateway-maintenance-busy (openclaw update/doctor pid {mt[0]})")
    port = port or g.get("port") or OC_PORT_DEFAULT
    lis = io.listeners(port)
    if lis is None or lis:
        return out("refused", f"port {port} " + ("listener check failed" if lis is None else f"has a listener (pid {lis[0]})")
                   + ", manual")
    if io.healthz(port):
        return out("refused", f"/healthz on port {port} answers, manual")
    loaded = io.service_loaded()
    if loaded is not False:
        return out("refused", "a managed Gateway LaunchAgent is loaded (supervisor is not the app), manual" if loaded
                   else "service state unreadable (openclaw gateway status), manual")
    fp = str(data.get("confirmation") or "")
    try:
        import shlex
        cmd = shlex.split(str(data.get("command") or ""))
    except ValueError:
        cmd = []
    argv = ["openclaw", "gateway", "recover-lock", "--confirm", fp]
    if not FP_RE.match(fp) or cmd != argv:
        return out("refused", "confirmation command is not the documented form, manual")
    plan = f"run `{' '.join(argv[:4])} <fingerprint>` (holder pid {pid} dead), then restart through the supervisor"
    if dry_run:
        return out("would-recover", plan)
    s.update(recover_outage=outage, recover_at_s=int(io.now()), recover_result="started")
    if persist:
        persist(s)
    rc, line = io.confirm(argv)
    if rc != 0:
        s["recover_result"] = "failed"
        return out("failed", f"recover-lock --confirm rc={rc}: {line}")
    path, why = restart_via_supervisor(g, io)
    res["restart"] = path
    if why:
        s["recover_result"] = "failed"
        return out("failed", f"lock recovered, restart via {path} failed: {why}")
    deadline = io.now() + int(g["restart_wait_s"])
    ok, err = io.probe()
    while not ok and io.now() < deadline:
        io.sleep(10)
        ok, err = io.probe()
    s["recover_result"] = "recovered" if ok else "failed"
    if ok:
        return out("recovered", f"lock of dead pid {pid} recovered, "
                                f"restarted via {path}, health OK")
    return out("failed", f"restart via {path} done but health still failing after {g['restart_wait_s']} s: {err}")


RECOVER_LOG_KEEP = 500


def log_recover(life, now_s, mode, rec, keep=RECOVER_LOG_KEEP):
    """Redacted record (PID, host, heartbeat age only) in gateway-recover.jsonl. Not pulse.jsonl: the dispatcher's
    PULSE_STALE watchdog reads the last line of pulse.jsonl as the last pulse. Written only when mode, decision or
    reason differ from the last record (not once per down tick). Append-only; at `keep` lines the file rotates to
    gateway-recover.jsonl.1 (one generation). Returns True when a line was written."""
    line = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(now_s)), "ts_s": int(now_s), "kind": "gateway-recover",
            "mode": mode, "decision": rec["decision"], "reason": rec["reason"], "restart": rec.get("restart"),
            "holders": [{k: h[k] for k in ("pid", "host", "age_s", "kind")} for h in rec.get("holders") or []]}
    os.makedirs(life, exist_ok=True)
    path = os.path.join(life, "gateway-recover.jsonl")
    try:
        lines = open(path).read().splitlines()
    except OSError:
        lines = []
    try:
        last = json.loads(lines[-1]) if lines else {}
    except ValueError:
        last = {}
    if all(last.get(k) == line[k] for k in ("mode", "decision", "reason")):
        return False
    if len(lines) >= keep:
        os.replace(path, path + ".1")
    with open(path, "a") as f:
        f.write(json.dumps(line, ensure_ascii=False) + "\n")
    return True


RAW_KEEP = 50


def save_raw(life, now_s, outage, raw, rc, err, boot, keep=RAW_KEEP):
    """Raw `recover-lock --json` output, once per outage, in gateway-recover-raw.jsonl (mode 0600, local evidence for
    an upstream bug report; never sent, never in gateway-recover.jsonl). Append-only, rotates to .1 at `keep` records."""
    os.makedirs(life, exist_ok=True)
    path = os.path.join(life, "gateway-recover-raw.jsonl")
    try:
        with open(path) as f:
            n = sum(1 for _ in f)
    except OSError:
        n = 0
    if n >= keep:
        os.replace(path, path + ".1")
    line = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(now_s)), "ts_s": int(now_s), "outage_s": outage,
            "inspect": {"rc": rc, "stdout": raw, "stderr": err}, "bootsessionuuid": boot}
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        os.fchmod(fd, 0o600)
        os.write(fd, (json.dumps(line, ensure_ascii=False) + "\n").encode())
    finally:
        os.close(fd)
    return path


def recover_main(dry_run, io=None, life=None, g=None, now_s=None):
    """Manual verb: same checks and the same one-confirm-per-outage record as the watcher. Exit 0 healthy / recovered /
    would-recover / skipped, 1 failed, 3 refused."""
    g = g or gw_cfg()
    life = life or LIFE
    io = io or RecoverIO(g)
    now_s = now_s or time.time()
    sp = os.path.join(life, "gateway-watch.json")
    try:
        s = json.load(open(sp))
    except (OSError, ValueError):
        s = {}
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(now_s))
    if io.probe()[0]:
        print(f"OK {stamp} gateway healthy, nothing to recover")
        return 0
    if not s.get("down_since_s"):
        s["down_since_s"] = int(now_s)
    persist = None if dry_run else (lambda st: (os.makedirs(life, exist_ok=True),
                                               write_atomic(sp, json.dumps(st, ensure_ascii=False, indent=1))))
    capture = None if dry_run else (lambda *a: save_raw(life, now_s, *a))
    rec, s2 = gateway_recover(g, s, dry_run=dry_run, io=io, persist=persist, capture=capture)
    if not dry_run:
        persist(s2)
        log_recover(life, now_s, "manual", rec)
    mark = {"recovered": "RECOVERED", "failed": "FAIL", "refused": "REFUSED", "would-recover": "DRY",
            "skipped": "OK"}[rec["decision"]]
    print(f"{mark} {stamp} {rec['decision']}: {rec['reason']} | holders: {redact_holders(rec['holders'])}")
    return {"failed": 1, "refused": 3}.get(rec["decision"], 0)
# ---------------------------------------------------------------- gateway-recover END


def recover_selftest():
    """Offline cases for gateway-recover with a fake IO (no openclaw, no ps, no app, no network)."""
    import tempfile, io as _io, contextlib
    fails = []

    def expect(n, got, want):
        if got != want:
            fails.append(f"recover {n}: got {got!r} want {want!r}")

    LD = "/state/tmp/openclaw-501"
    FP = "ab" * 32
    PIN = {"machine": "m1", "ns": "ns1", "host": "box", "pid": 7296, "boot_s": 500}

    def lock_json(pid=7296, age=700, extra=None, fp=FP):
        hs = [f"{LD}/gateway.state.lock: holder {pid} at Box-3.local, last renewed {age} s ago. Stop the holder ...",
              f"{LD}/state.abc.lock: holder {pid} at Box-3.local, last renewed {age} s ago. Stop the holder ...",
              f"SQLite Gateway owner lease: holder {pid} at Box-3.local, last renewed {age + 15} s ago. Stop ..."]
        return json.dumps({"present": True, "holders": hs + (extra or []), "confirmation": fp,
                           "command": f"openclaw gateway recover-lock --confirm {fp}"})

    def rec(pid=7296, **k):
        r = {"pid": pid, "role": "gateway", "port": 18789, "machineIdentity": "m1", "stateDir": "/state",
             "processNamespace": {"platform": sys.platform, "identity": "ns1", "host": "Box-3.local"}}
        r.update(k)
        return r

    class Fake:
        def __init__(self, **k):
            self.lock_dir, self.state_dir = LD, "/state"
            self.t = 10_000.0
            self.inspect_out = (lock_json(), 0, "")
            self.records = [("gateway.state.lock", rec()), ("state.abc.lock", rec())]
            self.ps = [(1, "/sbin/launchd"), (5685, "/Applications/X.app/Contents/MacOS/X")]
            self.lis, self.hz, self.boot = [], False, 500
            self.confirm_rc, self.loaded, self.running = 0, False, False
            self.health_after_restart, self.healthy = True, False
            self.calls = []
            self.__dict__.update(k)

        def now(self):
            return self.t

        def sleep(self, s):
            self.t += s

        def probe(self):
            return (True, None) if self.healthy else (False, "rc=1: lock")

        def inspect(self):
            self.calls.append("inspect")
            return self.inspect_out

        def locks(self):
            return self.records

        def procs(self):
            return self.ps

        def listeners(self, port):
            return self.lis

        def healthz(self, port):
            return self.hz

        def boot_s(self):
            return self.boot

        def boot_session(self):
            return {"readable": True, "rc": 0, "duration_ms": 3}

        def confirm(self, argv):
            self.calls.append(("confirm", tuple(argv)))
            return self.confirm_rc, "" if not self.confirm_rc else "Error: record changed"

        def service_loaded(self):
            return self.loaded

        def app_running(self):
            return self.running

        def app_quit(self):
            self.calls.append("app-quit")
            self.running = False
            return True

        def app_open(self):
            self.calls.append("app-open")
            self.healthy = self.health_after_restart
            return 0

    G = dict(GW_DEFAULTS, auto_recover="on")
    S = {"down_since_s": 9000, "consecutive_failures": 2, "pinned": PIN}

    def run(f, s=None, dry=False):
        return gateway_recover(G, dict(S if s is None else s), dry_run=dry, io=f)

    # 1 dead holder -> confirm (exact argv) + restart through the app -> recovered
    f = Fake()
    r, s = run(f)
    expect("dead holder recovered", r["decision"], "recovered")
    expect("dead holder exact confirm", ("confirm", ("openclaw", "gateway", "recover-lock", "--confirm", FP)) in f.calls, True)
    expect("dead holder app relaunch", f.calls[-1], "app-open")
    expect("one confirm recorded", (s["recover_outage"], s["recover_result"]), (9000, "recovered"))
    expect("holders redacted", redact_holders(r["holders"]), "pid 7296 @ Box-3.local, heartbeat 700 s (x3)")
    # 2 live openclaw holder -> refuse
    f = Fake(ps=[(7296, "openclaw-gateway")])
    r, _ = run(f)
    expect("live holder refused", (r["decision"], r["reason"].startswith("live holder pid 7296")), ("refused", True))
    expect("live holder no confirm", any(isinstance(c, tuple) for c in f.calls), False)
    f = Fake(ps=[(7296, "/Users/x/.openclaw/runtime/service/bun /x/openclaw.mjs")])
    expect("live bun holder refused", run(f)[0]["decision"], "refused")
    # 3 PID reused by a non-openclaw process -> act
    f = Fake(ps=[(7296, "/usr/libexec/some-daemon --flag")])
    expect("reused pid acts", run(f)[0]["decision"], "recovered")
    # 4 mixed PIDs -> refuse
    f = Fake(inspect_out=(lock_json(extra=[f"{LD}/x.lock: holder 7300 at Box-3.local, last renewed 900 s ago."]), 0, ""))
    r, _ = run(f)
    expect("mixed pids refused", (r["decision"], "mixed holder PIDs" in r["reason"]), ("refused", True))
    # 5 second attempt in the same outage -> skip, no inspection
    f = Fake()
    _, s1 = run(f)
    f2 = Fake()
    r, _ = gateway_recover(G, s1, io=f2)
    expect("second attempt skipped", (r["decision"], f2.calls), ("skipped", []))
    s_new = dict(s1, down_since_s=20_000)
    expect("next outage acts again", gateway_recover(G, s_new, io=Fake())[0]["decision"], "recovered")
    # 6 recover-lock failure -> failed (the watcher alerts it)
    f = Fake(inspect_out=(None, 1, "warn\nError: state store unavailable\n"))
    r, _ = run(f)
    expect("inspect failure", (r["decision"], r["reason"]), ("failed", "recover-lock inspect rc=1: Error: state store unavailable"))
    expect("inspect timeout", run(Fake(inspect_out=(None, "timeout", "")))[0]["decision"], "failed")
    expect("inspect not json", run(Fake(inspect_out=("nope", 0, "")))[0]["decision"], "failed")
    # Architect checks
    expect("postgres refused", run(Fake(inspect_out=(json.dumps({"present": True, "holders": [
        "PostgreSQL Gateway owner lease: holder 7296 at Box-3.local, last renewed 900 s ago."]}), 0, "")))[0]["reason"],
        "PostgreSQL state store, never auto-recovered")
    expect("young heartbeat refused", "re-inspect next tick" in run(Fake(inspect_out=(lock_json(age=300), 0, "")))[0]["reason"], True)
    expect("maintenance refused", run(Fake(inspect_out=(None, 1, "gateway-maintenance-busy")))[0]["reason"], "gateway-maintenance-busy")
    expect("maintenance role refused", run(Fake(records=[("gateway.state.lock", rec(role="maintenance"))]))[0]["reason"],
           "gateway-maintenance-busy (lock role maintenance)")
    expect("update process refused", "maintenance" in run(Fake(ps=[(42, "node /x/openclaw.mjs update --yes")]))[0]["reason"], True)
    expect("other gateway alive refused", "gateway process is alive" in run(Fake(ps=[(42, "openclaw-gateway")]))[0]["reason"], True)
    expect("listener refused", "has a listener" in run(Fake(lis=[99]))[0]["reason"], True)
    expect("listener unknown refused", run(Fake(lis=None))[0]["decision"], "refused")
    expect("healthz refused", "/healthz" in run(Fake(hz=True))[0]["reason"], True)
    expect("not pinned refused", "not pinned" in run(Fake(), dict(S, pinned=None))[0]["reason"], True)
    expect("namespace refused", "PID namespace" in run(Fake(records=[("gateway.state.lock", rec(
        processNamespace={"platform": sys.platform, "identity": "other", "host": "Box"}))]))[0]["reason"], True)
    expect("machine refused", "machine identity" in run(Fake(records=[("g.lock", rec(machineIdentity="m2"))]))[0]["reason"], True)
    expect("reboot refused", "rebooted" in run(Fake(boot=777))[0]["reason"], True)
    expect("record pid refused", "!= holder" in run(Fake(records=[("g.lock", rec(pid=1))]))[0]["reason"], True)
    expect("state dir refused", "state dir" in run(Fake(records=[("g.lock", rec(stateDir="/elsewhere"))]))[0]["reason"], True)
    expect("unknown holder kind refused", run(Fake(inspect_out=(json.dumps({"present": True, "holders": [
        "/other/dir/x.lock: holder 7296 at Box, last renewed 900 s ago."]}), 0, "")))[0]["decision"], "refused")
    bad_cmd = json.loads(lock_json())
    bad_cmd["command"] = f"openclaw gateway recover-lock --confirm {FP}; rm -rf /"
    expect("odd command refused", run(Fake(inspect_out=(json.dumps(bad_cmd), 0, "")))[0]["reason"],
           "confirmation command is not the documented form, manual")
    # dry-run: plan, no confirm, no restart, no state record
    f = Fake()
    r, s = run(f, dry=True)
    expect("dry-run plan", (r["decision"], f.calls, "recover_outage" in s), ("would-recover", ["inspect"], False))
    # failures after the confirm
    r, s = run(Fake(confirm_rc=1))
    expect("confirm refused", (r["decision"], s["recover_result"]), ("failed", "failed"))
    f = Fake(health_after_restart=False)
    r, _ = run(f)
    expect("restart no health", (r["decision"], "health still failing" in r["reason"]), ("failed", True))
    # restart paths
    r, _ = run(Fake(loaded=True))
    expect("managed LaunchAgent refused", (r["decision"], "supervisor is not the app" in r["reason"]), ("refused", True))
    expect("service unreadable refused", run(Fake(loaded=None))[0]["decision"], "refused")
    f = Fake(running=True)
    r, _ = run(f)
    expect("app quit then open", (f.calls[-2:], r["restart"]), (["app-quit", "app-open"], "app (relaunch)"))
    expect("app unknown", run(Fake(running=None))[0]["decision"], "failed")
    for dry in (False, True):
        f = Fake(inspect_out=(json.dumps({"present": False, "holders": []}), 0, ""), running=True)
        r, s = run(f, dry=dry)
        expect(f"no holder refused, no restart (dry={dry})",
               (r["decision"], r["reason"], r["restart"], f.calls, "recover_outage" in s),
               ("refused", "no lock held, nothing to recover", None, ["inspect"], False))
    expect("mode parse", [recover_mode(v) for v in (True, False, "on", "off", "dry-run", None, "x")],
           ["on", "off", "on", "off", "dry-run", "dry-run", "dry-run"])

    # pin learned on a healthy tick
    class PinIO(Fake):
        pass
    expect("pin identity", pin_identity(PinIO()), {"machine": "m1", "ns": "ns1", "host": "Box-3.local", "pid": 7296,
                                                   "boot_s": 500})
    expect("pin none without record", pin_identity(PinIO(records=[])), None)

    # end to end through gateway_watch: mode on recovers and resets state; mode dry-run alerts "would recover" once
    with tempfile.TemporaryDirectory() as td:
        ap = os.path.join(td, "alert.json")
        tok = os.path.join(td, "tok")
        open(tok, "w").write("T0K\n")
        os.chmod(tok, 0o600)
        open(ap, "w").write(json.dumps({"channel": "telegram-bot", "telegram-bot": {"chat_id": 1, "token_source": "file:" + tok}}))
        os.chmod(ap, 0o600)
        c = dict(DEFAULTS)
        T = 1_000_000
        for mode in ("on", "dry-run"):
            life = os.path.join(td, mode)
            sent = []
            f = Fake()
            g = dict(GW_DEFAULTS, auto_recover=mode)
            w = lambda ok, t: gateway_watch(c=c, now_s=t, life=life, alert_path=ap, probe=lambda _t: (ok, None if ok else "rc=1: lock"),
                                            host="box", sender=lambda conf, text: (sent.append(text) or True, "fake 200"),
                                            g=g, rio=f)
            out = _io.StringIO()
            with contextlib.redirect_stdout(out):
                w(True, T)  # healthy tick pins the identity
                f.boot = 500
                w(False, T + 300)
                w(False, T + 600)  # threshold reached
                w(False, T + 900)
            st = json.load(open(os.path.join(life, "gateway-watch.json")))
            logged = [json.loads(l) for l in open(os.path.join(life, "gateway-recover.jsonl"))]
            if mode == "on":
                expect("e2e on: one message", len(sent), 1)
                expect("e2e on: auto-recovered text", "AUTO-RECOVERED" in sent[0] and "pid 7296" in sent[0], True)
                expect("e2e on: state reset", (st["alerted"], st["consecutive_failures"]), (False, 1))
                expect("e2e on: logged", [l["decision"] for l in logged], ["recovered"])
                expect("e2e on: log redacted", sorted(logged[0]["holders"][0]), ["age_s", "host", "kind", "pid"])
            else:
                expect("e2e dry: alert says would recover", "would recover (dry-run" in sent[0], True)
                expect("e2e dry: no second message", len(sent), 1)
                expect("e2e dry: nothing done", any(isinstance(x, tuple) for x in f.calls), False)
                expect("e2e dry: logged on change only", [l["decision"] for l in logged], ["would-recover"])
            expect(f"e2e {mode}: pinned", st["pinned"]["ns"], "ns1")
        # recover-lock failure alerts through the watcher
        life = os.path.join(td, "fail")
        sent = []
        f = Fake(inspect_out=(None, 1, "Error: boom"))
        with contextlib.redirect_stdout(_io.StringIO()):
            for i, ok in enumerate((True, False, False)):
                gateway_watch(c=c, now_s=T + 300 * i, life=life, alert_path=ap,
                              probe=lambda _t, ok=ok: (ok, None if ok else "rc=1"), host="box",
                              sender=lambda conf, text: (sent.append(text) or True, "fake 200"),
                              g=dict(GW_DEFAULTS, auto_recover="on"), rio=f)
        expect("e2e failure alerted", len(sent) == 1 and "Auto-recovery (on): failed: recover-lock inspect rc=1" in sent[0], True)
        # no lock holder through the watcher: one alert, no confirm, no restart, one log line for 3 down ticks
        life = os.path.join(td, "noholder")
        sent = []
        f = Fake(inspect_out=(json.dumps({"present": False, "holders": []}), 0, ""), running=True)
        with contextlib.redirect_stdout(_io.StringIO()):
            for i, ok in enumerate((True, False, False, False, False)):
                gateway_watch(c=c, now_s=T + 300 * i, life=life, alert_path=ap,
                              probe=lambda _t, ok=ok: (ok, None if ok else "rc=1"), host="box",
                              sender=lambda conf, text: (sent.append(text) or True, "fake 200"),
                              g=dict(GW_DEFAULTS, auto_recover="on"), rio=f)
        expect("e2e no holder: one alert", len(sent) == 1 and "refused: no lock held, nothing to recover" in sent[0], True)
        expect("e2e no holder: no restart", [x for x in f.calls if x != "inspect"], [])
        logged = [json.loads(l) for l in open(os.path.join(life, "gateway-recover.jsonl"))]
        expect("e2e no holder: logged once", [l["reason"] for l in logged], ["no lock held, nothing to recover"])
        # log: change-only and capped
        life = os.path.join(td, "cap")
        r1 = {"decision": "refused", "reason": "a", "holders": [], "restart": None}
        r2 = dict(r1, reason="b")
        wrote = [log_recover(life, T, "on", r, keep=3) for r in (r1, r1, r2, r1, r2, r1)]
        expect("log change only", wrote, [True, False, True, True, True, True])
        rd = lambda n: [json.loads(l)["reason"] for l in open(os.path.join(life, n))]
        expect("log bounded (rotated)", (rd("gateway-recover.jsonl.1"), rd("gateway-recover.jsonl")), (["a", "b", "a"], ["b", "a"]))
        # raw capture: once per outage, 0600, never in the alert or the redacted log
        life = os.path.join(td, "raw")
        sent = []
        MARK = "RAW-MARKER-holder-line"
        raw_out = json.dumps(dict(json.loads(lock_json()), note=MARK))
        f = Fake(inspect_out=(raw_out, 0, ""), lis=[4242])  # refused each tick (listener), so it keeps re-inspecting
        with contextlib.redirect_stdout(_io.StringIO()):
            for i, ok in enumerate((True, False, False, False, False, True, False, False)):
                gateway_watch(c=c, now_s=T + 300 * i, life=life, alert_path=ap,
                              probe=lambda _t, ok=ok: (ok, None if ok else "rc=1"), host="box",
                              sender=lambda conf, text: (sent.append(text) or True, "fake 200"),
                              g=dict(GW_DEFAULTS, auto_recover="dry-run"), rio=f)
        rp = os.path.join(life, "gateway-recover-raw.jsonl")
        raws = [json.loads(l) for l in open(rp)]
        expect("raw once per outage", [r["outage_s"] for r in raws], [T + 300, T + 1800])
        expect("raw content", (MARK in raws[0]["inspect"]["stdout"], raws[0]["bootsessionuuid"]["readable"]), (True, True))
        expect("raw mode 0600", oct(os.stat(rp).st_mode & 0o777), "0o600")
        expect("raw absent from alerts", bool(sent) and not any(MARK in t for t in sent), True)
        expect("raw absent from log", MARK in open(os.path.join(life, "gateway-recover.jsonl")).read(), False)
        os.chmod(rp, 0o644)
        save_raw(life, T, 1, "x", 0, "", {"readable": False, "rc": 1, "duration_ms": 1})
        expect("raw mode restored 0600", oct(os.stat(rp).st_mode & 0o777), "0o600")
        # manual verb
        life = os.path.join(td, "manual")
        with contextlib.redirect_stdout(_io.StringIO()) as o:
            expect("manual healthy", recover_main(False, io=Fake(healthy=True), life=life, g=G, now_s=T), 0)
            expect("manual not pinned refused", recover_main(False, io=Fake(), life=life, g=G, now_s=T), 3)
            json.dump({"pinned": PIN}, open(os.path.join(life, "gateway-watch.json"), "w"))
            expect("manual dry-run", recover_main(True, io=Fake(), life=life, g=G, now_s=T), 0)
            expect("manual recovers", recover_main(False, io=Fake(), life=life, g=G, now_s=T), 0)
            expect("manual second skipped", recover_main(False, io=Fake(), life=life, g=G, now_s=T + 60), 0)
        expect("manual markers", [l.split()[0] for l in o.getvalue().splitlines()], ["OK", "REFUSED", "DRY", "RECOVERED", "OK"])
    return fails


def watch_main(dry_run):
    if not dry_run:
        os.makedirs(LIFE, exist_ok=True)
        rotate_log("gateway-watch.log")
    try:
        return gateway_watch(dry_run, g=gw_cfg())
    except Exception as e:
        traceback.print_exc()
        print(f"FAIL gateway-watch {e.__class__.__name__}: {e}"[:300])
        return 1


def check_watch(now_s=None, life=LIFE, plist=WATCH_PLIST, repo_plist=WATCH_REPO_PLIST, alert_path=None):
    """Read-only. alert.json: mode 600, valid channel, token_source resolves non-empty. Prints neither the content nor
    the token, and never calls the alert channel."""
    now_s = now_s or time.time()
    rc = 0
    if not os.path.exists(repo_plist):
        print(f"FAIL gateway_watch repo plist missing ({os.path.basename(repo_plist)})")
        rc = 1
    installed = os.path.exists(plist)
    if not installed:
        print("OK gateway_watch not-installed")
    else:
        try:
            st = json.load(open(os.path.join(life, "gateway-watch.json")))
        except (OSError, ValueError):
            st = None
        age = int(now_s - ((st or {}).get("last_check_s") or 0))
        if not st or age > WATCH_FRESH_S:
            print(f"FAIL gateway_watch installed but last run {'never' if not st else str(age // 60) + ' min ago'}")
            rc = 1
        else:
            print(f"OK gateway_watch last run {age // 60} min ago, failures {st.get('consecutive_failures', 0)}")
    conf, problem = load_alert(alert_path)
    if problem == "missing":
        if installed:
            # an installed watcher with nowhere to send is the silent-outage case: never green
            print("FAIL alert_channel unset but gateway_watch installed (no alert.json; a due alert would be SKIPped)")
            return 1
        print("OK alert_channel unset (no alert.json; watcher not installed)")
        return rc
    if problem:
        print(f"FAIL alert_channel alert.json {problem}")
        return 1
    ch = conf.get("channel") or "telegram-bot"
    src = (conf.get(ch) or {}).get("token_source")
    if src:
        _, problem = resolve_token(src)
        if problem:
            print(f"FAIL alert_channel {ch} {problem}")
            return 1
    print(f"OK alert_channel {ch}, alert.json mode 600" + (f", token_source {src.split(':', 1)[0]}: resolves"
                                                           if src else ""))
    return rc


def check_recover(life=LIFE, g=None):
    """Read-only, informational: auto-recover mode, pinned identity, last recovery of this machine."""
    g = g or gw_cfg()
    try:
        st = json.load(open(os.path.join(life, "gateway-watch.json")))
    except (OSError, ValueError):
        st = {}
    last = (f", last recovery {hhmm(st['recover_at_s'])} {st.get('recover_result')}" if st.get("recover_at_s") else "")
    pinned = "identity pinned" if (st.get("pinned") or {}).get("ns") else "identity not pinned yet"
    print(f"OK gateway_recover mode {g['auto_recover']}" + ("" if g["auto_recover"] == "off" else f", {pinned}") + last)
    return 0


def check(now_s=None, life=LIFE, plist=PLIST):
    return max(pulse_fresh(now_s, life, plist), check_watch(now_s, life), check_recover(life))


def pulse_fresh(now_s=None, life=LIFE, plist=PLIST):
    now_s = now_s or time.time()
    try:
        st = json.load(open(os.path.join(life, "status.json")))
    except (OSError, ValueError):
        st = None
    if not os.path.exists(plist):
        print("OK pulse_fresh not-installed" + (f" (last {st.get('ts')})" if st else ""))
        return 0
    if not st:
        print("FAIL pulse_fresh no status.json")
        return 1
    age = int(now_s - (st.get("ts_s") or 0))
    if age > FRESH_S or st.get("exit", 0) != 0:
        print(f"FAIL pulse_fresh age {age // 60} min, exit {st.get('exit')}")
        return 1
    print(f"OK pulse_fresh age {age // 60} min, exit 0, anomalies {len(st.get('anomalies') or [])}")
    return 0


def selftest():
    import tempfile
    fails = []

    def expect(n, got, want):
        if got != want:
            fails.append(f"{n}: got {got!r} want {want!r}")

    expect("slot 0h", slot_for(0)[1], "23-01")
    expect("slot 23h", slot_for(23)[1], "23-01")
    expect("slot 1h", slot_for(1)[1], "01-03")
    expect("slot 16h", slot_for(16)[1], "15-17")
    expect("slot 22h", slot_for(22)[1], "21-23")
    expect("moon ref", moon(NEW_MOON_REF)["phase"], "new")
    expect("moon full", moon(NEW_MOON_REF + SYNODIC / 2 * 86400)["phase"], "full")
    tm = time.strptime("2026-11-25", "%Y-%m-%d")
    expect("season", season(tm, "north"), "autumn")
    expect("season south", season(tm, "south"), "spring")
    data = {"jobs": [
        {"name": "A", "enabled": True, "state": {"consecutiveErrors": 2, "nextRunAtMs": 10_000_000}},
        {"name": "B", "enabled": True, "state": {"nextRunAtMs": 1}, "schedule": {"kind": "every"}},
        {"name": "D", "enabled": True, "state": {"lastTriggerEvalAtMs": 10_000_000 - 20 * 60000}},
        {"name": "off", "enabled": False, "state": {"consecutiveErrors": 9}}]}
    a, d = automations(data, 10_000_000, dict(DEFAULTS, dispatcher_job="D"))
    expect("failing", a["failing"], ["A"])
    expect("overdue", a["overdue"], ["B"])
    expect("dispatcher stale", d["stale"], True)
    gj = lambda **st: {"jobs": [{"id": "g1", "name": "Operator · pulse anomaly", "enabled": st.pop("enabled", True),
                                 "state": st}]}
    now = 10**12
    rs = lambda err, ev, ce=0, trig=True: dict({"trigger": {"script": "x"}} if trig else {}, id="t1", name="T", enabled=True,
                                                state={"lastRunStatus": "error", "lastError": err, "consecutiveErrors": ce,
                                                       "lastRunAtMs": now - 600000, "lastDurationMs": 60000,
                                                       "lastTriggerEvalAtMs": ev})
    restart = "cron: job interrupted by gateway restart"
    expect("restart recovered not failing", automations({"jobs": [rs(restart, now - 60000)]}, now, DEFAULTS)[0]["failing"], [])
    expect("trigger timeout recovered", automations({"jobs": [rs("cron trigger evaluation failed (timeout): code mode "
                                                                 "timeout exceeded", now - 60000)]}, now, DEFAULTS)[0]["failing"], [])
    expect("restart no clean eval since", automations({"jobs": [rs(restart, now - 590000)]}, now, DEFAULTS)[0]["failing"], ["T"])
    expect("restart with consecutive errors", automations({"jobs": [rs(restart, now - 60000, ce=1)]}, now, DEFAULTS)[0]["failing"], ["T"])
    expect("real run error stays failing", automations({"jobs": [rs("model quota", now - 60000)]}, now, DEFAULTS)[0]["failing"], ["T"])
    expect("non-trigger job stays failing", automations({"jobs": [rs(restart, now - 60000, trig=False)]}, now, DEFAULTS)[0]["failing"], ["T"])
    expect("failing detail class", automations({"jobs": [rs(restart, now - 590000)]}, now, DEFAULTS)[0]["failing_detail"],
           [{"name": "T", "id": "t1", "class": "gateway-restart"}])
    # Each routing class reaches the anomaly and incident notes without raw account/error text.
    mail = "private" + "@" + "example.test"   # built at run time: no literal address in the shipped file
    for err, cls in (("MODEL QUOTA exhausted " + mail, "quota"),
                     ("authentication failed " + mail, "account"),
                     (restart, "gateway-restart"),
                     ("cron trigger evaluation failed (timeout)", "trigger-timeout"),
                     ("cron trigger evaluation failed: unknown exception", "trigger-error"),
                     ("cron trigger evaluation failed: SyntaxError unexpected token", "trigger-parse"),
                     ("command exited 1 " + mail, "run-error"),
                     ("", "consecutive-errors")):
        job = rs(err, now - 590000, ce=1)
        result = automations({"jobs": [job]}, now, DEFAULTS)[0]
        anomaly = f"automation-failing(T; id=t1; class={cls})"
        expect(f"failure anomaly {cls}", automation_failure_anomalies(result), [anomaly])
        captured = []
        wake_main([anomaly], {"target": "main", "reason": "disabled"},
                  lambda cmd: (captured.append(cmd), '{"id":"test"}')[1], lambda cmd: '{"cards":[]}')
        notes = captured[0][captured[0].index("--notes") + 1]
        expect(f"incident reason {cls}", anomaly in notes, True)
        expect(f"incident redacted {cls}", mail in notes, False)
    expect("no error reason", error_class({}), "unknown")
    parse_job = rs("cron trigger evaluation failed: SyntaxError", now - 60000)
    expect("parse not transient recovered", recovered_trigger_job(parse_job, parse_job["state"]), False)
    op = dict(rs(restart, now - 60000), name="Operator · pulse anomaly")
    expect("operator restart recovered", operator_state({"jobs": [op]}, now, DEFAULTS)[1], None)
    expect("operator not failing-listed", automations(gj(consecutiveErrors=1), 10**12, DEFAULTS)[0]["failing"], [])
    expect("operator healthy", operator_state(gj(lastRunStatus="ok"), 10**12, DEFAULTS)[:2], ({"target": "operator", "job": "g1"}, None))
    expect("operator absent", operator_state({"jobs": []}, 10**12, DEFAULTS)[0]["target"], "main")
    expect("operator unreadable", operator_state(None, 10**12, DEFAULTS)[0]["reason"], "automations-unreadable")
    expect("operator disabled", operator_state(gj(enabled=False), 10**12, DEFAULTS)[1:], (None, "operator-disabled"))
    expect("operator failed", operator_state(gj(consecutiveErrors=2), 10**12, DEFAULTS)[1], "operator-run-missing(failed)")
    # AUDIT watcher (R-043): simulated missed daily review -> audit-missed anomaly, via the real operator-act logic
    class _OA:
        @staticmethod
        def cfg():
            return {"audit": {"reviews": {"daily": {}, "weekly": {}}}}

        @staticmethod
        def audit_state(kind, c, now_s, jobs):
            return {"kind": kind, "date": "2026-11-26", "missed": kind == "daily"}
    expect("audit missed", audit_anomalies({"jobs": []}, 10**9, lambda: _OA), (["audit-missed(daily:2026-11-26)"], None))
    expect("audit unreadable skipped", audit_anomalies(None, 10**9, lambda: _OA), ([], None))
    expect("audit loader broken", audit_anomalies({"jobs": []}, 10**9, lambda: 1 / 0)[1], "audit-check-unavailable(ZeroDivisionError)")
    if os.path.exists(OPERATOR_ACT):
        if True:  # real operator-act: daily review due 23:15 on a date with no report and no run -> missed
            day = time.mktime(time.strptime("2001-01-02 23:15", "%Y-%m-%d %H:%M"))
            jobs = {"jobs": [{"id": "r1", "name": "Reviewer · daily review", "enabled": True, "createdAtMs": 0,
                              "state": {"lastRunAtMs": int((day - 86400) * 1000), "lastRunStatus": "ok"}}]}
            got, w = audit_anomalies(jobs, day + 2 * 3600)
            expect("audit real operator-act", ("audit-missed(daily:2001-01-02)" in got, w), (True, None))
            got, w = audit_anomalies(jobs, day + 20 * 60)
            expect("audit real within grace", [a for a in got if a.startswith("audit-missed(daily")], [])
    expect("audit maps to runbook", "audit-missed" in open(OPERATOR_ACT).read() if os.path.exists(OPERATOR_ACT) else True, True)
    expect("operator not started", operator_state(gj(lastTriggerFireAtMs=10**12 - 30 * 60000, lastRunAtMs=10**12 - 3600e3,
                                                     lastDurationMs=20000), 10**12, DEFAULTS)[1], "operator-run-missing(not-started)")
    expect("operator within grace", operator_state(gj(lastTriggerFireAtMs=10**12 - 60000, lastRunAtMs=10**12 - 3600e3),
                                                   10**12, DEFAULTS)[1], None)
    expect("operator fire = run end", operator_state(gj(lastTriggerFireAtMs=10**12 - 3600e3 + 20000, lastRunAtMs=10**12 - 3600e3,
                                                        lastDurationMs=20000), 10**12, DEFAULTS)[1], None)
    expect("operator running", operator_state(gj(lastTriggerFireAtMs=10**12 - 10 * 60000, runningAtMs=10**12 - 10 * 60000),
                                              10**12, DEFAULTS)[1], None)
    expect("operator stuck", operator_state(gj(lastTriggerFireAtMs=10**12 - 31 * 60000, runningAtMs=10**12 - 31 * 60000),
                                            10**12, DEFAULTS)[:2], ({"target": "main", "reason": "stuck", "job": "g1"},
                                                                    "operator-run-missing(stuck)"))
    expect("operator stuck bound from config", operator_state(gj(runningAtMs=10**12 - 31 * 60000), 10**12,
                                                              dict(DEFAULTS, operator_run_max_min=60))[1], None)
    calls = []
    fake = lambda cmd: (calls.append(cmd), '{"card": {"id": "c-1"}}')[1]
    nob = lambda cmd: '{"cards": []}'
    expect("wake none when operator target", wake_main(["operator-run-missing(failed)"], {"target": "operator"}, fake, nob), None)
    expect("wake none without miss when operator reachable", wake_main(["ram-low(9%)"], {"target": "main", "reason": "over-budget"},
                                                                      fake, nob), None)
    expect("wake none without new anomaly", wake_main([], {"target": "main", "reason": "disabled"}, fake, nob), None)
    expect("wake main", wake_main(["operator-run-missing(failed)", "ram-low(9%)"], {"target": "main", "job": "g1"}, fake, nob),
           "card c-1")
    expect("wake card agent", calls and calls[-1][calls[-1].index("--agent") + 1], "main")
    expect("wake card title", calls and calls[-1][3], "Operator run missing (failed): take over its incidents")
    expect("wake card kind label", calls[-1][calls[-1].index("--labels") + 1], "module:agent-operator,src:pulse,pulse:run-missing")
    expect("wake failure recorded", wake_main(["operator-run-missing(failed)"], {"target": "main"},
                                             lambda cmd: (_ for _ in ()).throw(OSError("x")), nob), "card-failed(OSError)")
    for why in UNAVAILABLE:
        expect(f"wake main operator {why}", wake_main(["ram-low(9%)", "disk-low(4%)"], {"target": "main", "reason": why},
                                                     fake, nob), "card c-1")
    expect("wake unavailable title", calls[-1][3], "Operator unavailable (automations-unreadable): handle 2 new pulse anomalies")
    expect("wake unavailable label", calls[-1][calls[-1].index("--labels") + 1], "module:agent-operator,src:pulse,pulse:unavailable")
    # one open card per kind: an open card (label or legacy title) blocks a new one; done/other kinds do not
    board = lambda *cards: (lambda cmd: json.dumps({"cards": list(cards)}))
    card = lambda i, st, title, labels: {"id": i, "status": st, "title": title, "labels": labels}
    n0 = len(calls)
    expect("dedupe open by label", wake_main(["operator-run-missing(failed)"], {"target": "main"}, fake,
                                             board(card("k1", "todo", "x", ["src:pulse", "pulse:run-missing"]))),
           "card k1 already open")
    expect("dedupe open legacy title", wake_main(["operator-run-missing(not-started)"], {"target": "main"}, fake,
                                                 board(card("k2", "running", "Operator run missing (failed): take over its incidents",
                                                            ["module:agent-operator", "src:pulse"]))), "card k2 already open")
    expect("dedupe made no card", len(calls), n0)
    expect("done card does not block", wake_main(["operator-run-missing(failed)"], {"target": "main"}, fake,
                                                 board(card("k3", "done", "x", ["src:pulse", "pulse:run-missing"]))), "card c-1")
    expect("other kind does not block", wake_main(["ram-low(9%)"], {"target": "main", "reason": "disabled"}, fake,
                                                  board(card("k4", "todo", "x", ["src:pulse", "pulse:run-missing"]))), "card c-1")
    expect("non-pulse card does not block", wake_main(["operator-run-missing(failed)"], {"target": "main"}, fake,
                                                      board(card("k5", "todo", "Operator run missing", ["module:x"]))), "card c-1")
    expect("board unreadable creates", wake_main(["operator-run-missing(failed)"], {"target": "main"}, fake,
                                                 lambda cmd: "not json"), "card c-1")
    expect("board list raises creates", open_wake_card("run-missing", lambda cmd: (_ for _ in ()).throw(OSError("x"))), "?")
    # Operator activity budget (rolling 24 h, cap = wakes allowed, over = count >= max)
    NOW = 2 * 10**12
    run_at = lambda m, **k: dict({"action": "finished", "status": "ok", "triggerFired": True, "runAtMs": NOW - m * 60000,
                                   "usage": {"total_tokens": 1000}}, **k)
    runs = lambda n, age_min=10: [run_at(age_min + i) for i in range(n)]
    bud = lambda r, **cc: operator_budget(r, NOW, dict(DEFAULTS, **cc))
    expect("budget under", {k: bud(runs(5))[k] for k in ("count", "max", "over", "tokens")},
           {"count": 5, "max": 12, "over": False, "tokens": 5000})
    expect("budget under no anomaly", budget_anomaly(bud(runs(11))), None)
    expect("budget at cap", (bud(runs(12))["over"], budget_anomaly(bud(runs(12)))), (True, "operator-over-budget(12/12)"))
    expect("budget over", budget_anomaly(bud(runs(20))), "operator-over-budget(20/12)")
    expect("budget excludes skipped/quiet", bud(runs(11) + [run_at(5, status="skipped"), run_at(6, triggerFired=False),
                                                          run_at(7, action="started")])["count"], 11)
    expect("budget recovery after window", bud(runs(20, age_min=24 * 60 + 1))["over"], False)
    expect("budget partial window", bud(runs(6) + runs(10, age_min=24 * 60 + 1))["count"], 6)
    expect("budget token cap", budget_anomaly(bud(runs(3), operator_max_tokens_24h=3000)), "operator-over-budget(3000/3000 tokens)")
    expect("budget no token cap by default", bud(runs(3))["max_tokens"], None)
    rc_ = operator_runs_cmd("g1")
    expect("runs cmd within CLI limit", int(rc_[rc_.index("--limit") + 1]) <= 200, True)
    expect("budget unreadable", (bud(None)["over"], bud(None)["error"]), (False, "runs-unreadable"))
    esc_over, anom = apply_budget({"target": "operator", "job": "g1"}, bud(runs(13)), DEFAULTS)
    expect("over budget sets anomaly", anom, "operator-over-budget(13/12)")
    expect("over budget target main", (esc_over.get("target"), esc_over.get("reason"), esc_over["budget"].get("over")),
           ("main", "over-budget", True))
    esc_ok, anom = apply_budget({"target": "operator", "job": "g1"}, bud(runs(2)), DEFAULTS)
    expect("under budget keeps operator", (esc_ok["target"], anom, esc_ok["budget"]["count"]), ("operator", None, 2))
    expect("over budget dedup on name", dedup_key("operator-over-budget(13/12)"), "operator-over-budget")
    expect("wake main over budget", wake_main(["operator-over-budget(13/12)"], esc_over, fake, nob), "card c-1")
    expect("wake over budget title", calls[-1][3], "Operator over budget (13/12 in 24 h): take over its incidents")
    expect("wake over budget P1 main", (calls[-1][calls[-1].index("--priority") + 1],
                                        calls[-1][calls[-1].index("--agent") + 1]), ("high", "main"))
    with tempfile.TemporaryDirectory() as td:
        cp = os.path.join(td, "lifecycle.json")
        json.dump({"pulse": {"dedup_hours": 3}, "operator": {"max_wakes_24h": 4, "owner_wait_label": "x"}}, open(cp, "w"))
        expect("cap from operator key", (cfg(cp)["operator_max_wakes_24h"], cfg(cp)["dedup_hours"]), (4, 3))
        expect("cap default", cfg(os.path.join(td, "none.json"))["operator_max_wakes_24h"], 12)
        sent_b = []
        snd_b = lambda conf, text: (sent_b.append(text) or True, "fake http 200")
        ap = os.path.join(td, "alert.json")
        expect("budget alert none when under", budget_alert(["ram-low(9%)"], esc_ok, NOW / 1000, ap, snd_b), None)
        expect("budget alert SKIP without alert.json",
               budget_alert(["operator-over-budget(13/12)"], esc_over, NOW / 1000, ap, snd_b).split()[0], "SKIP")
        open(ap, "w").write(json.dumps({"channel": "ntfy", "ntfy": {"topic": "t"}}))
        os.chmod(ap, 0o600)
        expect("budget alert sent", budget_alert(["operator-over-budget(13/12)"], esc_over, NOW / 1000, ap, snd_b).split()[0],
               "ALERT")
        expect("budget alert text", len(sent_b) == 1 and "13 wakes in 24 h (cap 12" in sent_b[0], True)
        expect("budget alert send failure", budget_alert(["operator-over-budget(13/12)"], esc_over, NOW / 1000, ap,
                                                         lambda conf, text: (False, "http 500")).split()[0], "FAIL")

    with tempfile.TemporaryDirectory() as td:
        expect("dedup first", dedup(["ram-low(12%)", "automation-failing(A)"], 10**9, 6, td),
               ["ram-low(12%)", "automation-failing(A)"])
        expect("dedup measured value change", dedup(["ram-low(11%)", "automation-failing(B)"], 10**9 + 3600, 6, td),
               ["automation-failing(B)"])
        expect("dedup after window", dedup(["ram-low(10%)"], 10**9 + 7 * 3600, 6, td), ["ram-low(10%)"])
    with tempfile.TemporaryDirectory() as td:
        pl = os.path.join(td, "p.plist")
        import io, contextlib
        with contextlib.redirect_stdout(io.StringIO()):
            expect("check not installed", pulse_fresh(100, td, pl), 0)
            open(pl, "w").close()
            expect("check missing", pulse_fresh(100, td, pl), 1)
            json.dump({"ts_s": 100, "exit": 0}, open(os.path.join(td, "status.json"), "w"))
            expect("check fresh", pulse_fresh(160, td, pl), 0)
            expect("check stale", pulse_fresh(100 + 71 * 60, td, pl), 1)

    # hostname drift
    expect("host match .local", hostname_drift("Box-3.local", "box-3"), None)
    expect("host unset", hostname_drift("Box-3.local", None), None)
    expect("host drift", hostname_drift("Box-3.local", "Box-2"), "hostname-drift(box-3!=box-2)")

    # launchd-disabled LaunchAgent = paused by its owner: info, not a not-loaded anomaly (card 16dcbfdd, WP1)
    pd = ('disabled services = {\n\t\t"ai.x.paused" => disabled\n\t\t"ai.x.on" => enabled\n'
          '\t\t"ai.x.old" => true\n\t\t"com.other" => disabled\n\t}\n')
    expect("disabled parse", disabled_labels(pd), {"ai.x.paused", "ai.x.old", "com.other"})
    expect("disabled unreadable", disabled_labels(None), set())
    global HOME
    home0 = HOME
    with tempfile.TemporaryDirectory() as td:
        HOME = td
        os.makedirs(os.path.join(td, "Library/LaunchAgents"))
        for lab in ("ai.x.paused", "ai.x.down", "ai.x.run", "ai.x.on"):
            open(os.path.join(td, "Library/LaunchAgents", lab + ".plist"), "w").close()
        listing = "PID\tStatus\tLabel\n123\t0\tai.x.run\n-\t0\tai.x.on\n"
        try:
            la = launchagents(listing, "ai.x.", disabled_labels(pd))
            expect("la paused", la["paused"], ["ai.x.paused"])
            expect("la bad", la["bad"], ["ai.x.down:not-loaded"])
            expect("la no disabled list", launchagents(listing, "ai.x.")["bad"],
                   ["ai.x.down:not-loaded", "ai.x.paused:not-loaded"])
            # disabled but still loaded and crashing: still an anomaly, the pause excuses only not-loaded
            crash = listing + "-\t78\tai.x.paused\n"
            expect("la disabled loaded crash", launchagents(crash, "ai.x.", disabled_labels(pd))["bad"],
                   ["ai.x.down:not-loaded", "ai.x.paused:exit-78"])
        finally:
            HOME = home0
    expect("drift dedup key", dedup_key("hostname-drift(a!=b)"), "hostname-drift")
    expect("verdict ok", gateway_verdict('{"ok": true}', 0), (True, None))
    expect("verdict err", gateway_verdict(None, 1, "warn\nError: lock owner unverifiable\n"),
           (False, "rc=1: Error: lock owner unverifiable"))
    expect("verdict timeout", gateway_verdict(None, "timeout"), (False, "rc=timeout"))

    # watcher state machine: debounce, alert, hourly repeat, one recovered
    T = 1_000_000
    s, a = watch_decide({}, False, "e1", T)
    expect("debounce 1st failure", a, None)
    s, a = watch_decide(s, False, "e2", T + 300)
    expect("alert on 2nd failure", a, "alert")
    expect("down since first failure", s["down_since_s"], T)
    s = mark_sent(s, a, T + 300)
    s, a = watch_decide(s, False, "e3", T + 600)
    expect("no repeat within the hour", a, None)
    s, a = watch_decide(s, False, "e4", T + 300 + 3600)
    expect("repeat after an hour", a, "repeat")
    s = mark_sent(s, a, T + 300 + 3600)
    s, a = watch_decide(s, True, None, T + 4200)
    expect("recovered once", a, "recovered")
    s = mark_sent(s, a, T + 4200)
    s, a = watch_decide(s, True, None, T + 4500)
    expect("no second recovered", a, None)
    expect("failures reset", s["consecutive_failures"], 0)
    s, a = watch_decide(s, False, "x", T + 4800)
    s, a = watch_decide(s, True, None, T + 5100)
    expect("blip without alert: no recovered", a, None)
    expect("blip reset", s["consecutive_failures"], 0)
    s, a = watch_decide({"consecutive_failures": 1, "alerted": False}, False, "y", T)
    expect("unsent alert retried", watch_decide(s, False, "y", T + 300)[1], "alert")

    # end to end with injected probe and sender (no network, no Gateway)
    with tempfile.TemporaryDirectory() as td:
        ap = os.path.join(td, "alert.json")
        c = dict(DEFAULTS, expected_hostname="box-2")
        sent = []
        down = lambda t: (False, "rc=1: lock unverifiable")
        up = lambda t: (True, None)
        snd = lambda conf, text: (sent.append(text) or True, "fake http 200")
        run = lambda p, t, **k: gateway_watch(c=c, now_s=t, life=td, alert_path=ap, probe=p, host="box-3.local",
                                              sender=snd, **k)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            expect("e2e debounce", run(down, T), 0)
            expect("e2e skip no alert.json", run(down, T + 300), 0)
            expect("e2e skip not marked", json.load(open(os.path.join(td, "gateway-watch.json")))["alerted"], False)
            tok = os.path.join(td, "tok")
            open(tok, "w").write("SECRETTOKEN42\n")
            os.chmod(tok, 0o600)
            open(ap, "w").write(json.dumps({"channel": "telegram-bot",
                                            "telegram-bot": {"chat_id": 1, "token_source": "file:" + tok}}))
            os.chmod(ap, 0o644)
            expect("e2e bad mode fails", run(down, T + 600), 1)
            with contextlib.redirect_stdout(io.StringIO()):
                expect("check bad mode", check_watch(T, td, os.path.join(td, "none"), __file__, ap), 1)
            os.chmod(ap, 0o600)
            expect("e2e alert sent", run(down, T + 900), 0)
            expect("e2e dry-run no state", run(up, T + 1000, dry_run=True), 0)
            expect("e2e no repeat", run(down, T + 1200), 0)
            expect("e2e recovered", run(up, T + 1500), 0)
            expect("e2e quiet after", run(up, T + 1800), 0)
        lines = out.getvalue().splitlines()
        expect("e2e markers", [l.split()[0] for l in lines], ["OK", "SKIP", "FAIL", "ALERT", "ALERT", "OK", "ALERT", "OK"])
        expect("e2e two messages", len(sent), 2)
        expect("alert text", all(k in sent[0] for k in ("box-3", "expected box-2 (DRIFT)", "lock unverifiable")), True)
        expect("recovered text", "recovered" in sent[1], True)
        expect("credential never printed", "SECRETTOKEN42" in out.getvalue(), False)
        co = io.StringIO()
        with contextlib.redirect_stdout(co):
            expect("check alert 600 resolves", check_watch(T, td, os.path.join(td, "none"), __file__, ap), 0)
            expect("check repo plist missing", check_watch(T, td, os.path.join(td, "none"), "/nonexistent", ap), 1)
            os.chmod(tok, 0o644)
            expect("check token file not 600", check_watch(T, td, os.path.join(td, "none"), __file__, ap), 1)
            open(ap, "w").write(json.dumps({"channel": "telegram-bot",
                                            "telegram-bot": {"chat_id": 1, "token": "INLINE99"}}))
            expect("check inline token refused", check_watch(T, td, os.path.join(td, "none"), __file__, ap), 1)
            noalert = os.path.join(td, "no-alert.json")
            expect("check installed + no alert.json fails", check_watch(T + 1800, td, __file__, __file__, noalert), 1)
            expect("check not installed + no alert.json ok",
                   check_watch(T + 1800, td, os.path.join(td, "none"), __file__, noalert), 0)
        expect("check prints no secret", any(x in co.getvalue() for x in ("SECRETTOKEN42", "INLINE99", tok)), False)

    # token sources
    os.environ["ALTA_PULSE_SELFTEST_TOK"] = "envtok"
    expect("token env", resolve_token("env:ALTA_PULSE_SELFTEST_TOK"), ("envtok", None))
    del os.environ["ALTA_PULSE_SELFTEST_TOK"]
    expect("token env empty", resolve_token("env:ALTA_PULSE_SELFTEST_TOK")[0], None)
    expect("token openclaw-store refused", resolve_token("openclaw-store:x")[0], None)
    expect("token bad scheme", resolve_token("http:x")[0], None)
    expect("token no scheme", resolve_token("abc")[0], None)

    # Telegram: sendMessage is the only method named in this file (the Gateway is the bot's single reader)
    src = open(os.path.realpath(__file__)).read()
    for bad in ("get" + "Updates", "set" + "Webhook", "delete" + "Webhook"):
        expect(f"no {bad} in pulse.py", bad in src, False)
    q = '", "'
    for bad in ("gateway" + q + "restart", "gateway" + q + "start", "kick" + "start", "launchctl" + q + "kill",
                "boot" + "out"):
        expect(f"no restart path ({bad})", bad in src, False)
    rb, re_ = "# " + "-" * 64 + " gateway-recover BEGIN", "# " + "-" * 64 + " gateway-recover END"
    expect("recover block delimited once", (src.count(rb), src.count(re_)), (1, 1))
    outside = src[:src.find(rb)] + src[src.find(re_):]  # the app quit/reopen lives only in gateway-recover
    for bad in ("open" + q + "-g", "to " + "quit", "os." + "kill("):
        expect(f"restart call only in gateway-recover ({bad})", bad in outside, False)
    fails.extend(recover_selftest())

    # senders: request shape only, no network
    r = telegram_request({"chat_id": 5, "thread_id": 3}, "TKN", "hi")
    expect("telegram sendMessage", r.full_url, "https://api.telegram.org/botTKN/sendMessage")
    expect("telegram body", sorted(urllib.parse.parse_qs(r.data.decode())), ["chat_id", "disable_web_page_preview",
                                                                               "message_thread_id", "text"])
    expect("ntfy https only", _raises(lambda: ntfy_request({"server": "http://x", "topic": "t"}, None, "hi")), True)
    expect("ntfy url", ntfy_request({"topic": "a b"}, None, "hi").full_url, "https://ntfy.sh/a%20b")
    expect("secret scrub", _secret_free("url .../botSECRET1/x", "SECRET1"), "url .../bot***/x")
    for f in fails:
        print("FAIL " + f)
    print("OK selftest" if not fails else f"FAIL selftest {len(fails)}")
    return 1 if fails else 0


def _raises(fn):
    try:
        fn()
        return False
    except Exception:
        return True


def main(argv):
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    if argv[0] in ("--once", "once", "run"):
        return once()
    if argv[0] == "gateway-watch":
        return watch_main("--dry-run" in argv[1:])
    if argv[0] == "gateway-recover":
        try:
            return recover_main("--dry-run" in argv[1:])
        except Exception as e:
            traceback.print_exc()
            print(f"FAIL gateway-recover {e.__class__.__name__}: {e}"[:300])
            return 1
    if argv[0] == "check":
        return check()
    if argv[0] == "status":
        try:
            print(open(os.path.join(LIFE, "status.json")).read())
            return 0
        except OSError:
            print("NONE no status.json yet")
            return 0
    if argv[0] == "selftest":
        return selftest()
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
