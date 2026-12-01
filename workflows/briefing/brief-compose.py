#!/usr/bin/env -S /usr/bin/python3 -I
"""brief-compose.py : brief blocks composer of the briefing tool (MVP step 1: shadow only).

Design: architect/plans/2026-11-24-brief-blocks.md (amended 2026-11-26). A brief is a list of blocks named in
briefs.default.toml (overlay: overlays/briefing/briefs.toml of the owner's core repo). Two kinds of block:
  - generic block  `<id>`       : blocks/<id>/block.toml + its collector (prints JSON, no LLM);
  - hook block     `hook:<pt>`  : an owner part, run ONLY through `alta-hook run briefing <pt>`; only `section` and
                                  `value` points are allowed, a `record` point is refused (it writes owner state).

  brief-compose.py compose --slot morning [--date YYYY-MM-DD] [--blocks a,b,...]
        runs the slot's blocks in parallel, each with its timeout; writes
        ~/.local/share/briefing/compose/out/<date>-<slot>.json and prints one summary line per block.
        A failing, slow or invalid block becomes one "indisponible" entry. ALWAYS exits 0.
  brief-compose.py shadow-diff [YYYY-MM-DD]
        compares the bundle with the live ~/.local/share/morning-briefing/<date>/inputs.md (06:10 collect): per
        block, presence on both sides, item counts and items found on one side only (times, digits, URLs and news
        order ignored). Writes ~/.local/share/briefing/compose/shadow/<date>.md, prints its path and one summary
        line. Exits 0 (a missing bundle or live file is reported, not an error).
  brief-compose.py contract blocks/<id>
        read-only contract test of one block: block.toml fields, schema, timeout <= 60 s, collector present and
        executable, no personal literal and no owner script name (FAIL). Exit 1 on any FAIL.
  brief-compose.py check
        read-only: the config parses and every block id of every slot resolves (block dir or a section/value hook
        point of module.toml). Exit 1 on any FAIL.

Shadow step: collectors are read-only; no render, no upload, no message, no LLM call (needs_llm blocks are "off";
the composer also sets BRIEF_NO_LLM=1 for every collector). Python 3.9 compatible, stdlib only.
Env (tests): ALTA_HOOK (alta-hook binary, default <engine>/bin/alta-hook), BRIEF_CONFIG (replaces
briefs.default.toml), BRIEF_LIVE_DIR (replaces ~/.local/share/morning-briefing).
"""
import concurrent.futures as cf
import datetime as dt
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time

sys.dont_write_bytecode = True
TOOL = os.path.dirname(os.path.realpath(__file__))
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


# Workflow briefing of alta-system/workflows: the lib and alta-hook come from the Engine checkout
ENGINE = _alta_engine()
sys.path.insert(0, os.path.join(ENGINE, "lib"))
import alta_hooks as H  # noqa: E402

TOOL_ID = "briefing"
HOME = os.path.expanduser("~")
STATE = os.path.join(HOME, ".local", "share", "briefing", "compose")
BLOCKS = os.path.join(TOOL, "blocks")
MAX_TIMEOUT = 60
ID_RE = re.compile(r"^[a-z][a-z0-9-]{0,40}$")
UNAVAILABLE = "indisponible"
# data sources whose absence on this machine turns a block "off" (first word: binary looked up on PATH)
DATA_PROBES = {"workboard": "openclaw", "syncthing": "syncthing", "plaud": "plaud", "calendar": "claude",
               "gmail": "claude", "sunrise": "sunrise.py"}
BLOCK_FIELDS = {"id": str, "title_fr": str, "title_en": str, "slots": list, "code": str, "data": list,
                "collector": str, "schema": str, "timeout_s": (int, float), "needs_llm": bool, "network": bool}


def hook_bin():
    return os.environ.get("ALTA_HOOK") or os.path.join(ENGINE, "scripts", "run", "alta-hook")


