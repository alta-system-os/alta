#!/usr/bin/env -S /opt/homebrew/bin/python3 -I
"""decision-cache.py lookup <id|text> | due [--within N] | check [--offline]

Decision cache (design: architect/plans/2026-11-24-decision-cache.md). A decision such as "which model or voice
does stage X use" is a cache entry with a TTL in decisions/registry.toml. Before asking {{OWNER_NAME}} any choice, run
`lookup`: a cached entry is used and never asked again.

  lookup <id|text>     HIT <id> <choice> (valid), EXPIRED <id> <choice> (past expires_at: keep using it until the
                       renewal is decided), or MISS <query> (exit 1). Text matches id, scope, question and watch_tags
                       (every word must match).
  due [--within N]     DUE / EXPIRED lines for entries expiring within N days (default 7), else "OK nothing due".
                       The 08:30 decision recap calls `due --within 7`.
  check [--offline]    read-only: registry parses, [budget], required fields, expires_at = decided_at + ttl_days,
                       pointers resolve, pointer value matches the choice (drift = WARN), constraints exist in
                       architect/rules-registry.md, evidence paths exist. --offline skips `cmd` pointers.
                       Prints OK / WARN / FAIL lines; exit 1 on any FAIL. No registry yet (fresh owner) = 0 entries, OK.

Common options: --registry PATH (or $DECISION_CACHE_REGISTRY), --rules PATH, --today YYYY-MM-DD (tests). Defaults:
decisions/registry.toml and architect/rules-registry.md in the owner OS repo (lib/alta_owner.py: ALTA_OS_REPO, then
~/.config/alta/system.toml os_repo, then this checkout outside an Engine checkout).
Pointer forms: {file, key, expect?, status?, note?} (file .yaml/.yml/.json/.toml, dotted key) or
{cmd, expect?, note?} (local read-only command, first stdout line). `expect` is the value the pointer must hold when
it is written differently from `choice` (e.g. "claude" in library-llm.yaml). status = "planned" means the
choice is not wired yet: a missing file/key or a different value is a WARN (drift), never a FAIL.
Never writes, uploads or sends anything."""
import datetime as dt
import json
import os
import re
import shlex
import subprocess
import sys

try:
    import tomllib
except ImportError:  # Python < 3.11
    sys.exit("FAIL decision-cache: needs Python >= 3.11 (tomllib); run with /opt/homebrew/bin/python3")

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))), "lib"))
import alta_owner  # noqa: E402  owner OS repo: env, then ~/.config/alta/system.toml, then this checkout
# decisions/registry.toml and architect/rules-registry.md are owner data: in an Engine checkout they live in the owner
# OS repo (system.toml os_repo), never next to this script.
REPO = alta_owner.os_repo(alta_owner.code_root(__file__))
HOME = os.path.expanduser("~")
REQUIRED = ["id", "scope", "question", "choice", "fallback", "pointers", "criteria", "constraints", "watch_tags",
            "evidence", "decided_at", "decided_by", "ttl_days", "expires_at", "owner", "review_status",
            "budget_usd", "candidates", "history"]
LISTS = ["pointers", "criteria", "constraints", "watch_tags", "evidence", "candidates", "history"]
SCOPE_KEYS = ["agent", "module", "stage"]
STATUSES = {"cached", "report-sent", "test-approved", "testing", "renewed", "switched", "invalidated"}
CANDIDATE_KEYS = ["model", "source", "date", "why"]
ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


# ---------------------------------------------------------------- args / load
def opt(args, name, default=None):
    if name in args:
        i = args.index(name)
        if i + 1 >= len(args):
            sys.exit(f"FAIL decision-cache: {name} needs a value")
        val = args[i + 1]
        del args[i:i + 2]
        return val
    return default


def flag(args, name):
    if name in args:
        args.remove(name)
        return True
    return False


def expand(p):
    return os.path.expanduser(os.path.expandvars(str(p)))


def load_registry(path):
    with open(path, "rb") as f:
        return tomllib.load(f)


def as_date(v):
    """TOML date or ISO string -> date; None when invalid."""
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    if isinstance(v, str):
        try:
            return dt.date.fromisoformat(v)
        except ValueError:
            return None
    return None


