#!/usr/bin/env python3
"""people-digest.py - "people upkeep" collector (WhatsApp read-only + optional social cache).

Reads the local wacli store in READ-ONLY mode (WACLI_READONLY=1 + --read-only),
finds the last N hours of signals from people in the watch list (life events,
launches, travel, asks for help, hard moments, unanswered messages), tracks the
last time the owner messaged each person, and writes a private daily digest:

    ~/alta_system/data_collection/network/YYYY/YYYY-MM-DD.md

The digest starts with a "## Brief" block (max 5 person lines + 3 suggested
people to message today) that the morning briefing copies, then "## Détail".
Never sends, reacts or marks anything read. Idempotent: rerunning the same day
overwrites the same file. Python 3.9+, stdlib only, safe under `python3 -I`.

Config (optional): ~/.config/alta/people-digest.json, or the file named by PEOPLE_DIGEST_CONFIG. JSON, every
key optional, `~` expanded:
    {"watchlist": "~/.openclaw/workspace/memory/network-watchlist.md",
     "rejected":  "~/.openclaw/workspace/memory/network-watchlist-rejected.md",
     "out_root":  "~/alta_system/data_collection/network",
     "dear_names": {"file": "<markdown file>", "section": "<## heading text>", "item": "1."}}
dear_names (off when absent): close people named in one list item of the owner's own notes; the item line
starting with `item` under the `## section` heading, names after its last colon, separated by commas or
"et"/"and". They become watch-list candidates (source "dear_list").

Social sources (v2, optional): a separate browser automation reads Instagram,
X and Facebook through the owner's own Chrome session and stores what it saw
in a daily cache (data_collection/network/social/YYYY/YYYY-MM-DD.json) through
the --social-* helpers below. `--social` merges that cache into the digest; a
missing or failed cache only adds a status line, it never fails the run.

Usage:
  people-digest.py [--date YYYY-MM-DD] [--hours 48] [--social] [--print-brief] [--quiet]
  people-digest.py --social-targets                     # JSON: handles per network + stories flag
  people-digest.py --social-add NETWORK HANDLE [--test] < items.json   # [{t,url,text,kind}]
  people-digest.py --social-birthdays NETWORK < names.json             # ["Name", ...]
  people-digest.py --social-status NETWORK STATUS [--note TEXT]        # ok|logged_out|unavailable|skipped
"""
import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
from pathlib import Path

HOME = Path.home()
CONFIG_PATH = Path(os.environ.get("PEOPLE_DIGEST_CONFIG") or HOME / ".config/alta/people-digest.json")


def load_config():
    """Optional JSON config (see the module docstring). A missing file = defaults; a broken one = exit 2."""
    if not CONFIG_PATH.exists():
        return {}
    try:
        c = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except ValueError as e:
        sys.exit("PEOPLE_DIGEST_ERROR config %s is not valid JSON: %s" % (CONFIG_PATH, e))
    if not isinstance(c, dict):
        sys.exit("PEOPLE_DIGEST_ERROR config %s must be a JSON object" % CONFIG_PATH)
    return c


CONFIG = load_config()


def cfg_path(key, default):
    v = CONFIG.get(key)
    return Path(os.path.expanduser(v)) if isinstance(v, str) and v.strip() else default


WATCHLIST = cfg_path("watchlist", HOME / ".openclaw/workspace/memory/network-watchlist.md")
OUT_ROOT = cfg_path("out_root", HOME / "alta_system/data_collection/network")
STATE = OUT_ROOT / ".state/last-contact.json"
SOCIAL_ROOT = OUT_ROOT / "social"
NETWORKS = ("instagram", "x", "facebook")
NET_LABEL = {"instagram": "Instagram", "x": "X", "facebook": "Facebook"}
WACLI = os.environ.get("WACLI_BIN") or str(HOME / ".local/bin/wacli")

AUTO_TOP = 12          # auto watch list size when the file has no rows
MIN_WATCH = 5          # below this many listed people, auto contacts top the list up
AUTO_DAYS = 60         # activity window used to pick auto contacts
RECENT_SKIP_DAYS = 3   # do not suggest someone messaged in the last N days
MAX_BRIEF_LINES = 5
EXCERPT = 110

# (tag, French label, regex). Order = priority in the brief.
SIGNALS = [
    ("dur", "moment difficile", r"\b(malade|hospital|h[oô]pital|d[ée]c[eè]s|décédé|passed away|funeral|enterrement|obs[eè]ques|condol|rupture|breakup|burn.?out|surgery|op[ée]ration|accident|sick|lost (my|her|his)|deuil)\b"),
    ("vie", "événement de vie", r"\b(birthday|anniv(ersaire)?|wedding|mariage|marié|married|engaged|fian[cç]|baby|b[ée]b[ée]|enceinte|pregnant|naissance|born|new job|nouveau (job|poste|travail)|promotion|promu|graduat|diplôm|d[ée]m[ée]nag|moved to|new (house|home|place)|nouvel? (appart|maison))\b"),
    ("lancement", "lancement", r"\b(launch(ed|ing)?|lanc[ée]e?s?|lancement|just (shipped|released|published)|is live|now live|en ligne|released|sortie de|new (product|project|business|venture|startup|company|book|album|website|app)|nouveau (projet|produit|site|livre|album)|nouvelle (bo[iî]te|entreprise|appli)|opening|ouverture|kickstarter|product ?hunt|fundrais|lev[ée]e de fonds|raised)\b"),
    ("aide", "demande d'aide", r"(\b(need (help|advice|a hand)|besoin d'(aide|un coup de main|un conseil)|looking for|je cherche|on cherche|any(one)? (know|recommend)|quelqu'un (conna[iî]t|aurait)|recommend(ation)?s?|un conseil|can you help|tu peux m'aider|help me|intro to|introduc)\b)"),
    ("voyage", "voyage", r"\b(flight|vol pour|airport|a[ée]roport|landing|landed|atterri|travel(l?ing)?|voyage|trip to|en route|on my way to|arrive (à|a|in|on)|arriving|back in|de retour|visa|road ?trip|vacances|holiday|retreat)\b"),
]
SIGNAL_RE = [(t, l, re.compile(r, re.I)) for t, l, r in SIGNALS]


