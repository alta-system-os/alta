#!/usr/bin/env python3
"""podcast-episode.py: interactive morning podcast episodes (Telegram chapters + buttons + per-listener ledger).

Usage: podcast-episode.py {plan|validate|build|start|cb|status|check} [args]   (--help for details)

  plan [DATE]              read-only: what to exclude / boost for DATE's selection (JSON)
  validate DATE            read-only: check DATE/items.json (counts, words, duplicates)  -> OK | FAIL lines
  build DATE [--phase first|rest|all]
                           synthesize audio sequentially (lock + memory check); applies the owner's tts_respell pairs
  start DATE               actions JSON for the opening batch (intro + first 3 items); logs `sent`
  cb VALUE                 handle a button value (mp:next|all|more|seen:DATE[:N]); actions JSON; logs to the ledger
  status DATE              read-only: episode state
  check                    read-only health check (no writes, no network except the local TTS /models probe)

Owner values (workflow briefing, `alta-hook param briefing <name>`): podcast_listener,
timezone, tts_respell. Environment: MP_LISTENER (default: param podcast_listener), MP_ROOT (default ~/.local/share/morning-podcast),
MP_OUTBOX (default ~/.openclaw/workspace/outbox/morning-podcast). Each listener has its own
ledger file (ledger-<listener>.jsonl) and its own target file (listener-<listener>.json); nothing
is shared between listeners. Episode id "TEST" writes to ledger-<listener>-test.jsonl, never to the real ledger.

Actions JSON (stdout of start/cb): {"ok":true,"actions":[{"tool":"message","params":{...}} | {"say":"..."}]}
The agent sends every `params` object as-is with the `message` tool, in order. Nothing else.
"""
import datetime as dt
import fcntl
import json
import os
import re
import subprocess
import sys
import time
import unicodedata
from pathlib import Path

HOME = Path.home()
def _alta_engine():
    """The Alta Engine checkout: $ALTA_ENGINE, else `engine` in the machine config, else the alta-hook link's target."""
    e = os.environ.get("ALTA_ENGINE", "")
    if not e:
        try:
            for line in open(os.environ.get("ALTA_SYSTEM_TOML") or os.path.expanduser("~/.config/alta/system.toml")):
                m = re.match(r'^engine\s*=\s*"([^"]+)"', line)
                if m:
                    e = m.group(1)
                    break
        except OSError:
            pass
    if not e:
        hook = os.path.expanduser("~/.local/bin/alta-hook")
        if os.path.islink(hook):
            e = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(hook))))
    return os.path.expanduser(e)


ENGINE = Path(_alta_engine() or "/nonexistent")   # the Engine checkout (alta-hook)
HOOK = os.environ.get("ALTA_HOOK") or str(ENGINE / "scripts" / "run" / "alta-hook")


def param(name, default=""):
    """Owner value through alta-hook param briefing <name>; default when unavailable."""
    try:
        r = subprocess.run([HOOK, "param", "briefing", name], capture_output=True, text=True,
                           timeout=10)
        v = r.stdout.strip()
        return v if r.returncode == 0 and v else default
    except (OSError, subprocess.SubprocessError):
        return default


def owner_tz():
    name = os.environ.get("MP_TZ") or param("timezone")
    if name:
        try:
            from zoneinfo import ZoneInfo
            return ZoneInfo(name)
        except Exception:
            pass
    return dt.datetime.now().astimezone().tzinfo


LISTENER = os.environ.get("MP_LISTENER") or param("podcast_listener", "owner")
ROOT = Path(os.environ.get("MP_ROOT", HOME / ".local/share/morning-podcast")).expanduser()
OUTBOX = Path(os.environ.get("MP_OUTBOX", HOME / ".openclaw/workspace/outbox/morning-podcast")).expanduser()
TTS = os.environ.get("MP_TTS", str(HOME / ".local/bin/tts-synth.sh"))
FIRST_BATCH = 3
PRESYNTH_DEEP = 3
DEDUP_DAYS = 30
SCORE_DAYS = 60
MIN_FREE_PCT = 20
SUMMARY_WORDS = (100, 240)  # ~30-60 s spoken (this voice: ~230 words/min)
DEEP_WORDS = (200, 470)     # ~60-120 s spoken
TZ = owner_tz()                          # param timezone, else the machine's local zone
RESPELL = [tuple(x.split("=", 1)) for x in (os.environ.get("MP_TTS_RESPELL") or param("tts_respell")).split() if "=" in x]