def run_env(extra=None):
    env = dict(os.environ)
    # fixed dirs first (cron runs with a bare PATH), then the caller's PATH; ~/.openclaw/bin holds the openclaw CLI
    dirs = [os.path.join(HOME, ".local", "bin"), os.path.join(HOME, ".openclaw", "bin"), "/opt/homebrew/bin",
            "/usr/bin", "/bin", "/usr/sbin", "/sbin"]
    dirs += [x for x in os.environ.get("PATH", "").split(os.pathsep) if x and x not in dirs]
    env["PATH"] = os.pathsep.join(dirs)
    env["ALTA_HOOK"] = hook_bin()
    env["BRIEF_NO_LLM"] = "1"
    env["BRIEF_SHADOW"] = "1"
    env.update(extra or {})
    return env


# ------------------------------------------------------------------ config
def deep_merge(base, over):
    out = dict(base)
    for k, v in over.items():
        out[k] = deep_merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def config_paths():
    default = os.environ.get("BRIEF_CONFIG") or os.path.join(TOOL, "briefs.default.toml")
    try:
        overlay = os.path.join(H.core_repo(), "overlays", TOOL_ID, "briefs.toml")
    except (Exception, SystemExit):
        overlay = None
    return default, overlay


def load_config():
    """(config dict, [paths used]). Raises H.HookError when a file does not parse."""
    default, overlay = config_paths()
    cfg, used = H.load_toml(default), [default]
    if overlay and os.path.isfile(overlay):
        cfg = deep_merge(cfg, H.load_toml(overlay)); used.append(overlay)
    return cfg, used


def module_hooks():
    return (H.load_toml(os.path.join(TOOL, "module.toml")).get("hooks") or {})


def resolve(bid, hooks=None):
    """('block', block.toml dict, dir) | ('hook', declaration, point). Raises ValueError when it does not resolve."""
    if bid.startswith("hook:"):
        point = bid[5:]
        decl = (hooks if hooks is not None else module_hooks()).get(point)
        if not isinstance(decl, dict):
            raise ValueError(f"{bid}: module.toml declares no hook point {point}")
        if decl.get("kind") not in ("section", "value"):
            raise ValueError(f"{bid}: hook point kind {decl.get('kind')!r} refused (only section and value; "
                             "a record hook writes owner state)")
        return "hook", decl, point
    if bid.startswith("private:"):
        raise ValueError(f"{bid}: private blocks are not supported yet (owner parts are hook blocks)")
    if not ID_RE.match(bid):
        raise ValueError(f"{bid}: bad block id")
    d = os.path.join(BLOCKS, bid)
    p = os.path.join(d, "block.toml")
    if not os.path.isfile(p):
        raise ValueError(f"{bid}: no {os.path.relpath(p, ENGINE)}")
    return "block", H.load_toml(p), d


# ------------------------------------------------------------------ minimal JSON Schema subset
TYPES = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}


def _is_type(v, t):
    if t == "integer":
        return isinstance(v, int) and not isinstance(v, bool)
    if t == "number":
        return isinstance(v, (int, float)) and not isinstance(v, bool)
    return isinstance(v, TYPES.get(t, object))


def validate(v, s, path="$"):
    """List of error strings (empty when valid). Supports type, enum, required, properties, items."""
    errs = []
    t = s.get("type")
    if t is not None:
        ts = t if isinstance(t, list) else [t]
        if not any(_is_type(v, x) for x in ts):
            return [f"{path}: expected {t}, got {type(v).__name__}"]
    if "enum" in s and v not in s["enum"]:
        errs.append(f"{path}: {v!r} not in {s['enum']}")
    if isinstance(v, dict):
        for k in s.get("required") or []:
            if k not in v:
                errs.append(f"{path}: missing {k}")
        for k, sub in (s.get("properties") or {}).items():
            if k in v:
                errs += validate(v[k], sub, f"{path}.{k}")
    if isinstance(v, list) and isinstance(s.get("items"), dict):
        for i, x in enumerate(v):
            errs += validate(x, s["items"], f"{path}[{i}]")
            if len(errs) > 5:
                break
    return errs