def entries_of(reg):
    out = reg.get("decision", [])
    return out if isinstance(out, list) else []


# ---------------------------------------------------------------- lookup / due
def entry_state(e, today):
    exp = as_date(e.get("expires_at"))
    if exp is None:
        return "INVALID", None
    return ("EXPIRED" if exp < today else "HIT"), (exp - today).days


def describe(e):
    sc = e.get("scope") or {}
    return (f"  scope: agent={sc.get('agent')} module={sc.get('module')} stage={sc.get('stage')}\n"
            f"  question: {e.get('question')}\n"
            f"  fallback: {e.get('fallback')}\n"
            f"  decided: {e.get('decided_at')} by {e.get('decided_by')} · expires {e.get('expires_at')}"
            f" · status {e.get('review_status')} · owner {e.get('owner')}")


def haystack(e):
    sc = e.get("scope") or {}
    parts = [e.get("id", ""), e.get("question", ""), str(e.get("choice", ""))]
    parts += [str(sc.get(k, "")) for k in SCOPE_KEYS]
    parts += [str(t) for t in e.get("watch_tags") or []]
    return " ".join(parts).lower()


def cmd_lookup(reg, query, today, as_json):
    ents = entries_of(reg)
    exact = [e for e in ents if e.get("id") == query]
    if exact:
        hits = exact
    else:
        words = [w for w in re.split(r"[\s/,+]+", query.lower()) if w]
        hits = [e for e in ents if words and all(w in haystack(e) for w in words)]
    if not hits:
        print(f"MISS {query}")
        return 1
    if as_json:
        out = []
        for e in hits:
            st, days = entry_state(e, today)
            out.append({"state": st, "days_left": days, **{k: e.get(k) for k in REQUIRED if k not in ("candidates", "history")}})
        print(json.dumps(out, default=str, ensure_ascii=False, indent=1))
        return 0
    for e in hits:
        st, days = entry_state(e, today)
        if st == "INVALID":
            print(f"FAIL {e.get('id')}: expires_at is not a date, run `decision-cache.py check`")
            continue
        note = (f"(valid {days} more days, do not ask)" if st == "HIT"
                else f"(expired {-days} days ago: keep using it until the renewal is decided, do not ask)")
        print(f"{st} {e.get('id')} {e.get('choice')} {note}")
        print(describe(e))
    return 0


def cmd_due(reg, within, today):
    rows = []
    for e in entries_of(reg):
        st, days = entry_state(e, today)
        if st == "INVALID":
            rows.append((-10 ** 6, f"FAIL {e.get('id')}: expires_at is not a date"))
        elif days <= within:
            tag = "EXPIRED" if days < 0 else "DUE"
            when = f"{-days} days ago" if days < 0 else ("today" if days == 0 else f"in {days} days")
            rows.append((days, f"{tag} {e.get('id')} expires {e.get('expires_at')} ({when}) · current: {e.get('choice')}"
                               f" · status {e.get('review_status')} · owner {e.get('owner')}"
                               f" · candidates {len(e.get('candidates') or [])} · budget {e.get('budget_usd')} USD"))
    if not rows:
        print(f"OK nothing due within {within} days ({len(entries_of(reg))} entries)")
        return 0
    for _, line in sorted(rows):
        print(line)
    return 0


# ---------------------------------------------------------------- pointer resolution
def _scalar(s):
    s = s.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'":
        return s[1:-1]
    return s


def _strip_comment(line):
    out, q = [], None
    for i, c in enumerate(line):
        if q:
            if c == q:
                q = None
        elif c in "\"'":
            q = c
        elif c == "#" and (i == 0 or line[i - 1] in " \t"):
            break
        out.append(c)
    return "".join(out).rstrip()


