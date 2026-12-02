#!/usr/bin/env -S /opt/homebrew/bin/python3 -I
"""inngest-bridge.py: forward allowlisted Alta events from the alta-event journal to the local Inngest server.

Usage:
  inngest-bridge.py run    [--journal-dir D] [--state-dir D] [--dry-run]   one pass (the LaunchAgent runs it every minute)
  inngest-bridge.py loop   [--interval 60] [...]                           a pass every --interval seconds
  inngest-bridge.py status [--journal-dir D] [--state-dir D]               cursor, allowlist, last forwards (read-only)

Journal first: alta-event writes the journal (~/.local/share/events/journal-YYYY-MM.jsonl), which stays the source of
truth. The bridge only reads it, from a byte cursor kept per journal folder in the state dir
(~/.local/share/inngest-spike/cursor-<hash>.json), and POSTs each new `event` record whose type is in the allowlist to
the Inngest Event API on 127.0.0.1 (POST /e/<event key>). The Alta event id is the Inngest event id, so a re-send
after a crash is deduplicated by Inngest; the cursor moves only after the server answered 200, and only over
complete lines. Every other record (route records, other types) is skipped: nothing else leaves the journal.

Environment: ALTA_EVENTS_DIR (journal), INNGEST_SPIKE_STATE (state dir), INNGEST_BRIDGE_ALLOWLIST (file, one type per
line, # comments), INNGEST_EVENT_API (default http://127.0.0.1:8288, loopback only), INNGEST_EVENT_KEY (tests; else
the key store: INNGEST_SPIKE_KEYSTORE=keychain|file, unset = file when ~/.config/alta/inngest-spike/keys.env exists,
else Keychain service alta-inngest account event-key). The key is never printed.
Last line: `OK ...` or `FAIL <reason>`. Exit 0 OK, 1 FAIL, 2 usage.
"""
import argparse
import datetime
import fcntl
import glob
import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HOME = os.path.expanduser("~")
HERE = os.path.dirname(os.path.realpath(__file__))
BATCH = 50
LOOPBACK = {"127.0.0.1", "localhost", "::1"}


class Fail(Exception):
    pass


def journal_dir(a):
    return a.journal_dir or os.environ.get("ALTA_EVENTS_DIR") or os.path.join(HOME, ".local", "share", "events")


def state_dir(a):
    return a.state_dir or os.environ.get("INNGEST_SPIKE_STATE") or os.path.join(HOME, ".local", "share", "inngest-spike")


def cursor_path(sd, jd):
    h = hashlib.sha256(os.path.realpath(jd).encode()).hexdigest()[:12]
    return os.path.join(sd, f"cursor-{h}.json")


def load_allowlist():
    p = os.environ.get("INNGEST_BRIDGE_ALLOWLIST") or os.path.join(HERE, "bridge-allowlist.txt")
    try:
        with open(p, encoding="utf-8") as f:
            return {ln.split("#", 1)[0].strip() for ln in f} - {""}
    except OSError as e:
        raise Fail(f"allowlist unreadable: {p}: {e.strerror}")


def api_base():
    base = os.environ.get("INNGEST_EVENT_API", "http://127.0.0.1:8288").rstrip("/")
    u = urllib.parse.urlparse(base)
    if u.scheme != "http" or u.hostname not in LOOPBACK:
        raise Fail(f"INNGEST_EVENT_API must be http on loopback, got {u.scheme}://{u.hostname}")
    return base


def event_key():
    k = os.environ.get("INNGEST_EVENT_KEY")
    if k:
        return k
    kenv = os.environ.get("INNGEST_SPIKE_KEYS_ENV") or os.path.join(HOME, ".config", "alta", "inngest-spike", "keys.env")
    store = os.environ.get("INNGEST_SPIKE_KEYSTORE") or ("file" if os.path.exists(kenv) else "keychain")
    if store == "file":
        try:
            with open(kenv, encoding="utf-8") as f:
                for ln in f:
                    if ln.startswith("event-key=") and ln.strip() != "event-key=":
                        return ln.strip().split("=", 1)[1]
        except OSError:
            pass
        raise Fail(f"no event-key in the file key store {kenv}; run scripts/install.sh --keystore file --apply")
    r = subprocess.run(["/usr/bin/security", "find-generic-password", "-s", "alta-inngest", "-a", "event-key", "-w"],
                       capture_output=True, text=True, timeout=20)
    if r.returncode != 0 or not r.stdout.strip():
        raise Fail("no event key in Keychain (service alta-inngest, account event-key); run scripts/install.sh --apply")
    return r.stdout.strip()


def read_cursor(p):
    try:
        with open(p) as f:
            c = json.load(f)
        return c if isinstance(c, dict) else {}
    except (OSError, ValueError):
        return {}


def write_json(p, obj):
    tmp = f"{p}.tmp-{os.getpid()}"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(obj, f, indent=1, sort_keys=True)
        f.write("\n")
    os.replace(tmp, p)