ENVELOPE = {"type": "object", "required": ["items"], "properties": {
    "items": {"type": "array", "items": {"type": "object", "required": ["text"],
                                         "properties": {"text": {"type": "string"}}}}}}


# ------------------------------------------------------------------ running
def execute(argv, timeout_s, env, cwd):
    """(status, stdout str, stderr tail). status: ok | exit <n> | timeout | spawn <err>. Kills the process group."""
    try:
        p = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             env=env, cwd=cwd, start_new_session=True)
    except OSError as e:
        return f"spawn {e.__class__.__name__}", "", str(e)
    try:
        out, err = p.communicate(timeout=timeout_s)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
        try:
            p.communicate(timeout=5)
        except Exception:
            pass
        return "timeout", "", ""
    o, e = out.decode("utf-8", "replace"), err.decode("utf-8", "replace")[-600:]
    return ("ok" if p.returncode == 0 else f"exit {p.returncode}"), o, e


def last_line(s):
    lines = [l for l in (s or "").strip().splitlines() if l.strip()]
    return lines[-1][:200] if lines else ""


def missing_source(blk):
    for src in blk.get("data") or []:
        b = DATA_PROBES.get(src)
        if b and not shutil.which(b, path=run_env()["PATH"]):
            return f"data source {src} not installed ({b} not found)"
    return None


def run_block(bid, blk, d, date, slot, owner, params):
    entry = {"id": bid, "kind": "block", "title": blk.get("title_en", bid), "title_fr": blk.get("title_fr", bid),
             "code": blk.get("code"), "items": []}
    if slot not in (blk.get("slots") or []):
        entry.update(status="off", reason=f"block not declared for slot {slot}"); return entry
    if blk.get("needs_llm"):
        entry.update(status="off", reason="needs_llm (shadow: no LLM call)"); return entry
    why = missing_source(blk)
    if why:
        entry.update(status="off", reason=why); return entry
    p = dict(blk.get("params") or {}); p.update(params or {})
    coll = os.path.join(d, blk["collector"])
    timeout = min(float(blk.get("timeout_s") or MAX_TIMEOUT), MAX_TIMEOUT)
    t0 = time.monotonic()
    status, out, err = execute([coll, "--date", date, "--owner", owner, "--params-json", json.dumps(p)], timeout,
                               run_env(), d)
    entry["duration_s"] = round(time.monotonic() - t0, 2)
    if status == "exit 2":
        entry.update(status="nodata", reason=last_line(err) or "no data today"); return entry
    if status != "ok":
        entry.update(status=UNAVAILABLE, reason=status + (f" ({last_line(err)})" if last_line(err) else ""))
        return entry
    try:
        data = json.loads(out)
    except ValueError as e:
        entry.update(status=UNAVAILABLE, reason=f"output is not JSON ({e})"); return entry
    errs = validate(data, ENVELOPE)
    try:
        errs += validate(data, json.load(open(os.path.join(d, blk["schema"]))))
    except (OSError, ValueError) as e:
        errs.append(f"schema unreadable: {e}")
    if errs:
        entry.update(status=UNAVAILABLE, reason="out of schema: " + "; ".join(errs[:3])); return entry
    entry["items"] = data["items"]
    entry["data"] = {k: v for k, v in data.items() if k != "items"}
    entry["status"] = "ok" if data["items"] else "nodata"
    return entry


def hooks_log():
    return os.path.join(HOME, ".local", "share", TOOL_ID, "hooks.log")


def log_size():
    try:
        return os.path.getsize(hooks_log())
    except OSError:
        return 0


def hook_reason(point, since):
    """Reason of the hooks.log line written for this point after byte offset `since`, or ''."""
    try:
        with open(hooks_log(), "rb") as f:
            f.seek(since)
            lines = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return ""
    for l in reversed(lines):
        parts = l.split(" ", 3)
        if len(parts) >= 3 and parts[1] == f"{TOOL_ID}.{point}":
            return " ".join(parts[2:])[:200]
    return ""