def wacli(*args):
    env = dict(os.environ, WACLI_READONLY="1")
    cmd = [WACLI, "--read-only", "--json", *args]
    p = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=120, cwd="/tmp")
    if p.returncode != 0:
        raise RuntimeError("wacli %s failed: %s" % (args[:2], p.stderr.strip()[:200]))
    d = json.loads(p.stdout or "{}")
    if not d.get("success"):
        raise RuntimeError("wacli %s error: %s" % (args[:2], d.get("error")))
    return d.get("data")


def list_messages(*filters):
    out, cursor = [], None
    for _ in range(50):
        args = ["messages", "list", "--limit", "20000", *filters]
        if cursor:
            args += ["--cursor", cursor]
        data = wacli(*args) or {}
        out += data.get("messages") or []
        page = data.get("page") or {}
        cursor = page.get("next_cursor")
        if not page.get("has_more") or not cursor:
            break
    return out


def ts(s):
    s = (s or "").replace("Z", "+00:00")
    m = re.match(r"(.*T\d\d:\d\d:\d\d)(\.\d+)?(.*)", s)
    if m:
        s = m.group(1) + (m.group(3) or "")
    try:
        t = dt.datetime.fromisoformat(s)
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def digits(s):
    return re.sub(r"\D", "", s or "")


def norm(s):
    return re.sub(r"\s+", " ", (s or "").casefold()).strip()


def parse_watchlist():
    """Rows of the markdown table: | name | relation | channels | why |."""
    rows = []
    if not WATCHLIST.exists():
        return rows
    for line in WATCHLIST.read_text(encoding="utf-8").splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 4 or not cells[0] or set(cells[0]) <= set("-: "):
            continue
        if cells[0].lower() in ("name", "nom"):
            continue
        phones = [digits(m) for m in re.findall(r"(?:whatsapp|wa)\s*:\s*(\+?[\d ]{6,})", cells[2], re.I)]
        rows.append({"name": cells[0], "relation": cells[1], "channels": cells[2],
                     "why": cells[3], "phones": [p for p in phones if p], "auto": False,
                     "social": parse_social(cells[2])})
    return rows


def parse_social(channels):
    """instagram:@h / ig:@h, x:@h / twitter:@h, facebook:<id, vanity or profile URL> / fb:..."""
    out = {n: [] for n in NETWORKS}
    alias = {"ig": "instagram", "instagram": "instagram", "x": "x", "twitter": "x",
             "fb": "facebook", "facebook": "facebook"}
    for part in re.split(r"[,;]", channels or ""):
        m = re.match(r"\s*([a-z]+)\s*:\s*(\S+)\s*$", part, re.I)
        if not m or m.group(1).lower() not in alias:
            continue
        net, h = alias[m.group(1).lower()], m.group(2)
        h = re.sub(r"^https?://(www\.|m\.)?(instagram|x|twitter|facebook)\.com/", "", h, flags=re.I)
        h = h.strip("/").lstrip("@")
        if h and re.fullmatch(r"[\w.\-]+(\?id=\d+)?", h) or re.fullmatch(r"profile\.php\?id=\d+", h or ""):
            out[net].append(h)
    return out


def watchlist_flag(name, default=False):
    """Config line in the watch list header, e.g. `instagram_stories: on`."""
    if WATCHLIST.exists():
        m = re.search(r"^\s*-?\s*`?%s`?\s*:\s*`?(on|off|yes|no|true|false)" % re.escape(name),
                      WATCHLIST.read_text(encoding="utf-8"), re.I | re.M)
        if m:
            return m.group(1).lower() in ("on", "yes", "true")
    return default


def watchlist_value(name):
    """Config line in the watch list header, e.g. `x_account: myhandle`."""
    if WATCHLIST.exists():
        m = re.search(r"^\s*-?\s*`?%s`?\s*:\s*`?([^`\n]*)`?\s*$" % re.escape(name),
                      WATCHLIST.read_text(encoding="utf-8"), re.I | re.M)
        if m:
            return re.sub(r"\s*\(.*$", "", m.group(1)).strip()
    return ""


# ---------------- social cache (written by the browser automation) ----------------

def social_path(day, test=False):
    base = SOCIAL_ROOT / "_test" if test else SOCIAL_ROOT
    return base / ("%04d" % day.year) / ("%s.json" % day.isoformat())


def social_load(day, test=False):
    try:
        d = json.loads(social_path(day, test).read_text(encoding="utf-8"))
        if isinstance(d, dict):
            d.setdefault("networks", {}); d.setdefault("items", []); d.setdefault("birthdays", [])
            return d
    except Exception:
        pass
    return {"date": day.isoformat(), "networks": {}, "items": [], "birthdays": []}


def social_save(day, d, test=False):
    p = social_path(day, test)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)
    os.chmod(p, 0o600)
    return p