def to_ms(ts):
    try:
        return int(datetime.datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ")
                   .replace(tzinfo=datetime.timezone.utc).timestamp() * 1000)
    except (TypeError, ValueError):
        return int(time.time() * 1000)


def scan(jd, cursor, allow):
    """Yield (file, end_offset, inngest_event or None) for each complete line after the cursor."""
    for p in sorted(glob.glob(os.path.join(jd, "journal-*.jsonl"))):
        name = os.path.basename(p)
        off = int(cursor.get(name, 0))
        size = os.path.getsize(p)
        if off > size:
            raise Fail(f"{name}: cursor {off} beyond file size {size} (journal rewritten?)")
        with open(p, "rb") as f:
            f.seek(off)
            for raw in f:
                if not raw.endswith(b"\n"):
                    break  # a line still being written: next pass
                off += len(raw)
                ev = None
                try:
                    rec = json.loads(raw)
                    if rec.get("rec") == "event" and rec["event"].get("type") in allow:
                        e = rec["event"]
                        ev = {"id": e["id"], "name": e["type"], "ts": to_ms(e.get("ts")),
                              "data": {"alta": {k: e.get(k) for k in ("id", "type", "tv", "source", "ts", "parent")},
                                       "data": e.get("data") or {}}}
                except (ValueError, KeyError, AttributeError, TypeError):
                    ev = None  # unreadable line: alta-event check reports it; the bridge never forwards it
                yield name, off, ev


def post(base, key, events):
    req = urllib.request.Request(f"{base}/e/{urllib.parse.quote(key, safe='')}", method="POST",
                                 data=json.dumps(events).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            if r.status != 200:
                raise Fail(f"Event API answered {r.status}")
    except urllib.error.HTTPError as e:
        raise Fail(f"Event API answered {e.code}")
    except (urllib.error.URLError, OSError) as e:
        raise Fail(f"Event API unreachable at {base}: {getattr(e, 'reason', e)}")


def one_pass(a):
    jd, sd = journal_dir(a), state_dir(a)
    os.makedirs(sd, mode=0o700, exist_ok=True)
    allow = load_allowlist()
    with open(os.path.join(sd, ".bridge.lock"), "a") as lk:
        try:
            fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return "OK another pass is running"
        cp = cursor_path(sd, jd)
        cursor = read_cursor(cp)
        pending, new_cursor = [], dict(cursor)
        base = key = None
        sent = skipped = 0

        def flush():
            nonlocal pending, sent, base, key
            if not pending:
                return
            if a.dry_run:
                for e in pending:
                    print(f"would send {e['id']} {e['name']}")
            else:
                if key is None:
                    base, key = api_base(), event_key()
                post(base, key, pending)
                with open(os.path.join(sd, "forwarded.log"), "a") as f:
                    for e in pending:
                        f.write(f"{datetime.datetime.now(datetime.timezone.utc):%Y-%m-%dT%H:%M:%SZ} {e['id']} {e['name']}\n")
            sent += len(pending)
            pending = []

        pending_cursor = dict(new_cursor)
        for name, off, ev in scan(jd, cursor, allow):
            if ev:
                pending.append(ev)
            else:
                skipped += 1
            pending_cursor[name] = off
            if len(pending) >= BATCH:
                flush()
                new_cursor = dict(pending_cursor)
                if not a.dry_run:
                    write_json(cp, new_cursor)
        flush()
        new_cursor = pending_cursor
        if not a.dry_run and new_cursor != cursor:
            write_json(cp, new_cursor)
        return f"OK forwarded {sent} skipped {skipped}" + (" (dry run)" if a.dry_run else "")


def status(a):
    jd, sd = journal_dir(a), state_dir(a)
    print(f"journal {jd}")
    print(f"cursor {cursor_path(sd, jd)}: {json.dumps(read_cursor(cursor_path(sd, jd)), sort_keys=True)}")
    print(f"allowlist {' '.join(sorted(load_allowlist()))}")
    log = os.path.join(sd, "forwarded.log")
    if os.path.exists(log):
        with open(log) as f:
            lines = f.readlines()
        print(f"forwarded total {len(lines)}")
        for ln in lines[-5:]:
            print("  " + ln.rstrip())
    return "OK status"


def main():
    ap = argparse.ArgumentParser(add_help=True, usage=__doc__.split("\n\n")[1])
    ap.add_argument("cmd", choices=["run", "loop", "status"])
    ap.add_argument("--journal-dir")
    ap.add_argument("--state-dir")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--interval", type=int, default=60)
    a = ap.parse_args()
    try:
        if a.cmd == "status":
            print(status(a))
        elif a.cmd == "run":
            print(one_pass(a))
        else:
            while True:
                try:
                    print(one_pass(a), flush=True)
                except Fail as e:
                    print(f"WARN {e}", flush=True)
                time.sleep(max(5, a.interval))
    except Fail as e:
        print(f"FAIL {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