def run_hook_block(bid, decl, point, date, slot, since):
    """Owner part through `alta-hook run briefing <point>` (never imported, never a record point)."""
    entry = {"id": bid, "kind": "hook", "hook_kind": decl["kind"], "title": decl.get("heading") or point,
             "items": []}
    vals = {"date": date, "kind": slot}
    args = [H.PLACEHOLDER_RE.sub(lambda m: vals.get(m.group(1), ""), a) for a in decl.get("args") or []]
    t0 = time.monotonic()
    status, out, err = execute([hook_bin(), "run", TOOL_ID, point] + args, float(decl.get("timeout_s", 20)) + 15,
                               run_env(), HOME)
    entry["duration_s"] = round(time.monotonic() - t0, 2)
    if status != "ok":
        entry.update(status=UNAVAILABLE, reason=f"alta-hook {status}"); return entry
    lines = [l.rstrip() for l in out.rstrip("\n").splitlines()]
    if decl["kind"] == "section":
        body = lines[1:] if lines and lines[0].startswith("## ") else lines
        body = [l for l in body if l.strip()]
        if not body:
            entry.update(status=UNAVAILABLE, reason=hook_reason(point, since) or "hook printed nothing")
            return entry
        entry["items"] = [{"text": l} for l in body]
        entry["status"] = "ok"
        return entry
    if len(lines) != 1 or not lines[0]:
        entry.update(status=UNAVAILABLE, reason="value hook did not print one line"); return entry
    entry["items"] = [{"text": lines[0]}]
    why = hook_reason(point, since)
    entry["status"] = "default" if why else "ok"
    if why:
        entry["reason"] = "owner hook skipped, tool default used: " + why
    return entry


def owner_slug():
    try:
        return H.alta_owner.owner(H.core_repo())
    except (Exception, SystemExit):
        return "owner"


def today():
    tz = ""
    try:
        tz = H.param(TOOL_ID, "timezone")
    except (Exception, SystemExit):
        pass
    if tz:
        try:
            from zoneinfo import ZoneInfo
            return dt.datetime.now(ZoneInfo(tz)).date().isoformat()
        except Exception:
            pass
    return dt.date.today().isoformat()