def _flow_map(s):
    """{a: b, c: {d: e}} -> dict of strings (enough for config pointers)."""
    s = s.strip()
    if not (s.startswith("{") and s.endswith("}")):
        return None
    body, out, depth, cur, parts = s[1:-1], {}, 0, "", []
    for c in body:
        if c in "{[":
            depth += 1
        elif c in "}]":
            depth -= 1
        if c == "," and depth == 0:
            parts.append(cur); cur = ""
        else:
            cur += c
    if cur.strip():
        parts.append(cur)
    for p in parts:
        if ":" not in p:
            return None
        k, v = p.split(":", 1)
        v = v.strip()
        out[_scalar(k)] = _flow_map(v) if v.startswith("{") else _scalar(v)
    return out


def yaml_subset(text):
    """Block mappings with scalar or flow-map values, nested by indentation. Lists are kept as raw strings."""
    root, stack = {}, [(-1, None)]
    stack[0] = (-1, root)
    for raw in text.splitlines():
        line = _strip_comment(raw)
        if not line.strip() or line.lstrip().startswith("- "):
            continue
        indent = len(line) - len(line.lstrip(" "))
        m = re.match(r"^\s*([^:]+?)\s*:(?:\s+(.*))?$", line)
        if not m:
            continue
        key, val = _scalar(m.group(1)), (m.group(2) or "").strip()
        while stack and stack[-1][0] >= indent:
            stack.pop()
        parent = stack[-1][1]
        if not val:
            parent[key] = {}
            stack.append((indent, parent[key]))
        else:
            fm = _flow_map(val) if val.startswith("{") else None
            parent[key] = fm if fm is not None else _scalar(val)
    return root