def read_stdin_json():
    raw = sys.stdin.read().strip()
    d = json.loads(raw or "[]")
    if isinstance(d, dict):  # browser tool envelope {"result": [...]}
        d = d.get("result", d.get("items", []))
    if not isinstance(d, list):
        raise ValueError("expected a JSON array")
    return d


# ---------------- watch-list candidates (built from the brief, no manual entry) ----------------

REJECTED = cfg_path("rejected", HOME / ".openclaw/workspace/memory/network-watchlist-rejected.md")
DEAR = CONFIG.get("dear_names") if isinstance(CONFIG.get("dear_names"), dict) else {}
CAND_DIR = OUT_ROOT / ".state/candidates"
SUGGESTED = OUT_ROOT / ".state/suggested.json"
COOLDOWN_DAYS = 7


def following_path(net, test=False):
    return SOCIAL_ROOT / ("_test" if test else "") / ("following-%s.json" % net)


def following_due(net, days=7):
    try:
        u = ts(json.loads(following_path(net).read_text())["updated"])
        return (dt.datetime.now(dt.timezone.utc) - u).days >= days
    except Exception:
        return True


def load_following():
    out = {}
    for n in ("instagram", "x"):
        try:
            out[n] = json.loads(following_path(n).read_text())["accounts"]
        except Exception:
            out[n] = []
    return out


def fold(s):
    import unicodedata
    s = unicodedata.normalize("NFKD", s or "")
    return norm("".join(c for c in s if not unicodedata.combining(c)))


def name_certainty(cand, other):
    """'sure' when full names agree, 'maybe' on a partial token match, '' otherwise."""
    a = re.findall(r"\w+", fold(cand))
    b = re.findall(r"\w+", fold(other))
    if not a or not b:
        return ""
    if len(a) >= 2 and len(b) >= 2 and set(a) == set(b):  # a lone first name is never "sure"
        return "sure"
    if (len(a) >= 2 and set(a) <= set(b)) or (len(b) >= 2 and set(b) <= set(a)) or a[0] == b[0]:
        return "maybe"
    return ""


def parse_dear():
    """Names of the configured dear_names list item (config `dear_names`; none when not configured)."""
    f, section, item = DEAR.get("file"), DEAR.get("section"), DEAR.get("item") or "1."
    if not (isinstance(f, str) and f.strip() and isinstance(section, str) and section.strip()):
        return []
    try:
        t = Path(os.path.expanduser(f)).read_text(encoding="utf-8")
    except Exception:
        return []
    sec = re.search(r"^## %s\s*$(.*?)(?=^## |\Z)" % re.escape(section.strip()), t, re.M | re.S)
    if not sec:
        return []
    line = next((l for l in sec.group(1).splitlines() if l.strip().startswith(str(item))), "")
    if ":" not in line:
        return []
    names = []
    for part in re.split(r",|\bet\b|\band\b", line.rsplit(":", 1)[1]):
        p = re.sub(r"[*_`.()\[\]]", "", part).strip()
        if p and 1 <= len(p.split()) <= 3 and p[0].isupper():
            names.append(p)
    return list(dict.fromkeys(names))


def read_names_table(path):
    out = []
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            c = [x.strip() for x in line.strip().strip("|").split("|")]
            if line.strip().startswith("|") and c and c[0] and not set(c[0]) <= set("-: ") \
                    and c[0].lower() not in ("name", "nom"):
                out.append(c[0])
    return out