def die(msg, code=1):
    print(f"FAIL {msg}")
    sys.exit(code)


def now_iso():
    return dt.datetime.now(TZ).isoformat(timespec="seconds")


def slug(s):
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def story_key(item):
    ents = sorted({slug(e) for e in item.get("entities", []) if slug(e)})
    return f"{slug(item.get('topic', 'misc'))}/{'+'.join(ents)}"


def tts_text(s):
    # Pronunciation rules of the owner (param tts_respell: word=spoken pairs)
    for a, b in RESPELL:
        s = re.sub(r"\b" + re.escape(a) + r"\b", b, s)
    return s


def words(s):
    return len(re.findall(r"\w+", s))


def valid_ep(ep):
    if ep == "TEST" or re.fullmatch(r"\d{4}-\d{2}-\d{2}", ep):
        return ep
    die(f"bad episode id {ep!r} (YYYY-MM-DD or TEST)", 2)


def ep_dir(ep):
    return ROOT / ep


def ledger_path(ep=None):
    return ROOT / (f"ledger-{LISTENER}-test.jsonl" if ep == "TEST" else f"ledger-{LISTENER}.jsonl")


def read_ledger(ep=None):
    p = ledger_path(ep)
    if not p.exists():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            pass
    return out


def log(ep, event, item=None, **extra):
    rec = {"ts": now_iso(), "listener": LISTENER, "episode": ep, "event": event}
    if item:
        rec.update({"n": item["n"], "key": item["key"], "topic": slug(item.get("topic", "misc")),
                    "entities": item.get("entities", []), "title": item.get("title", "")})
    rec.update(extra)
    ROOT.mkdir(parents=True, exist_ok=True)
    with open(ledger_path(ep), "a", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def load_items(ep):
    p = ep_dir(ep) / "items.json"
    if not p.exists():
        die(f"missing {p}", 2)
    data = json.loads(p.read_text(encoding="utf-8"))
    for i, it in enumerate(data.get("items", []), 1):
        it["n"] = i
        it["key"] = story_key(it)
    return data


def load_state(ep):
    p = ep_dir(ep) / "state.json"
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {"cursor": 0, "intro_sent": False, "outro_sent": False, "audio": {}}


def save_state(ep, st):
    p = ep_dir(ep) / "state.json"
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def listener_target():
    p = ROOT / f"listener-{LISTENER}.json"
    if not p.exists():
        die(f"missing {p} (channel + target for listener {LISTENER})", 2)
    return json.loads(p.read_text(encoding="utf-8"))


# ---------------------------------------------------------------- plan / validate

def ep_date(ep):
    return dt.date.today() if ep == "TEST" else dt.date.fromisoformat(ep)


def recent(ledger, days, ref):
    cut = ref - dt.timedelta(days=days)
    for r in ledger:
        try:
            d = dt.date.fromisoformat(r.get("episode", ""))
        except ValueError:
            continue
        if cut <= d < ref:
            yield r


def topic_scores(ledger, ref):
    sc = {}
    for r in recent(ledger, SCORE_DAYS, ref):
        w = 0.5 ** ((ref - dt.date.fromisoformat(r["episode"])).days / 21)  # 3-week half-life
        if r["event"] == "more":
            sc[r["topic"]] = sc.get(r["topic"], 0) + w
        elif r["event"] == "seen":
            sc[r["topic"]] = sc.get(r["topic"], 0) - w
    return {k: round(v, 2) for k, v in sorted(sc.items(), key=lambda kv: -kv[1])}


def dup_of(item, sent):
    ents = {slug(e) for e in item.get("entities", [])}
    for r in sent:
        if r["key"] == item["key"]:
            return r
        if r["topic"] == slug(item.get("topic", "misc")):
            other = {slug(e) for e in r.get("entities", [])}
            if len(ents & other) >= 2:
                return r
    return None


def cmd_plan(args):
    ep = valid_ep(args[0] if args else dt.datetime.now(TZ).date().isoformat())
    ledger = read_ledger(ep)
    ref = ep_date(ep)
    sent = [r for r in recent(ledger, DEDUP_DAYS, ref) if r["event"] == "sent"]
    seen = {(r["episode"], r["n"]) for r in ledger if r["event"] == "seen"}
    print(json.dumps({
        "listener": LISTENER,
        "episode": ep,
        "exclude": [{"key": r["key"], "title": r["title"], "date": r["episode"],
                     "already_known": (r["episode"], r["n"]) in seen} for r in sent],
        "topic_scores": topic_scores(ledger, ref),
        "rule": "Skip any story in exclude unless there is a real new development (then set new_development:true + note). "
                "Positive topic score: prefer, rank higher. Negative: fewer items, rank lower.",
    }, ensure_ascii=False, indent=1))


def validate(ep, data):
    errs, warns = [], []
    items = data.get("items", [])
    if not (10 <= len(items) <= 15) and ep != "TEST":
        warns.append(f"{len(items)} items (target 10-15)")
    for k in ("intro", "outro"):
        if not data.get(k, "").strip():
            errs.append(f"missing {k}")
    ledger = read_ledger(ep)
    sent = [r for r in recent(ledger, DEDUP_DAYS, ep_date(ep)) if r["event"] == "sent"]
    keys = set()
    for it in items:
        n = it["n"]
        for f in ("title", "topic", "summary", "deep"):
            if not str(it.get(f, "")).strip():
                errs.append(f"item {n}: missing {f}")
        if not it.get("entities"):
            errs.append(f"item {n}: entities empty (needed for the story key)")
        if it["key"] in keys:
            errs.append(f"item {n}: duplicate key {it['key']} in this episode")
        keys.add(it["key"])
        ws, wd = words(it.get("summary", "")), words(it.get("deep", ""))
        if not SUMMARY_WORDS[0] <= ws <= SUMMARY_WORDS[1]:
            warns.append(f"item {n}: summary {ws} words (target {SUMMARY_WORDS[0]}-{SUMMARY_WORDS[1]})")
        if not DEEP_WORDS[0] <= wd <= DEEP_WORDS[1]:
            warns.append(f"item {n}: deep {wd} words (target {DEEP_WORDS[0]}-{DEEP_WORDS[1]})")
        d = dup_of(it, sent)
        if d and not it.get("new_development"):
            errs.append(f"item {n}: already sent {d['episode']} ({d['title']}); drop it or set new_development:true + note")
    return errs, warns


def cmd_validate(args):
    if not args:
        die("validate DATE", 2)
    ep = valid_ep(args[0])
    errs, warns = validate(ep, load_items(ep))
    for w in warns:
        print(f"WARN {w}")
    for e in errs:
        print(f"FAIL {e}")
    if errs:
        sys.exit(3)
    print("OK items valid")


# ---------------------------------------------------------------- synthesis

def free_pct():
    try:
        out = subprocess.run(["memory_pressure", "-Q"], capture_output=True, text=True, timeout=20).stdout
        m = re.search(r"free percentage:\s*(\d+)%", out)
        return int(m.group(1)) if m else 100
    except Exception:
        return 100


def wait_memory():
    for _ in range(10):
        p = free_pct()
        if p >= MIN_FREE_PCT:
            return p
        print(f"WARN memory free {p}% < {MIN_FREE_PCT}%, waiting 30 s", file=sys.stderr)
        time.sleep(30)
    die(f"memory free {free_pct()}% stayed below {MIN_FREE_PCT}%, synthesis skipped")


class SynthLock:
    """One synthesis at a time on this Mac, across the automation and button handlers."""
    def __enter__(self):
        ROOT.mkdir(parents=True, exist_ok=True)
        self.f = open(ROOT / ".synth.lock", "w")
        fcntl.flock(self.f, fcntl.LOCK_EX)
        return self

    def __exit__(self, *a):
        fcntl.flock(self.f, fcntl.LOCK_UN)
        self.f.close()


def synth(ep, name, text, st):
    """Synthesize one clip if missing; returns the outbox path. Caller holds SynthLock."""
    d = ep_dir(ep)
    ogg = d / "audio" / f"{name}.ogg"
    out = OUTBOX / LISTENER / ep / f"{name}.ogg"
    if not ogg.exists() or ogg.stat().st_size == 0:
        wait_memory()
        txt = d / "text" / f"{name}.txt"
        txt.parent.mkdir(parents=True, exist_ok=True)
        ogg.parent.mkdir(parents=True, exist_ok=True)
        txt.write_text(tts_text(text).strip() + "\n", encoding="utf-8")
        t0 = time.time()
        r = subprocess.run([TTS, str(txt), str(ogg), "--silence", "0.5"], capture_output=True, text=True, timeout=900)
        if r.returncode != 0 or not ogg.exists():
            die(f"tts {name}: {(r.stderr or r.stdout).strip()[-300:]}")
        m = re.search(r"duration=(\d+)s", r.stdout)
        st["audio"][name] = {"duration": int(m.group(1)) if m else None, "synth_s": round(time.time() - t0)}
        save_state(ep, st)
        print(f"NEW {name} {st['audio'][name]}", file=sys.stderr)
    out.parent.mkdir(parents=True, exist_ok=True)
    if not out.exists() or out.stat().st_mtime < ogg.stat().st_mtime:
        out.write_bytes(ogg.read_bytes())
    return out


def clip_plan(data, phase):
    items = data["items"]
    first = [("intro", data["intro"])] + [(f"item-{i['n']:02d}", i["summary"]) for i in items[:FIRST_BATCH]]
    rest = [(f"item-{i['n']:02d}", i["summary"]) for i in items[FIRST_BATCH:]] + [("outro", data["outro"])] \
        + [(f"deep-{i['n']:02d}", i["deep"]) for i in items[:PRESYNTH_DEEP]]
    return {"first": first, "rest": rest, "all": first + rest}[phase]


def cmd_build(args):
    if not args:
        die("build DATE [--phase first|rest|all]", 2)
    ep = valid_ep(args[0])
    phase = args[args.index("--phase") + 1] if "--phase" in args else "all"
    if phase not in ("first", "rest", "all"):
        die(f"bad phase {phase}", 2)
    data = load_items(ep)
    errs, _ = validate(ep, data)
    if errs:
        for e in errs:
            print(f"FAIL {e}")
        sys.exit(3)
    st = load_state(ep)
    t0 = time.time()
    with SynthLock():
        for name, text in clip_plan(data, phase):
            synth(ep, name, text, st)
    total = sum((v.get("duration") or 0) for v in st["audio"].values())
    print(f"OK build {ep} phase={phase} clips={len(st['audio'])} audio={total}s wall={round(time.time() - t0)}s")


# ---------------------------------------------------------------- delivery actions

def buttons(ep, n):
    return [
        {"label": "⏭ Suivante", "action": {"type": "callback", "value": f"mp:next:{ep}"}, "style": "primary"},
        {"label": "➕ Dis-m'en plus", "action": {"type": "callback", "value": f"mp:more:{ep}:{n}"}},
        {"label": "✓ Déjà vu", "action": {"type": "callback", "value": f"mp:seen:{ep}:{n}"}},
        {"label": "▶ Tout jouer", "action": {"type": "callback", "value": f"mp:all:{ep}"}},
    ]


def voice(path, caption, btns=None):
    tgt = listener_target()
    p = {"action": "send", "channel": tgt["channel"], "target": tgt["target"], "media": str(path),
         "asVoice": True, "message": caption}
    if btns:
        p["presentation"] = {"blocks": [{"type": "buttons", "buttons": btns}]}
    return {"tool": "message", "params": p}


def ensure(ep, name, text, st):
    out = OUTBOX / LISTENER / ep / f"{name}.ogg"
    if (ep_dir(ep) / "audio" / f"{name}.ogg").exists() and out.exists():
        return out
    with SynthLock():  # waits for the automation's batch, then synthesizes on demand
        return synth(ep, name, text, st)


def item_action(ep, data, st, n):
    it = data["items"][n - 1]
    path = ensure(ep, f"item-{n:02d}", it["summary"], st)
    total = len(data["items"])
    log(ep, "sent", it)
    return voice(path, f"{n}/{total} · {it['title']}", buttons(ep, n))


def outro_action(ep, data, st):
    st["outro_sent"] = True
    path = ensure(ep, "outro", data["outro"], st)
    log(ep, "outro")
    return voice(path, "🎙️ Le mot de la fin")


def advance(ep, data, st, count):
    acts = []
    total = len(data["items"])
    while count > 0 and st["cursor"] < total:
        st["cursor"] += 1
        acts.append(item_action(ep, data, st, st["cursor"]))
        save_state(ep, st)
        count -= 1
    if st["cursor"] >= total and not st["outro_sent"]:
        acts.append(outro_action(ep, data, st))  # the last item is followed by the mot de la fin
        save_state(ep, st)
    elif st["cursor"] >= total and st["outro_sent"] and not acts:
        acts.append({"say": "C'est tout pour aujourd'hui."})
    return acts


def emit(acts):
    print(json.dumps({"ok": True, "actions": acts}, ensure_ascii=False, indent=1))


def cmd_start(args):
    if not args:
        die("start DATE", 2)
    ep = valid_ep(args[0])
    data, st = load_items(ep), load_state(ep)
    acts = []
    if not st["intro_sent"]:
        st["intro_sent"] = True
        path = ensure(ep, "intro", data["intro"], st)
        acts.append(voice(path, data.get("caption") or f"🎙️ Morning podcast · {ep}",
                          [{"label": "▶ Tout jouer", "action": {"type": "callback", "value": f"mp:all:{ep}"}}]))
        save_state(ep, st)
    acts += advance(ep, data, st, max(0, FIRST_BATCH - st["cursor"]))
    emit(acts)


def cmd_cb(args):
    if not args:
        die("cb VALUE", 2)
    v = args[0].strip()
    v = v.split("callback_data:", 1)[-1].strip()
    m = re.fullmatch(r"mp:(next|all|more|seen):([0-9-]{10}|TEST)(?::(\d+))?", v)
    if not m:
        die(f"not a podcast callback: {v!r}", 2)
    verb, ep, n = m.group(1), valid_ep(m.group(2)), int(m.group(3) or 0)
    data, st = load_items(ep), load_state(ep)
    total = len(data["items"])
    if verb in ("more", "seen") and not 1 <= n <= total:
        die(f"item {n} out of range 1-{total}", 2)
    if verb == "next":
        emit(advance(ep, data, st, 1))
    elif verb == "all":
        emit(advance(ep, data, st, total + 1))
    elif verb == "seen":
        log(ep, "seen", data["items"][n - 1])
        emit(advance(ep, data, st, 1))
    elif verb == "more":
        it = data["items"][n - 1]
        log(ep, "more", it)
        path = ensure(ep, f"deep-{n:02d}", it["deep"], st)
        emit([voice(path, f"➕ {n}/{total} · {it['title']}",
                    [{"label": "⏭ Suivante", "action": {"type": "callback", "value": f"mp:next:{ep}"}, "style": "primary"}])])


def cmd_status(args):
    ep = valid_ep(args[0] if args else dt.datetime.now(TZ).date().isoformat())
    st = load_state(ep)
    n = len(load_items(ep)["items"]) if (ep_dir(ep) / "items.json").exists() else 0
    print(json.dumps({"episode": ep, "items": n, **st}, ensure_ascii=False, indent=1))


def cmd_check(_):
    ok = True
    if not os.access(TTS, os.X_OK):
        print(f"FAIL tts-synth not executable: {TTS}"); ok = False
    else:
        r = subprocess.run([TTS, "check"], capture_output=True, text=True, timeout=30)
        print(r.stdout.strip() or r.stderr.strip())
        ok &= r.returncode == 0
    tp = ROOT / f"listener-{LISTENER}.json"
    if not tp.exists():
        print(f"FAIL missing {tp}"); ok = False
    lp = ledger_path()
    if lp.exists():
        bad = sum(1 for line in lp.read_text(encoding="utf-8").splitlines() if line.strip() and not line.startswith("{"))
        print(f"{'OK' if not bad else 'FAIL'} ledger {lp.name} lines={len(lp.read_text().splitlines())} bad={bad}")
        ok &= bad == 0
    else:
        print(f"OK ledger {lp.name} not created yet")
    print("OK podcast-episode" if ok else "FAIL podcast-episode")
    sys.exit(0 if ok else 1)


CMDS = {"plan": cmd_plan, "validate": cmd_validate, "build": cmd_build, "start": cmd_start,
        "cb": cmd_cb, "status": cmd_status, "check": cmd_check}

if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help") or sys.argv[1] not in CMDS:
        print(__doc__)
        sys.exit(0 if len(sys.argv) > 1 and sys.argv[1] in ("-h", "--help") else 2)
    CMDS[sys.argv[1]](sys.argv[2:])