def atomic_write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.tmp-{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def cmd_compose(a):
    slot, date, only = "morning", None, None
    i = 0
    while i < len(a):
        if a[i] in ("--slot", "--date", "--blocks") and i + 1 < len(a):
            v = a[i + 1]
            if a[i] == "--slot":
                slot = v
            elif a[i] == "--date":
                date = v
            else:
                only = [x for x in v.split(",") if x]
            i += 2; continue
        print(f"unknown argument {a[i]}", file=sys.stderr); sys.exit(64)
    if not re.match(r"^[a-z]+$", slot):
        print("bad --slot", file=sys.stderr); sys.exit(64)
    if date and not re.match(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$", date):
        print("bad --date", file=sys.stderr); sys.exit(64)
    # From here on the composer always exits 0: a broken config or block is one entry, never a failed brief.
    started = dt.datetime.now().astimezone()
    bundle = {"schema": 1, "slot": slot, "mode": "shadow", "generated_at": started.isoformat(timespec="seconds"),
              "blocks": []}
    try:
        date = date or today()
        bundle["date"] = date
        owner = owner_slug()
        bundle["owner"] = owner
        try:
            cfg, used = load_config()
            bundle["config"] = used
            sc = cfg.get(slot) or {}
            ids = only or list(sc.get("blocks") or [])
            pmap = sc.get("params") or {}
            if not ids:
                bundle["error"] = f"slot {slot}: no blocks configured"
        except (Exception, SystemExit) as e:
            ids, pmap = only or [], {}
            bundle["error"] = f"config: {e}"
        try:
            hooks = module_hooks()
        except (Exception, SystemExit) as e:
            hooks = {}
            bundle["error"] = (bundle.get("error", "") + f" module.toml: {e}").strip()
        since = log_size()
        futs = {}
        results = {}
        with cf.ThreadPoolExecutor(max_workers=max(1, min(8, len(ids)))) as ex:
            for bid in ids:
                try:
                    kind, spec, where = resolve(bid, hooks)
                except (Exception, SystemExit) as e:
                    results[bid] = {"id": bid, "kind": "unknown", "status": UNAVAILABLE, "reason": str(e),
                                    "items": []}
                    continue
                if kind == "hook":
                    futs[ex.submit(run_hook_block, bid, spec, where, date, slot, since)] = bid
                else:
                    futs[ex.submit(run_block, bid, spec, where, date, slot, owner, pmap.get(bid))] = bid
            for f in cf.as_completed(futs):
                bid = futs[f]
                try:
                    results[bid] = f.result()
                except Exception as e:   # a composer bug in one block stays in that block
                    results[bid] = {"id": bid, "status": UNAVAILABLE, "reason": f"{e.__class__.__name__}: {e}",
                                    "items": []}
        bundle["blocks"] = [results[b] for b in ids if b in results]
    except (Exception, SystemExit) as e:
        bundle["error"] = f"{e.__class__.__name__}: {e}"
        bundle.setdefault("date", date or dt.date.today().isoformat())
    bundle["duration_s"] = round((dt.datetime.now().astimezone() - started).total_seconds(), 2)
    out = os.path.join(STATE, "out", f"{bundle['date']}-{slot}.json")
    try:
        atomic_write(out, json.dumps(bundle, ensure_ascii=False, indent=2) + "\n")
        print(out)
    except OSError as e:
        print(f"WARN bundle not written: {e}")
    if bundle.get("error"):
        print(f"WARN {bundle['error']}")
    for b in bundle["blocks"]:
        st = b.get("status")
        if st == UNAVAILABLE:
            print(f"  {b['id']}: {UNAVAILABLE} ({b.get('reason', '')})")
        elif st in ("off", "nodata", "default"):
            print(f"  {b['id']}: {st} ({b.get('reason', '')})")
        else:
            print(f"  {b['id']}: ok ({len(b.get('items') or [])} items)")
    sys.exit(0)


# ------------------------------------------------------------------ shadow diff
def live_sections(text):
    """{heading: [item lines]} from the live inputs.md ('## ' headings; '#' comment lines and 'x:' headers dropped)."""
    out, cur = {}, None
    for raw in text.splitlines():
        l = raw.rstrip()
        if l.startswith("## "):
            cur = l[3:].strip(); out.setdefault(cur, []); continue
        if cur is None or not l.strip() or l.lstrip().startswith("#") or l.strip().endswith(":"):
            continue
        if l.strip().startswith("(skipped"):
            continue
        out[cur].append(l.strip())
    return out


def norm(s):
    """Stable key of an item: no list marker, timestamps, URLs, digits or punctuation (volatile fields)."""
    s = s.strip().lower()
    s = re.sub(r"^(- |\* |[0-9]+\. )", "", s)
    s = re.sub(r"^\[[^\]]*\]\s*", "", s)
    s = re.sub(r"https?://\S+", "", s)
    s = re.sub(r"[0-9]+", "", s).replace(".", "")
    s = re.sub(r"[\W_]+", " ", s, flags=re.UNICODE).strip()
    return s[:80]


def block_live_map(b):
    """Live inputs.md headings (prefixes) a bundle entry corresponds to."""
    if b.get("kind") == "hook":
        return [b.get("title")] if b.get("hook_kind") == "section" else []
    try:
        blk = H.load_toml(os.path.join(BLOCKS, b["id"], "block.toml"))
        return list(blk.get("live_sections") or [])
    except Exception:
        return []


def cmd_shadow_diff(a):
    date = a[0] if a else today()
    if not re.match(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$", date):
        print("bad date", file=sys.stderr); sys.exit(64)
    slot = "morning"
    bpath = os.path.join(STATE, "out", f"{date}-{slot}.json")
    live_root = os.environ.get("BRIEF_LIVE_DIR") or os.path.join(HOME, ".local", "share", "morning-briefing")
    lpath = os.path.join(live_root, date, "inputs.md")
    rep = os.path.join(STATE, "shadow", f"{date}.md")
    md = [f"# Shadow diff, {slot} brief {date}", "",
          f"- bundle: `{bpath}`" + ("" if os.path.isfile(bpath) else " (MISSING)"),
          f"- live: `{lpath}`" + ("" if os.path.isfile(lpath) else " (MISSING)"), ""]
    if not (os.path.isfile(bpath) and os.path.isfile(lpath)):
        md.append("Nothing to compare.")
        atomic_write(rep, "\n".join(md) + "\n")
        print(rep)
        print(f"SHADOW-DIFF {date} MISSING " + ("bundle" if not os.path.isfile(bpath) else "live inputs"))
        sys.exit(0)
    try:
        bundle = json.load(open(bpath, encoding="utf-8"))
        live = live_sections(open(lpath, encoding="utf-8", errors="replace").read())
    except (OSError, ValueError) as e:
        atomic_write(rep, "\n".join(md + [f"Unreadable input: {e}"]) + "\n")
        print(rep); print(f"SHADOW-DIFF {date} ERROR {e}"); sys.exit(0)
    md[2] += f" (generated {bundle.get('generated_at')})"
    used = set()
    rows, details = [], []
    parity = compared = 0
    for b in bundle.get("blocks") or []:
        prefixes = block_live_map(b)
        heads = [h for h in live if any(h.startswith(p) for p in prefixes if p)]
        used.update(heads)
        litems = [x for h in heads for x in live[h]]
        citems = [i.get("text", "") for i in (b.get("items") or [])]
        st = b.get("status")
        if not prefixes:
            verdict = "compose only (no live section)"
        elif not heads:
            verdict = "missing in live"
        elif st in ("off", UNAVAILABLE):
            verdict = f"live only (compose {st})"
        else:
            lk, ck = {norm(x): x for x in litems}, {norm(x): x for x in citems}
            only_l = [lk[k] for k in lk if k not in ck]
            only_c = [ck[k] for k in ck if k not in lk]
            compared += 1
            if not only_l and not only_c:
                parity += 1
                verdict = "parity"
            else:
                verdict = f"differs ({len(only_l)} live only, {len(only_c)} compose only)"
                details.append(f"### {b['id']}")
                details += [f"- live only: {x}" for x in only_l[:10]] + (["- ..."] if len(only_l) > 10 else [])
                details += [f"- compose only: {x}" for x in only_c[:10]] + (["- ..."] if len(only_c) > 10 else [])
                details.append("")
        rows.append(f"| {b['id']} | {', '.join(heads) or '-'} | {st} | {len(litems) if heads else '-'} | "
                    f"{len(citems)} | {verdict} |")
    md += ["| block | live section(s) | compose status | live items | compose items | verdict |",
           "|---|---|---|---|---|---|"] + rows + [""]
    orphan = [h for h in live if h not in used]
    if orphan:
        md += ["Live sections with no block: " + ", ".join(f"{h} ({len(live[h])})" for h in orphan), ""]
    if details:
        md += ["## Items on one side only", ""] + details
    atomic_write(rep, "\n".join(md) + "\n")
    print(rep)
    print(f"SHADOW-DIFF {date} parity {parity}/{compared} compared blocks, {len(bundle.get('blocks') or [])} blocks, "
          f"{len(orphan)} live sections without block")
    sys.exit(0)


# ------------------------------------------------------------------ contract / check (read-only)
def owner_literals():
    """Owner slug, display name and owner hook script names: none may appear inside this workflow (R-053)."""
    lits = set()
    try:
        lits.add(owner_slug())
        dn = H.alta_owner.system_toml().get("display_name")
        if isinstance(dn, str) and dn.strip():
            lits.add(dn.strip())
    except (Exception, SystemExit):
        pass
    try:
        reg, _ = H.load_registry(TOOL_ID)
        for e in ((reg or {}).get("hooks") or {}).values():
            c = (e or {}).get("command") or []
            if c:
                lits.add(c[0])
        # owner hook fillers (overlays/briefing/hooks/<cmd>, R-059)
        hd = os.path.join(H.core_repo(), "overlays", TOOL_ID, "hooks")
        if os.path.isdir(hd):
            lits.update(x for x in os.listdir(hd) if not x.startswith(".") and len(x) > 4)
        # owner module folders of the owner repo (modules/<id>/, legacy scripts/<module>/) and their files
        for sd in (os.path.join(H.core_repo(), "modules"), os.path.join(H.core_repo(), "scripts")):
            if not os.path.isdir(sd):
                continue
            for n in os.listdir(sd):
                p = os.path.join(sd, n)
                if not n.startswith(".") and os.path.isdir(p):
                    lits.add(n)
                    lits.update(x for x in os.listdir(p) if not x.startswith(".") and len(x) > 4)
    except (Exception, SystemExit):
        pass
    return sorted(l for l in lits if l and l != "owner" and len(l) > 2)


def privacy_scan(text, label):
    """(ok, detail) via agent-precommit.sh --scan-text (secrets, private markers, instance paths, keyword list)."""
    scanner = os.path.join(ENGINE, "scripts", "checks", "agent-precommit.sh")
    if not os.path.isfile(scanner):
        return False, f"{scanner} missing (fails closed)"
    try:
        r = subprocess.run(["/bin/zsh", scanner, "--scan-text", label], input=text, capture_output=True, text=True,
                           timeout=30)
    except Exception as e:
        return False, f"scan failed: {e}"
    return r.returncode == 0, (r.stderr.strip().replace("\n", "; ") or "clean")


def contract(d):
    """(lines, n_fail)."""
    out, nf = [], 0

    def say(tag, msg):
        nonlocal nf
        out.append(f"{tag:<4}  {msg}")
        nf += tag == "FAIL"

    d = os.path.realpath(d)
    bid = os.path.basename(d)
    p = os.path.join(d, "block.toml")
    try:
        blk = H.load_toml(p)
    except (Exception, SystemExit) as e:
        say("FAIL", f"{bid}: block.toml: {e}"); return out, nf
    for k, t in BLOCK_FIELDS.items():
        if not isinstance(blk.get(k), t) or (t is bool and not isinstance(blk.get(k), bool)):
            say("FAIL", f"{bid}: field {k} missing or not {t if isinstance(t, type) else 'a number'}")
    if blk.get("id") != bid:
        say("FAIL", f"{bid}: id {blk.get('id')!r} does not match the folder name")
    if blk.get("code") not in ("shared", "private"):
        say("FAIL", f"{bid}: code must be shared or private")
    if not set(blk.get("slots") or []) <= {"morning", "bedtime"} or not blk.get("slots"):
        say("FAIL", f"{bid}: slots must be a non-empty subset of morning, bedtime")
    to = blk.get("timeout_s")
    if isinstance(to, (int, float)) and not 0 < to <= MAX_TIMEOUT:
        say("FAIL", f"{bid}: timeout_s {to} not in (0, {MAX_TIMEOUT}]")
    coll = os.path.join(d, str(blk.get("collector", "")))
    if not blk.get("collector") or "/" in blk["collector"] or not os.path.isfile(coll):
        say("FAIL", f"{bid}: collector {blk.get('collector')!r} must be a file inside the block folder")
    elif not os.access(coll, os.X_OK):
        say("FAIL", f"{bid}: collector {blk['collector']} is not executable")
    sp = os.path.join(d, str(blk.get("schema", "")))
    try:
        sch = json.load(open(sp))
        if sch.get("type") != "object" or "items" not in (sch.get("required") or []):
            say("FAIL", f"{bid}: schema must be an object schema requiring items")
    except (OSError, ValueError, AttributeError) as e:
        say("FAIL", f"{bid}: schema {blk.get('schema')!r} unreadable: {e}")
    if not isinstance(blk.get("params", {}), dict):
        say("FAIL", f"{bid}: params must be a table")
    if nf == 0:
        say("OK", f"{bid}: fields, schema, timeout {to} s, collector {blk.get('collector')}")
    texts = []
    for root, dirs, files in os.walk(d):
        dirs[:] = [x for x in dirs if x != "__pycache__"]
        for f in files:
            if f.endswith((".pyc", ".pyo")) or f == ".DS_Store":
                continue
            fp = os.path.join(root, f)
            try:
                texts.append(open(fp, encoding="utf-8").read())
            except (OSError, UnicodeDecodeError):
                say("FAIL", f"{bid}: {os.path.relpath(fp, d)} is not UTF-8 text")
    body = "\n".join(texts)
    ok, why = privacy_scan(body, f"block {bid}")
    say("OK" if ok else "FAIL", f"{bid}: privacy scan: {why}")
    hits = [l for l in owner_literals() if re.search(r"(?<![A-Za-z0-9])" + re.escape(l) + r"(?![A-Za-z0-9])", body,
                                                     re.I)]
    if hits:
        say("FAIL", f"{bid}: {len(hits)} owner literal(s) or owner script name(s) in the block (R-053)")
    else:
        say("OK", f"{bid}: no owner literal, no owner script name")
    return out, nf


def cmd_contract(a):
    if len(a) != 1 or not os.path.isdir(a[0]):
        print("usage: brief-compose.py contract blocks/<id>", file=sys.stderr); sys.exit(64)
    lines, nf = contract(a[0])
    print("\n".join(lines))
    print(f"contract {os.path.basename(os.path.realpath(a[0]))}: {nf} FAIL")
    sys.exit(1 if nf else 0)


def cmd_check(a):
    nf = 0
    try:
        cfg, used = load_config()
        print("OK    config parses: " + ", ".join(os.path.relpath(u, HOME) if u.startswith(HOME) else u for u in used))
    except (Exception, SystemExit) as e:
        print(f"FAIL  config: {e}"); sys.exit(1)
    try:
        hooks = module_hooks()
    except (Exception, SystemExit) as e:
        print(f"FAIL  module.toml: {e}"); sys.exit(1)
    for slot, sc in cfg.items():
        if not isinstance(sc, dict):
            continue
        ids = sc.get("blocks") or []
        bad = []
        for bid in ids:
            try:
                kind, spec, _ = resolve(bid, hooks)
                if kind == "block" and slot not in (spec.get("slots") or []):
                    bad.append(f"{bid}: not declared for slot {slot}")
            except (Exception, SystemExit) as e:
                bad.append(str(e))
        for b in bad:
            print(f"FAIL  {slot}: {b}"); nf += 1
        for pid in (sc.get("params") or {}):
            if pid not in ids:
                print(f"FAIL  {slot}: params for {pid}, which the slot does not list"); nf += 1
        if not bad:
            print(f"OK    {slot}: {len(ids)} block ids resolve")
    print(f"brief-compose check: {nf} FAIL")
    sys.exit(1 if nf else 0)


def main():
    a = sys.argv[1:]
    if not a or a[0] in ("-h", "--help"):
        print(__doc__); sys.exit(0 if a else 64)
    cmd = {"compose": cmd_compose, "shadow-diff": cmd_shadow_diff, "contract": cmd_contract, "check": cmd_check}.get(a[0])
    if not cmd:
        print(__doc__, file=sys.stderr); sys.exit(64)
    cmd(a[1:])


if __name__ == "__main__":
    main()