def suggest_candidates(n, day, now, chat_name, dm_jids, activity90, state, watch, social_days=60):
    rejected = read_names_table(REJECTED)
    try:
        suggested = json.loads(SUGGESTED.read_text())
    except Exception:
        suggested = {}
    following = load_following()
    birthdays = []
    for k in range(social_days):
        try:
            birthdays += [dict(b, days_ago=k) for b in social_load(day - dt.timedelta(days=k))["birthdays"]]
        except Exception:
            pass

    counts = {}
    for m in activity90:
        j = m.get("ChatJID", "")
        if j in dm_jids and chat_name.get(j) and not m.get("ReactionToID"):
            c = counts.setdefault(j, [0, 0])
            c[1 if m.get("FromMe") else 0] += 1
    two_way = {j for j, c in counts.items() if c[0] and c[1]}

    cands = {}

    def get(name, jid=None):
        key = jid or ("name:" + fold(name))
        return cands.setdefault(key, {"name": name, "jid": jid, "score": 0.0, "sources": set(),
                                      "relation": "", "wa_unsure": False,
                                      "handles": {"instagram": None, "x": None, "facebook": None}})

    for j in two_way:
        c = get(chat_name[j], j)
        c["score"] += 10 + min(sum(counts[j]), 300) / 10.0
        c["sources"].add("whatsapp_2way")
        lo = state.get(j, {}).get("last_out")
        if lo:
            d = (now - ts(lo)).days
            if d <= 60:
                c["score"] += max(0.0, 20 - d / 3.0)
                c["sources"].add("recent_outgoing")

    def best_jid(name):
        hits = [j for j in dm_jids if chat_name.get(j) and (name_match(name, chat_name[j])
                                                           or name_certainty(name, chat_name[j]) == "sure")]
        hits.sort(key=lambda j: (-sum(counts.get(j, [0, 0])), j))
        return (hits[0] if hits else None), len(hits) > 1

    for nm in parse_dear():
        j, many = best_jid(nm)
        c = get(chat_name[j] if j else nm, j)
        c["score"] += 60
        c["sources"].add("dear_list")
        c["relation"] = "proche"
        c["wa_unsure"] = c["wa_unsure"] or many

    for b in birthdays:
        if b.get("network") != "facebook" or not b.get("name"):
            continue
        j = next((j for j in dm_jids if chat_name.get(j) and name_certainty(b["name"], chat_name[j]) == "sure"), None)
        c = get(chat_name[j] if j else b["name"], j)
        if "facebook_birthday" not in c["sources"]:
            c["score"] += 25 if b["days_ago"] == 0 else 12
            c["sources"].add("facebook_birthday")
        if b.get("handle") and not c["handles"]["facebook"]:
            c["handles"]["facebook"] = (b["handle"], True)

    for net, accts in following.items():
        for f in accts:
            if not f.get("name"):
                continue
            for j in two_way:
                cert = name_certainty(f["name"], chat_name[j])
                if cert:
                    c = get(chat_name[j], j)
                    if "following_on_whatsapp" not in c["sources"] and cert == "sure":
                        c["score"] += 20
                        c["sources"].add("following_on_whatsapp")
                    cur = c["handles"][net]
                    if not cur or (not cur[1] and cert == "sure"):
                        c["handles"][net] = (f["handle"], cert == "sure")

    # handles for candidates that did not come from the following lists (name match only)
    for c in cands.values():
        for net, accts in following.items():
            if c["handles"][net]:
                continue
            for f in accts:
                cert = name_certainty(c["name"], f.get("name") or "")
                if cert:
                    c["handles"][net] = (f["handle"], cert == "sure")
                    if cert == "sure":
                        break

    def excluded(c):
        if any(name_match(w, c["name"]) or name_match(c["name"], w) or fold(w) == fold(c["name"]) for w in watch):
            return True
        if any(fold(r) == fold(c["name"]) or name_match(r, c["name"]) for r in rejected):
            return True
        last = suggested.get(fold(c["name"]))
        return bool(last and last != day.isoformat() and (day - dt.date.fromisoformat(last)).days < COOLDOWN_DAYS)

    pool = sorted((c for c in cands.values() if not excluded(c)), key=lambda c: (-c["score"], fold(c["name"])))
    out = []
    for c in pool[:n]:
        if not c["relation"]:
            c["relation"] = ("ami" if "facebook_birthday" in c["sources"] and c["jid"]
                             else "ami Facebook" if not c["jid"]
                             else "contact proche" if c["score"] >= 35 else "contact")
        ch, show = [], []
        if c["jid"]:
            num = c["jid"].split("@")[0] if c["jid"].endswith("@s.whatsapp.net") else ""
            ch.append("whatsapp:+%s" % num if num and not c["wa_unsure"] else "whatsapp")
            show.append("WhatsApp" + (" ?" if c["wa_unsure"] else ""))
        labels = {"instagram": "Instagram", "x": "X", "facebook": "Facebook"}
        for net in ("instagram", "x", "facebook"):
            h = c["handles"][net]
            if h:
                ch.append("%s:%s%s%s" % (net, "@" if net != "facebook" else "", h[0], "" if h[1] else "?"))
                show.append("%s %s%s%s" % (labels[net], "@" if net != "facebook" else "", h[0], "" if h[1] else " ?"))
        out.append({"name": c["name"], "relation": c["relation"], "channels": ", ".join(ch),
                    "show": ", ".join(show) or "aucun canal trouvé", "sources": sorted(c["sources"]),
                    "score": round(c["score"], 1)})
    stats = {"pool": len(cands), "eligible": len(pool), "rejected": len(rejected), "in_watchlist": len(watch),
             "sources": {s: sum(1 for c in cands.values() if s in c["sources"]) for s in
                         ("whatsapp_2way", "recent_outgoing", "dear_list", "facebook_birthday", "following_on_whatsapp")},
             "chosen_sources": {s: sum(1 for c in out if s in c["sources"]) for s in
                                ("whatsapp_2way", "recent_outgoing", "dear_list", "facebook_birthday", "following_on_whatsapp")},
             "following_cached": {k: len(v) for k, v in following.items()}}
    # remember today's candidates (for the 7-day cooldown and for accept/reject)
    CAND_DIR.mkdir(parents=True, exist_ok=True)
    p = CAND_DIR / ("%s.json" % day.isoformat())
    p.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    os.chmod(p, 0o600)
    for c in out:
        suggested[fold(c["name"])] = day.isoformat()
    SUGGESTED.write_text(json.dumps(suggested, ensure_ascii=False, indent=0))
    os.chmod(SUGGESTED, 0o600)
    return out, stats