def read_config(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".json":
        with open(path) as f:
            return json.load(f)
    if ext == ".toml":
        with open(path, "rb") as f:
            return tomllib.load(f)
    if ext in (".yaml", ".yml"):
        with open(path) as f:
            return yaml_subset(f.read())
    raise ValueError(f"unsupported pointer file type {ext or '(none)'}")


def dig(data, key):
    cur = data
    for part in str(key).split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            raise KeyError(key)
    return cur


def resolve_pointer(p, offline):
    """-> (state, value, where); state in ok | skip | nofile | nokey | error."""
    if "cmd" in p:
        where = f"cmd `{p['cmd']}`"
        if offline:
            return "skip", None, where
        try:
            r = subprocess.run(shlex.split(expand(p["cmd"])), capture_output=True, text=True, timeout=15)
        except (OSError, subprocess.TimeoutExpired) as ex:
            return "error", str(ex), where
        line = (r.stdout.strip().splitlines() or [""])[0].strip()
        if r.returncode or not line:
            return "error", f"exit {r.returncode}: {(r.stderr or r.stdout).strip()[-200:]}", where
        return "ok", line, where
    path = expand(p.get("file", ""))
    where = f"{p.get('file')} :: {p.get('key')}"
    if not os.path.isfile(path):
        return "nofile", None, where
    try:
        return "ok", dig(read_config(path), p.get("key", "")), where
    except KeyError:
        return "nokey", None, where
    except Exception as ex:  # parse errors
        return "error", f"{type(ex).__name__}: {ex}", where


# ---------------------------------------------------------------- check
def rule_ids(path):
    try:
        with open(path) as f:
            return set(re.findall(r"^#+\s*(R-\d{3})\b", f.read(), flags=re.M))
    except OSError:
        return None


def cmd_check(reg_path, rules_path, today, offline):
    res = {"OK": 0, "WARN": 0, "FAIL": 0}

    def say(level, msg):
        res[level] += 1
        print(f"{level} {msg}")

    try:
        reg = load_registry(reg_path)
    except FileNotFoundError:
        # A fresh owner has cached nothing yet: no registry is an empty cache, not a broken one.
        print(f"OK decision-cache check: no registry yet at {reg_path}: 0 entries, 0 FAIL, 0 WARN"
              f"{' (offline)' if offline else ''}")
        return 0
    except tomllib.TOMLDecodeError as ex:
        print(f"FAIL decision-cache: registry does not parse ({reg_path}): {ex}")
        return 1
    say("OK", f"registry parses: {reg_path}")

    b = reg.get("budget")
    per_test = None
    if not isinstance(b, dict):
        say("FAIL", "[budget] section missing (per_test_usd, per_month_usd)")
    else:
        bad = [k for k in ("per_test_usd", "per_month_usd") if not isinstance(b.get(k), (int, float)) or b.get(k) <= 0]
        if bad:
            say("FAIL", f"[budget] needs positive numbers: {', '.join(bad)}")
        else:
            per_test = b["per_test_usd"]
            say("OK", f"budget {b['per_test_usd']} USD per test, {b['per_month_usd']} USD per month")

    rules = rule_ids(rules_path)
    if rules is None:
        say("FAIL", f"rules registry not readable: {rules_path}")
        rules = set()

    ents = reg.get("decision", [])
    if not isinstance(ents, list) or not ents:
        say("WARN", "no [[decision]] entries")
        ents = []
    seen = set()
    for i, e in enumerate(ents):
        eid = e.get("id") or f"<entry {i + 1}>"
        fails0, warns0 = res["FAIL"], res["WARN"]
        missing = [k for k in REQUIRED if k not in e]
        if missing:
            say("FAIL", f"{eid}: missing fields {', '.join(missing)}")
        if "id" in e and not ID_RE.match(str(e["id"])):
            say("FAIL", f"{eid}: id must be kebab-case")
        if eid in seen:
            say("FAIL", f"{eid}: duplicate id")
        seen.add(eid)
        for k in LISTS:
            if k in e and not isinstance(e[k], list):
                say("FAIL", f"{eid}: {k} must be a list")
        sc = e.get("scope")
        if "scope" in e:
            if not isinstance(sc, dict) or [k for k in SCOPE_KEYS if not sc.get(k)]:
                say("FAIL", f"{eid}: scope needs agent, module and stage")
        for k in ("question", "choice", "fallback", "decided_by", "owner"):
            if k in e and not str(e[k]).strip():
                say("FAIL", f"{eid}: {k} is empty")
        if "review_status" in e and e["review_status"] not in STATUSES:
            say("FAIL", f"{eid}: review_status {e['review_status']!r} not in {sorted(STATUSES)}")
        if "budget_usd" in e:
            if not isinstance(e["budget_usd"], (int, float)) or e["budget_usd"] < 0:
                say("FAIL", f"{eid}: budget_usd must be a number >= 0")
            elif per_test is not None and e["budget_usd"] > per_test:
                say("WARN", f"{eid}: budget_usd {e['budget_usd']} above the per-test cap {per_test}")

        # dates and TTL
        dec, exp, ttl = as_date(e.get("decided_at")), as_date(e.get("expires_at")), e.get("ttl_days")
        if "decided_at" in e and dec is None:
            say("FAIL", f"{eid}: decided_at {e.get('decided_at')!r} is not a date (YYYY-MM-DD)")
        if "expires_at" in e and exp is None:
            say("FAIL", f"{eid}: expires_at {e.get('expires_at')!r} is not a date (YYYY-MM-DD)")
        if "ttl_days" in e and (not isinstance(ttl, int) or isinstance(ttl, bool) or ttl <= 0):
            say("FAIL", f"{eid}: ttl_days must be a positive integer")
            ttl = None
        if dec and exp and isinstance(ttl, int):
            if dec + dt.timedelta(days=ttl) != exp:
                say("FAIL", f"{eid}: expires_at {exp} != decided_at {dec} + {ttl} days ({dec + dt.timedelta(days=ttl)})")
        if dec and dec > today:
            say("WARN", f"{eid}: decided_at {dec} is in the future")
        if exp:
            left = (exp - today).days
            if left < 0:
                say("WARN", f"{eid}: expired {exp} ({-left} days ago), renewal overdue (current choice stays in use)")
            elif left <= 7:
                say("OK", f"{eid}: due in {left} days ({exp}), renewal report goes into the 08:30 recap")

        # constraints
        for r in e.get("constraints") or []:
            if r not in rules:
                say("FAIL", f"{eid}: constraint {r} not found in {os.path.basename(rules_path)}")

        # evidence (local paths only)
        for ev in e.get("evidence") or []:
            s = str(ev)
            if s.startswith(("~", "/", "$HOME")) and not os.path.exists(expand(s.split("#")[0])):
                say("WARN", f"{eid}: evidence path missing: {s}")

        # candidates / history shape
        for c in e.get("candidates") or []:
            if not isinstance(c, dict) or [k for k in CANDIDATE_KEYS if k not in c]:
                say("WARN", f"{eid}: candidate needs {', '.join(CANDIDATE_KEYS)}: {c!r}"[:300])
        for h in e.get("history") or []:
            if not isinstance(h, dict) or "choice" not in h or "date" not in h:
                say("WARN", f"{eid}: history item needs choice and date: {h!r}"[:300])

        # pointers
        ptrs = e.get("pointers") if isinstance(e.get("pointers"), list) else []
        if "pointers" in e and not ptrs:
            say("WARN", f"{eid}: no pointers, the choice is not tied to any config")
        for p in ptrs:
            if not isinstance(p, dict) or not (("file" in p and "key" in p) or "cmd" in p):
                say("FAIL", f"{eid}: pointer needs file+key or cmd: {p!r}")
                continue
            planned = p.get("status") == "planned"
            want = str(p.get("expect", e.get("choice")))
            state, val, where = resolve_pointer(p, offline)
            note = f" ({p['note']})" if p.get("note") else ""
            if state == "skip":
                say("OK", f"{eid}: {where} skipped (--offline)")
            elif state == "ok":
                got = val if isinstance(val, str) else json.dumps(val, default=str)
                if got == want:
                    say("OK", f"{eid}: {where} = {want}")
                else:
                    say("WARN", f"{eid}: drift at {where}: {got!r}, expected {want!r}{note}")
            elif planned:
                say("WARN", f"{eid}: drift, planned pointer not wired yet: {where} ({state}){note}")
            elif state == "nofile":
                say("FAIL", f"{eid}: pointer file missing: {where}")
            elif state == "nokey":
                say("FAIL", f"{eid}: pointer key not found: {where}")
            else:
                say("FAIL", f"{eid}: pointer unreadable: {where}: {val}")
        if res["FAIL"] == fails0 and res["WARN"] == warns0:
            say("OK", f"{eid}: {e.get('choice')} valid until {e.get('expires_at')}")

    level = "FAIL" if res["FAIL"] else ("WARN" if res["WARN"] else "OK")
    print(f"{level} decision-cache check: {len(ents)} entries, {res['FAIL']} FAIL, {res['WARN']} WARN"
          f"{' (offline)' if offline else ''}")
    return 1 if res["FAIL"] else 0


# ---------------------------------------------------------------- main
def main(argv):
    args = list(argv)
    if not args or args[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    reg_path = expand(opt(args, "--registry", os.environ.get("DECISION_CACHE_REGISTRY")
                          or os.path.join(REPO, "decisions", "registry.toml")))
    rules_path = expand(opt(args, "--rules", alta_owner.records_path(REPO, "rules-registry.md")))
    t = opt(args, "--today")
    today = as_date(t) if t else dt.date.today()
    if today is None:
        sys.exit(f"FAIL decision-cache: --today {t!r} is not YYYY-MM-DD")
    cmd, rest = args[0], args[1:]
    if cmd == "check":
        offline = flag(rest, "--offline")
        if rest:
            sys.exit(f"FAIL decision-cache: unknown arguments {rest}")
        return cmd_check(reg_path, rules_path, today, offline)
    try:
        reg = load_registry(reg_path)
    except FileNotFoundError:
        reg = {}   # no registry yet: every lookup is a MISS, nothing is due
    except (OSError, tomllib.TOMLDecodeError) as ex:
        print(f"FAIL decision-cache: cannot read registry {reg_path}: {ex}")
        return 1
    if cmd == "lookup":
        as_json = flag(rest, "--json")
        if not rest:
            sys.exit("usage: decision-cache.py lookup <id|text> [--json]")
        return cmd_lookup(reg, " ".join(rest), today, as_json)
    if cmd == "due":
        w = opt(rest, "--within", "7")
        if rest or not str(w).lstrip("-").isdigit():
            sys.exit("usage: decision-cache.py due [--within N]")
        return cmd_due(reg, int(w), today)
    sys.exit(f"FAIL decision-cache: unknown command {cmd!r} (lookup | due | check)")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