def watchlist_decide(a, day):
    """--watchlist-accept NAME [--relation R] / --watchlist-reject NAME, from a briefing annotation."""
    name = (a.watchlist_accept or a.watchlist_reject).strip()
    cand = None
    for k in range(14):  # the candidate may come from an earlier brief
        try:
            for c in json.loads((CAND_DIR / ("%s.json" % (day - dt.timedelta(days=k)).isoformat())).read_text()):
                if fold(c["name"]) == fold(name) or name_match(name, c["name"]):
                    cand = c
                    break
        except Exception:
            continue
        if cand:
            break
    full = cand["name"] if cand else name
    clean = lambda s: re.sub(r"[|\n]", " ", s or "").strip()
    if a.watchlist_accept:
        if any(fold(w) == fold(full) for w in read_names_table(WATCHLIST)):
            print("WATCHLIST_EXISTS")
            return
        row = "| %s | %s | %s | %s |" % (clean(full), clean(a.relation or (cand or {}).get("relation", "")),
                                       clean((cand or {}).get("channels", "")),
                                       clean(a.note or "ajouté depuis le brief du %s" % day.isoformat()))
        txt = WATCHLIST.read_text(encoding="utf-8") if WATCHLIST.exists() else \
            "# People watch list\n\n| name | relation | channels | why |\n|------|----------|----------|-----|\n"
        WATCHLIST.write_text(txt.rstrip("\n") + "\n" + row + "\n", encoding="utf-8")
        print("WATCHLIST_ADDED found_candidate=%s" % bool(cand))
    else:
        if any(fold(r) == fold(full) for r in read_names_table(REJECTED)):
            print("REJECTED_EXISTS")
            return
        txt = REJECTED.read_text(encoding="utf-8") if REJECTED.exists() else (
            "# People watch list: rejected\n\nPeople the owner crossed out in the brief's \"Ajouter à ta liste de suivi ?\" block.\n"
            "`people-digest.py --suggest-watchlist` never suggests them again. Delete a row to allow it again.\n\n"
            "| name | date | note |\n|------|------|------|\n")
        REJECTED.write_text(txt.rstrip("\n") + "\n| %s | %s | %s |\n" % (clean(full), day.isoformat(), clean(a.note or "barré dans le brief")),
                            encoding="utf-8")
        print("WATCHLIST_REJECTED found_candidate=%s" % bool(cand))


def social_cli(a):
    day = dt.date.fromisoformat(a.date)
    now = dt.datetime.now(dt.timezone.utc)
    if a.social_targets:
        t = {n: [] for n in NETWORKS}
        for p in parse_watchlist():
            for n in NETWORKS:
                for h in p["social"][n]:
                    if h not in t[n]:
                        t[n].append(h)
        print(json.dumps({"date": day.isoformat(), "hours": a.hours, "targets": t,
                          "instagram_stories": watchlist_flag("instagram_stories", False),
                          "facebook_birthdays": watchlist_flag("facebook_birthdays", True),
                          "accounts": {n: watchlist_value("%s_account" % n) for n in NETWORKS},
                          "max_profiles_per_network": 15,
                          "following_due": {n: following_due(n) for n in ("instagram", "x")}}))
        return
    if a.social_following:
        net = a.social_following
        if net not in ("instagram", "x"):
            raise ValueError("bad network")
        rows = []
        for x in read_stdin_json():
            h = (x.get("handle") if isinstance(x, dict) else str(x)) or ""
            h = h.strip().lstrip("@").strip("/")
            if re.fullmatch(r"[\w.]{1,40}", h):
                rows.append({"handle": h, "name": re.sub(r"\s+", " ", str((x.get("name") if isinstance(x, dict) else "") or "")).strip()[:80]})
        p = following_path(net, a.test)
        old = {}
        try:
            old = {r["handle"].lower(): r for r in json.loads(p.read_text())["accounts"]}
        except Exception:
            pass
        for r in rows:  # merge: lists are read a page at a time, keep what was seen before
            old[r["handle"].lower()] = r
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps({"updated": now.isoformat(), "accounts": list(old.values())}, ensure_ascii=False, indent=0))
        tmp.replace(p)
        os.chmod(p, 0o600)
        print("SOCIAL_FOLLOWING %s seen=%d total=%d" % (net, len(rows), len(old)))
        return
    if a.watchlist_accept or a.watchlist_reject:
        watchlist_decide(a, day)
        return
    if a.social_status:
        net, status = a.social_status
        if net not in NETWORKS or status not in ("ok", "logged_out", "unavailable", "skipped", "error"):
            raise ValueError("bad network/status")
        d = social_load(day, a.test)
        d["networks"][net] = {"status": status, "note": (a.note or "")[:200], "updated": now.isoformat()}
        social_save(day, d, a.test)
        print("SOCIAL_STATUS %s %s" % (net, status))
        return
    if a.social_birthdays:
        net = a.social_birthdays
        rows = {}
        for x in read_stdin_json():  # "Name" or {"name": ..., "handle": profile id or vanity}
            nm = re.sub(r"\s+", " ", str(x.get("name") if isinstance(x, dict) else x)).strip()[:80]
            h = str(x.get("handle") or "").strip("/")[:80] if isinstance(x, dict) else ""
            if nm:
                rows[nm] = {"network": net, "name": nm, **({"handle": h} if h else {})}
        names = list(rows)
        d = social_load(day, a.test)
        d["birthdays"] = [b for b in d["birthdays"] if b.get("network") != net] + list(rows.values())[:30]
        social_save(day, d, a.test)
        print("SOCIAL_BIRTHDAYS %s count=%d" % (net, len(names)))
        return
    net, handle = a.social_add
    if net not in NETWORKS:
        raise ValueError("bad network")
    handle = handle.lstrip("@")
    since = now - dt.timedelta(hours=a.hours)
    items, seen = [], 0
    for x in read_stdin_json():
        if not isinstance(x, dict):
            continue
        seen += 1
        t = ts(x.get("t"))
        if not t or t < since or (x.get("kind") or "post") == "repost":
            continue
        items.append({"network": net, "handle": handle, "t": t.isoformat(),
                      "url": str(x.get("url") or "")[:300],
                      "text": re.sub(r"\s+", " ", str(x.get("text") or "")).strip()[:280],
                      "kind": str(x.get("kind") or "post")[:20]})
    d = social_load(day, a.test)
    d["items"] = [i for i in d["items"] if not (i.get("network") == net and i.get("handle", "").lower() == handle.lower())] + items
    d["networks"].setdefault(net, {"status": "ok", "note": "", "updated": now.isoformat()})
    social_save(day, d, a.test)
    print("SOCIAL_ADD %s handle_items_seen=%d kept_window=%d%s" % (net, seen, len(items), " test" if a.test else ""))


def name_match(person, label):
    a, b = norm(person), norm(label)
    if not a or not b:
        return False
    if a == b:
        return True
    return re.search(r"(^|\W)" + re.escape(a) + r"(\W|$)", b) is not None


def text_of(m):
    t = (m.get("Text") or m.get("MediaCaption") or "").strip()
    return re.sub(r"\s+", " ", t)


def classify(text):
    return [(t, l) for t, l, r in SIGNAL_RE if r.search(text)]


def excerpt(text):
    return text if len(text) <= EXCERPT else text[: EXCERPT - 1].rstrip() + "…"


def load_state():
    try:
        return json.loads(STATE.read_text())
    except Exception:
        return {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=dt.date.today().isoformat())
    ap.add_argument("--hours", type=int, default=48)
    ap.add_argument("--print-brief", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--social", action="store_true", help="merge today's social cache (optional)")
    ap.add_argument("--social-targets", action="store_true")
    ap.add_argument("--social-add", nargs=2, metavar=("NETWORK", "HANDLE"))
    ap.add_argument("--social-birthdays", metavar="NETWORK")
    ap.add_argument("--social-status", nargs=2, metavar=("NETWORK", "STATUS"))
    ap.add_argument("--note")
    ap.add_argument("--test", action="store_true", help="social helpers write to social/_test/ (ignored by the digest)")
    ap.add_argument("--social-following", metavar="NETWORK", help="store accounts the owner follows (stdin [{handle,name}])")
    ap.add_argument("--suggest-watchlist", type=int, nargs="?", const=5, default=0, metavar="N",
                    help="add up to N watch-list candidates to the Brief (default 5)")
    ap.add_argument("--watchlist-accept", metavar="NAME")
    ap.add_argument("--watchlist-reject", metavar="NAME")
    ap.add_argument("--relation")
    a = ap.parse_args()
    if a.social_targets or a.social_add or a.social_birthdays or a.social_status or a.social_following \
            or a.watchlist_accept or a.watchlist_reject:
        social_cli(a)
        return

    day = dt.date.fromisoformat(a.date)
    now = dt.datetime.now(dt.timezone.utc)
    if day != dt.date.today():  # backfill a past day: window ends that day 23:59 local
        now = dt.datetime.combine(day, dt.time(23, 59)).astimezone().astimezone(dt.timezone.utc)
    since = now - dt.timedelta(hours=a.hours)

    chats = wacli("chats", "list", "--limit", "100000") or []
    chat_name = {c["jid"]: (c.get("name") or "") for c in chats}
    chat_kind = {c["jid"]: c.get("kind") for c in chats}

    recent = [m for m in list_messages("--after", (since - dt.timedelta(days=1)).date().isoformat())
              if (ts(m.get("Timestamp")) or now) >= since and (ts(m.get("Timestamp")) or now) <= now]
    mine_year = list_messages("--from-me", "--after", (now - dt.timedelta(days=365)).date().isoformat())
    activity90 = list_messages("--after", (now - dt.timedelta(days=90)).date().isoformat())
    cut60 = now - dt.timedelta(days=AUTO_DAYS)
    activity = [m for m in activity90 if (ts(m.get("Timestamp")) or now) >= cut60]

    # own JID from `doctor` (SenderJID of own messages is unreliable: often the chat JID)
    try:
        linked = (wacli("doctor") or {}).get("linked_jid") or ""
    except Exception:
        linked = ""
    own = {linked} if linked else set()
    own_digits = {digits(re.split(r"[:@]", j)[0]) for j in own}

    def is_dm(jid):
        return chat_kind.get(jid) == "dm" or jid.endswith("@s.whatsapp.net") or jid.endswith("@lid")

    def is_self(jid):
        return jid in own or digits(re.split(r"[:@]", jid)[0]) in own_digits

    # ---- last contact state (merge, never lose older data) ----
    state = load_state()
    def bump(jid, key, t):
        e = state.setdefault(jid, {})
        if chat_name.get(jid):
            e["name"] = chat_name[jid]
        if t and (not e.get(key) or t.isoformat() > e[key]):
            e[key] = t.isoformat()
    for m in mine_year:
        j = m.get("ChatJID", "")
        if is_dm(j) and not is_self(j):
            bump(j, "last_out", ts(m.get("Timestamp")))
    for m in activity:
        j = m.get("ChatJID", "")
        if is_dm(j) and not is_self(j) and not m.get("FromMe") and not m.get("ReactionToID"):
            bump(j, "last_in", ts(m.get("Timestamp")))

    # ---- watch list (or auto fallback) ----
    people = parse_watchlist()
    mode = "watchlist"
    if len(people) < MIN_WATCH:  # empty or still small: top up with the most active 1:1 chats, marked (auto)
        mode = "auto" if not people else "watchlist+auto"
        counts = {}
        for m in activity:
            j = m.get("ChatJID", "")
            if is_dm(j) and not is_self(j) and chat_name.get(j) and not m.get("ReactionToID"):
                c = counts.setdefault(j, [0, 0])
                c[1 if m.get("FromMe") else 0] += 1
        # two-way conversations only (both sides wrote), ranked by volume
        ranked = sorted((j for j, c in counts.items() if c[0] and c[1]), key=lambda j: -sum(counts[j]))
        listed = [p["name"] for p in people]
        ranked = [j for j in ranked if not any(name_match(n, chat_name[j]) or fold(n) == fold(chat_name[j]) for n in listed)]
        for j in ranked[:AUTO_TOP - len(listed)]:
            people.append({"name": chat_name[j], "relation": "", "channels": "whatsapp", "why": "",
                           "phones": [digits(j.split("@")[0])] if j.endswith("@s.whatsapp.net") else [],
                           "auto": True, "jid": j, "social": {n: [] for n in NETWORKS}})

    dm_jids = [j for j in chat_name if is_dm(j) and not is_self(j)]
    for p in people:
        if p.get("jid"):
            p["jids"] = [p["jid"]]
            continue
        js = [j for j in dm_jids if p["phones"] and digits(j.split("@")[0]) in p["phones"]]
        if not js:
            js = [j for j in dm_jids if name_match(p["name"], chat_name.get(j))]
        p["jids"] = js[:3]

    # ---- signals ----
    for p in people:
        p["signals"] = []
        p["unanswered"] = None
    by_jid = {j: p for p in people for j in p["jids"]}
    explicit = [p for p in people if not p["auto"]]

    for m in sorted(recent, key=lambda m: m.get("Timestamp") or ""):
        if m.get("FromMe") or m.get("ReactionToID") or m.get("Revoked"):
            continue
        txt = text_of(m)
        j = m.get("ChatJID", "")
        if is_dm(j):
            p = by_jid.get(j)
            if not p or not txt:
                continue
            tags = classify(txt)
            if tags or len(txt) >= 220:
                p["signals"].append({"tags": tags or [("long", "long message")], "text": excerpt(txt),
                                     "src": "WhatsApp DM", "t": m.get("Timestamp")})
        elif chat_kind.get(j) == "group" or j.endswith("@g.us"):
            if not txt:
                continue
            sj, sn = m.get("SenderJID", ""), m.get("SenderName", "")
            for p in explicit:  # groups only for people explicitly in the watch list
                hit = (p["phones"] and digits(sj.split("@")[0]) in p["phones"]) or sj in p["jids"] \
                    or name_match(p["name"], sn)
                if hit:
                    tags = classify(txt)
                    if tags:
                        p["signals"].append({"tags": tags, "text": excerpt(txt),
                                             "src": "WhatsApp groupe « %s »" % (chat_name.get(j) or "?"),
                                             "t": m.get("Timestamp")})

    # ---- social cache (optional; never fails the digest) ----
    social_line, social_counts = "", {"items": 0, "birthdays": 0}
    if a.social:
        try:
            sc = social_load(day)
            if not social_path(day).exists():
                social_line = "Réseaux sociaux : pas de cache aujourd'hui (collecte 05:30 non passée ou échouée)."
            else:
                st_ = ["%s %s" % (NET_LABEL[n], (sc["networks"].get(n) or {}).get("status", "non collecté"))
                       for n in NETWORKS]
                social_line = "Réseaux sociaux : " + ", ".join(st_) + "."
            by_handle = {(n, h.lower()): p for p in people for n in NETWORKS for h in p["social"][n]}
            for it in sc["items"]:
                t = ts(it.get("t"))
                if not t or t < since or t > now + dt.timedelta(hours=1):
                    continue
                p = by_handle.get((it.get("network"), (it.get("handle") or "").lower()))
                if not p:
                    continue
                txt = it.get("text") or ""
                p["signals"].append({"tags": classify(txt) or [("post", "nouveau post")],
                                     "text": excerpt(txt) if txt else "(%s sans texte)" % (it.get("kind") or "post"),
                                     "src": NET_LABEL.get(it.get("network"), "?"), "t": it.get("t")})
                social_counts["items"] += 1
            for b in sc["birthdays"]:
                nm = b.get("name") or ""
                p = next((p for p in people if name_match(p["name"], nm) or name_match(nm, p["name"])), None)
                if not p:
                    p = {"name": nm, "relation": "", "channels": b.get("network", ""), "why": "", "phones": [],
                         "auto": False, "jids": [], "social": {n: [] for n in NETWORKS}, "signals": [],
                         "unanswered": None, "extra": True}
                    people.append(p)
                p["signals"].append({"tags": [("anniv", "anniversaire aujourd'hui")], "text": "anniversaire",
                                     "src": NET_LABEL.get(b.get("network"), "?"), "t": now.isoformat()})
                social_counts["birthdays"] += 1
        except Exception as e:
            social_line = "Réseaux sociaux : cache illisible (%s)." % type(e).__name__

    # unanswered: their last DM is newer than the owner's last DM, within 14 days
    for p in people:
        for j in p["jids"]:
            e = state.get(j, {})
            li, lo = e.get("last_in"), e.get("last_out")
            if li and (not lo or li > lo):
                age = (now - ts(li)).days
                if age <= 14:
                    p["unanswered"] = age

    def days_since_out(p):
        outs = [state.get(j, {}).get("last_out") for j in p["jids"]]
        outs = [o for o in outs if o]
        return (now - ts(max(outs))).days if outs else None

    prio = {t: i for i, (t, _, _) in enumerate(SIGNALS)}
    prio["long"] = len(SIGNALS)
    prio["post"] = len(SIGNALS) + 1
    prio["anniv"] = -1

    def best(p):
        tags = [t for s in p["signals"] for t, _ in s["tags"]]
        return min((prio.get(t, 99) for t in tags), default=99)

    with_sig = sorted([p for p in people if p["signals"]], key=lambda p: (best(p), p["name"]))

    # ---- brief lines ----
    def label(p):
        return p["name"] + (" (auto)" if p["auto"] else "")

    brief = []
    for p in with_sig[:MAX_BRIEF_LINES]:
        s = sorted(p["signals"], key=lambda s: min(prio.get(t, 99) for t, _ in s["tags"]))[0]
        labels = ", ".join(sorted({l for x in p["signals"] for _, l in x["tags"]}))
        brief.append("- %s : %s · « %s » · %s" % (label(p), labels, s["text"], s["src"]))

    # ---- 3 suggestions ----
    cands = []
    for p in people:
        dso = days_since_out(p)
        if dso is not None and dso < RECENT_SKIP_DAYS and not p["signals"]:
            continue
        if not p["jids"] and not p["signals"]:
            continue
        if p["signals"]:
            l = sorted({l for x in p["signals"] for _, l in x["tags"]})[0]
            score, why = 300 - best(p), "signal récent : %s" % l
        elif p["unanswered"] is not None:
            score, why = 200 + p["unanswered"], "t'a écrit il y a %d j, pas encore de réponse" % p["unanswered"]
        elif dso is None:
            score, why = 120, "aucun message de toi depuis plus d'un an"
        else:
            score, why = 100 + min(dso, 90), "pas de message de toi depuis %d j" % dso
        if p["why"]:
            why += " · " + p["why"]
        cands.append((score, p, why))
    cands.sort(key=lambda x: -x[0])
    sugg = cands[:3]

    # ---- write ----
    out = OUT_ROOT / ("%04d" % day.year) / ("%s.md" % day.isoformat())
    out.parent.mkdir(parents=True, exist_ok=True)
    L = ["# Réseau · %s" % day.isoformat(), "",
         "Privé. Source : WhatsApp (lecture seule, wacli), fenêtre %dh. Mode : %s (%d personnes suivies)."
         % (a.hours, {"watchlist": "liste de suivi", "watchlist+auto": "liste de suivi complétée par les contacts 1:1 les plus actifs"}.get(mode, "auto, contacts 1:1 les plus actifs"),
            len([p for p in people if not p.get("extra")]))]
    if social_line:
        L.append(social_line)
    L += ["", "## Brief", ""]
    L += brief or ["- Rien de notable dans le réseau ces %dh." % a.hours]
    L += ["", "3 messages du cœur aujourd'hui :"]
    L += ["- ☐ %s (%s)" % (label(p), why) for _, p, why in sugg] or ["- (aucune suggestion)"]
    cand_stats = None
    if a.suggest_watchlist:
        try:
            watch = [p["name"] for p in people if not p["auto"] and not p.get("extra")]
            cands, cand_stats = suggest_candidates(a.suggest_watchlist, day, now, chat_name, set(dm_jids),
                                                   activity90, state, watch)
            if cands:
                L += ["", "Ajouter à ta liste de suivi ?"]
                L += ["- ☐ %s · %s · %s" % (c["name"], c["relation"], c["show"]) for c in cands]
        except Exception as e:  # candidates are optional; never break the digest
            cand_stats = {"error": type(e).__name__}
    L += ["", "## Détail", ""]
    for p in with_sig:
        L.append("### %s%s" % (label(p), " · " + p["relation"] if p["relation"] else ""))
        for s in p["signals"]:
            L.append("- %s · %s · %s · « %s »" % ((s["t"] or "")[:16].replace("T", " "), s["src"],
                                               ", ".join(l for _, l in s["tags"]), s["text"]))
        L.append("")
    unmatched = [p["name"] for p in people if not p["jids"] and not p.get("extra")]
    if unmatched:
        L += ["Non trouvés sur WhatsApp (vérifier le nom ou ajouter whatsapp:+num dans channels) : "
              + ", ".join(unmatched), ""]
    L += ["## Dernier contact (toi → eux)", ""]
    for p in sorted([p for p in people if not p.get("extra")],
                    key=lambda p: -(days_since_out(p) if days_since_out(p) is not None else 9999)):
        d = days_since_out(p)
        L.append("- %s : %s%s" % (label(p), "jamais (12 mois)" if d is None else "%d j" % d,
                                 " · attend ta réponse (%d j)" % p["unanswered"] if p["unanswered"] is not None else ""))
    tmp = out.with_suffix(".md.tmp")
    tmp.write_text("\n".join(L) + "\n", encoding="utf-8")
    tmp.replace(out)
    os.chmod(out, 0o600)

    STATE.parent.mkdir(parents=True, exist_ok=True)
    st = STATE.with_suffix(".tmp")
    st.write_text(json.dumps(state, ensure_ascii=False, indent=0, sort_keys=True))
    st.replace(STATE)
    os.chmod(STATE, 0o600)

    if a.print_brief:
        txt = out.read_text(encoding="utf-8")
        print(txt.split("## Brief", 1)[1].split("## Détail", 1)[0].strip())
    elif not a.quiet:
        print("PEOPLE_DIGEST %s mode=%s people=%d msgs_window=%d signals=%d people_with_signals=%d "
              "unanswered=%d suggestions=%d unmatched=%d state_contacts=%d%s"
              % (out, mode, len([p for p in people if not p.get("extra")]), len(recent),
                 sum(len(p["signals"]) for p in people), len(with_sig),
                 sum(1 for p in people if p["unanswered"] is not None), len(sugg), len(unmatched), len(state),
                 " social_items=%d social_birthdays=%d" % (social_counts["items"], social_counts["birthdays"])
                 if a.social else ""))
        if cand_stats is not None:
            print("WATCHLIST_CANDIDATES %s" % json.dumps(cand_stats, sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # the briefing must keep going without this section
        print("PEOPLE_DIGEST_ERROR %s" % e, file=sys.stderr)
        sys.exit(1)
