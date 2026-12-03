"""Galaxy page data (schema of the interactive galaxy page: meta, palette, types, station, galaxies, shared, comets,
copy) built from system-map.json (alta.map/1) and the owner's drawing (plan galaxy-consolidation, M2 redo).

The page design is the original interactive galaxy (views/galaxy/site/galaxy.html, code unchanged apart from the
data source). This module only swaps where its content comes from:

- drawing: `overlays/galaxy/drawing.json` of the OS repo (owner module galaxy-live): positions, sizes and texts of
  the hand-drawn page, this owner's galaxy only, plus `peerSlots` (where peers are drawn). Without a drawing, a
  generic layout is generated from base.json (Engine, no owner value) and the map.
- map: every drawn element that names a `views` key (architect/views.yaml `galaxy` value) or a `module` takes the
  state and provenance of those modules (`map` field, read by the page). Modules no element shows are added in the
  existing visual language: sub-modules as moons, other groups as planets of the brain, devices into the cluster.
  The core agents are companion stars of the brain (like the hand-drawn assistants); the Architect is the station's
  "Architect OS agents" object. Every element without a source keeps its place and gets `map.mock` (MAQUETTE).
- peers: one opaque solar system each (a galaxy frame, one sun, its name), joined by an alta-exchange lane;
  nothing about a peer is read.
No owner value lives here; stdlib only.
"""
import copy as _copy
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.join(HERE, "site", "base.json")
GOOD = ("running", "building", "declared", "available")
RANK = {"degraded": 0, "incomplete": 1, "running": 2, "building": 3, "paused": 4, "dormant": 5, "declared": 6,
        "available": 7, "archived": 8, "unknown": 9}


def norm(s):
    return re.sub(r"[^a-z0-9]+", "", str(s or "").lower())


def agg_state(states):
    states = [s for s in states if s]
    if not states:
        return None
    if all(s == "building" for s in states):
        return "building"
    bad = [s for s in states if s in ("degraded", "incomplete")]
    if bad:
        return sorted(bad, key=RANK.get)[0]
    if "running" in states:
        return "running"
    return sorted(states, key=lambda s: RANK.get(s, 9))[0]


class Binder:
    """Module index of one map: views keys, install states, provenance; tracks which modules got drawn."""

    def __init__(self, m):
        self.m = m
        owner = m["generated_on"]["owner"]
        self.inst = {r["module"]: r for r in m.get("installs", []) if r.get("owner") == owner}
        self.cat = {c["id"]: c for c in m.get("catalogue", [])}
        self.vkey = {mid: (v.get("galaxy") or "") for mid, v in (m.get("views") or {}).items() if isinstance(v, dict)}
        self.used = set()
        self.mock_n = 0
        self.real_n = 0

    def mod(self, mid):
        r, c = self.inst.get(mid), self.cat.get(mid)
        if not r and not c:
            return None
        return {"id": mid, "state": (r or {}).get("state") or "available", "prov": (r or c).get("prov") or "declared",
                "source": (c or {}).get("source")}

    def under(self, key):
        """Modules whose views galaxy value is `key` or below it (segments compared without case or spaces)."""
        k = [norm(x) for x in str(key).split("/")]
        return [mid for mid, v in sorted(self.vkey.items()) if v and [norm(x) for x in v.split("/")][:len(k)] == k]

    def bind(self, mids, note=None):
        mods = [x for x in (self.mod(i) for i in mids) if x]
        if not mods:
            return None
        self.used.update(x["id"] for x in mods)
        self.real_n += 1
        return {"modules": mods, "state": agg_state([x["state"] for x in mods]),
                "prov": "measured" if any(x["prov"] == "measured" for x in mods) else mods[0]["prov"],
                **({"note": note} if note else {})}

    def mock(self, where):
        self.mock_n += 1
        return {"mock": True, "note": "No source: drawn by hand (%s), not measured." % where}


def reserve_core(B, m, architect_key=None):
    """Modules that belong to a core agent: agent-<id> of the catalogue, views values ending in /<id>
    (e.g. "<Brain>/Operator"), and for the Architect the drawing's architect views key (e.g. "Architect OS").
    They are removed from the views index so no other element draws them."""
    B.core = {}
    for ca in m.get("core_agents", []):
        cid = ca["id"]
        mids = [mid for mid, v in B.vkey.items() if "/" in v and norm(v.split("/")[-1]) == norm(cid)]
        if "agent-" + cid in B.cat:
            mids.append("agent-" + cid)
        if cid == "architect" and architect_key:
            mids += B.under(architect_key)
        B.core[cid] = sorted(set(mids))
    for mids in B.core.values():
        for mid in mids:
            B.vkey.pop(mid, None)


def core_start(taken, n):
    """First angle of n evenly spaced core agents, as far as possible from the planets of the first orbit."""
    if not n:
        return -90
    step = 360 / n
    best, bd = -90, -1
    for i in range(int(step)):
        o = -90 + i
        d = min([abs(((o + k * step - t) + 180) % 360 - 180) for k in range(n) for t in taken] or [180])
        if d > bd + 0.5:
            best, bd = o, d
    return best


FOCUS = {"width": 1260, "height": 720, "brain": 1.0, "inputs": 1.3, "inputsSpread": 1.15, "memory": 1.2, "companies": 1.2}


def make_focus(g, opts=None):
    """Focus geometry of the owner galaxy (sparse overrides read by the page while the galaxy is isolated): the frame
    takes the screen's aspect, anchors spread with it, local groups grow a little, the brain gets room for its inner
    core orbit. The universe view keeps the drawn geometry."""
    o = dict(FOCUS, **(opts or {}))
    fx, fy, fw, fh = g["frame"]
    kx, ky = o["width"] / fw, o["height"] / fh
    A = lambda p: [round(fx + (p[0] - fx) * kx, 1), round(fy + (p[1] - fy) * ky, 1)]

    def rel(p, a0, a1, sx, sy=None):
        return [round(a1[0] + (p[0] - a0[0]) * sx, 1), round(a1[1] + (p[1] - a0[1]) * (sx if sy is None else sy), 1)]

    def pt(d):
        return [d["x"], d["y"]]

    def xy(p):
        return {"x": p[0], "y": p[1]}

    f = {"frame": [fx, fy, o["width"], o["height"]]}
    b = g["brain"]
    b0, b1 = pt(b), A(pt(b))
    nb = len(b["orbits"])
    orb = [[126, 52], [176, 72], [226, 92]][:nb] + [[226 + 46 * i, 92 + 18 * i] for i in range(1, nb - 2)]
    cr = b.get("companionRing") or [166, 98]
    f["brain"] = dict(xy(b1), orbits=orb, coreOrbit=[80, 36], companionRing=[round(cr[0] * 1.75), round(cr[1] * 1.25)],
                      label={"dx": 0, "dy": -(round(cr[1] * 1.25) + 56)})
    def lane(L, a_from, b_from, s_from, a_to, b_to, s_to):
        if not L:
            return None
        fr, to = rel(L["from"], a_from, b_from, s_from), rel(L["to"], a_to, b_to, s_to)
        out = {"from": fr, "to": to}
        if L.get("label"):
            m0 = [(L["from"][0] + L["to"][0]) / 2, (L["from"][1] + L["to"][1]) / 2]
            out["label"] = [round((fr[0] + to[0]) / 2 + L["label"][0] - m0[0], 1), round((fr[1] + to[1]) / 2 + L["label"][1] - m0[1], 1)]
        return out
    ip = g.get("inputs")
    i0, i1 = (pt(ip), A(pt(ip))) if ip else (b0, b1)
    Li = o["inputs"]
    if ip:
        f["inputs"] = dict(xy(i1), rx=round(ip["rx"] * Li), ry=round(ip["ry"] * o["inputsSpread"] * 1.05))
        if ip.get("title"):
            f["inputs"]["title"] = xy(rel(pt(ip["title"]), i0, i1, Li, ky))
    for k in ("cluster", "accounts", "interfaces"):
        c = g.get(k)
        if not c:
            continue
        c0 = pt(c)
        c1 = rel(c0, i0, i1, 1, o["inputsSpread"]) if ip else A(c0)
        r1 = round(c["r"] * Li * (1.15 if k == "accounts" else 1))
        f[k] = dict(xy(c1), r=r1)
        if c.get("title"):
            ty = c["title"]["y"] - c["y"]
            gap = ty - c["r"] if ty > 0 else ty + c["r"]          # keep the label gap, not its scaled offset
            f[k]["title"] = xy([c1[0] + c["title"]["x"] - c["x"], c1[1] + (r1 + gap if ty > 0 else gap - r1)])
        if k == "accounts" and c.get("lanes"):
            f[k]["lanes"] = lane(c["lanes"], i0, i1, Li, b0, b1, 1.3)
    if g.get("wormhole") and g["wormhole"].get("label"):
        f["wormhole"] = lane(g["wormhole"], i0, i1, Li, b0, b1, 1.3)
    M = g.get("memory")
    if M:
        m0, m1, Lm = pt(M), A(pt(M)), o["memory"]
        f["memory"] = dict(xy(m1), title=xy(rel(pt(M["title"]), m0, m1, Lm, ky)),
                           layers=[dict(xy(rel(pt(L), m0, m1, Lm, ky)), r=round(L["r"] * Lm, 1)) for L in M["layers"]])
        if M.get("lanes"):
            f["memory"]["lanes"] = lane(M["lanes"], m0, m1, Lm, b0, b1, 1.3)
    H = g.get("helio")
    if H:
        h1 = A(pt(H))
        rx, ry = round(H["rx"] * kx * 0.85), round(H["ry"] * ky * 1.1)
        f["helio"] = dict(xy(h1), rx=rx, ry=ry, label=xy([h1[0], h1[1] + ry - 12]),
                          clouds=[xy(A(pt(c))) for c in H.get("clouds", [])])
    Lc = o["companies"]
    if g.get("sizing"):
        f["sizing"] = {k: round(v * Lc, 1) for k, v in g["sizing"].items() if isinstance(v, (int, float))}
    f["systems"] = [dict(xy(A(pt(s))), **({"label": {"dx": round(s["label"]["dx"] * Lc, 1)}} if "dx" in s.get("label", {}) else {}))
                    for s in g.get("systems", [])]
    return f


def module_label(mid, vkey):
    tail = vkey.split("/")[-1] if "/" in vkey else ""
    return tail or mid


def _free_angle(taken, n=72):
    best, bd = 0, -1
    for i in range(n):
        a = -180 + i * 360 / n
        d = min([abs(((a - t) + 180) % 360 - 180) for t in taken] or [180])
        if d > bd:
            best, bd = a, d
    return round(best)


def bind_planet(B, p, where, sub_prefix=None):
    """A drawn planet: its own `views` / `module(s)`, its moons by name under that views key, extra sub-modules added
    as moons. Returns True when bound."""
    key = p.pop("views", None)
    mids = list(p.pop("modules", []) or ([p.pop("module")] if p.get("module") else []))
    moons = p.get("moons") or []
    if key:
        allm = B.under(key)
        # moons named like a sub key take those modules
        subs = {}
        for mid in allm:
            v = B.vkey.get(mid, "")
            if "/" in v:
                subs.setdefault(norm(v.split("/", 1)[1]), []).append(mid)
        for mo in moons:
            got = subs.pop(norm(mo["name"]), None)
            own = list(mo.pop("modules", []) or ([mo.pop("module")] if mo.get("module") else []))
            got = (got or []) + [x for x in own if x not in (got or [])]
            mo["map"] = (B.bind(got) if got else None) or B.mock(where + " › " + mo["name"])
        for sk, ms in sorted(subs.items()):
            label = B.vkey[ms[0]].split("/", 1)[1]
            moons.append({"name": label, "desc": "Sub-module (alta-map: %s)." % ", ".join(ms), "map": B.bind(ms)})
        if moons:
            p["moons"] = moons
        mids += allm
    else:
        for mo in moons:
            mo["map"] = B.mock(where + " › " + mo["name"])
            for st in mo.get("sats") or []:
                st["map"] = B.mock(where + " › " + st["name"])
    p["map"] = (B.bind(mids) if mids else None) or B.mock(where)   # modules all folded elsewhere: mock
    if p["map"].get("mock") is None and p.get("kind") == "proposed" and p["map"]["state"] in ("running", "degraded"):
        p.pop("kind")          # drawn as proposed, the map says it runs: a solid planet
    return not p["map"].get("mock")


def bind_galaxy(B, g, m):
    gid = g["id"]
    b = g["brain"]
    # brain planets and their moons
    for p in b.get("planets", []):
        bind_planet(B, p, "%s › %s" % (b["name"], p["name"]))
    # companions (hand-drawn assistants): their agent from agents[], their planets by views key
    agents = {a["id"]: a for a in m.get("agents", [])}
    bkey = b.get("views")
    for c in b.get("companions", []):
        a = agents.get(c.get("agent"))
        for p in c.get("planets", []):
            bind_planet(B, p, "%s › %s" % (c["name"], p["name"]))
        # modules placed on the companion itself (views key "<brain key>/<companion name>", or the companion's own
        # `views`): folded into its panel, never drawn a second time as a brain planet named after the brain
        ckey = c.pop("views", None) or ("%s/%s" % (bkey, c["name"]) if bkey else None)
        own = [mid for mid in (B.under(ckey) if ckey else []) if mid not in B.used]
        bound = B.bind(own) if own else None
        if a:
            B.real_n += 1
            mods = [{"id": "agent " + a["id"], "state": "declared", "prov": a.get("prov", "declared")}]
            mods += (bound or {}).get("modules") or []
            st = [p.get("map", {}).get("state") for p in c.get("planets", [])] + [(bound or {}).get("state")]
            c["map"] = {"modules": mods, "state": agg_state([x for x in st if x]) or "declared",
                        "prov": "measured" if any(x["prov"] == "measured" for x in mods) else a.get("prov", "declared"),
                        "note": "agent.toml: %s" % a.get("display_name", a["id"])}
        else:
            c["map"] = bound or B.mock(c["name"])
    # core agents (R-048, R-050) on their own orbit, the closest to the sun (brain.core, drawn as element-coloured
    # hexagons by the page). Their modules (B.core, see reserve_core) are folded into the agent's panel.
    b.pop("coreSlots", None)
    core = []
    for ca in m.get("core_agents", []):
        mids = B.core.get(ca["id"], [])
        head = {"id": "core " + ca["id"], "state": "running" if ca.get("prov") == "measured" else "declared",
                "prov": ca.get("prov", "declared")}
        note = "Core agent: element %s, function %s." % (ca.get("element"), ca.get("function"))
        if ca.get("prov") == "mock" and not mids:
            mp = B.mock(ca["display_name"])
        else:
            bound = B.bind(mids) if mids else None
            mods = [head] + ((bound or {}).get("modules") or [])
            mp = {"modules": mods, "state": (bound or {}).get("state") or head["state"],
                  "prov": "measured" if any(x["prov"] == "measured" for x in mods) else head["prov"], "note": note}
            if not bound:
                B.real_n += 1
        core.append({"name": ca["display_name"], "label": ca["display_name"].replace(" (core)", ""),
                     "sub": "%s · %s" % (ca.get("element", ""), ca.get("function", "")), "agent": ca["id"],
                     "element": ca.get("element"), "function": ca.get("function"),
                     "desc": "Core agent (%s, %s). %s" % (ca.get("element"), ca.get("function"),
                                                          ca.get("definition_note") or ""),
                     "copy": "core-agent", "map": mp})
    b["core"] = core
    b.setdefault("coreOrbit", [44, 26])
    b["coreStart"] = core_start([p["a"] for p in b.get("planets", []) if p.get("o") == 0], len(core))
    # the brain itself
    key = b.pop("views", None)
    mids = [mid for mid in (B.under(key) if key else []) if "/" not in B.vkey.get(mid, "")]
    b["map"] = B.bind(mids) if mids else {"modules": [], "state": "running", "prov": "declared",
                                          "note": "The owner's personal brain (system.toml owner)."}
    # companies (solar systems) and their planets: hand-drawn unless they name a module
    for s in g.get("systems", []):
        s["map"] = B.mock(s["name"])
        for p in s.get("planets", []):
            bind_planet(B, p, "%s › %s" % (s["name"], p["name"]))
    # device cluster
    cl = g["cluster"]
    vk = cl.pop("views", []) or []
    mm = cl.pop("modules", []) or []
    gv = cl.pop("groupViews", None)
    req_dev = {}
    for r in B.inst.values():
        for x in r.get("missing") or []:
            if x.get("kind") == "devices":
                req_dev.setdefault(norm(x["name"]), []).append(r["module"])
    maps = []
    for i, name in enumerate(cl["devices"]):
        mids = []
        if i < len(vk) and vk[i]:
            mids += [mid for mid, v in B.vkey.items() if norm(v) == norm(vk[i])]
        if i < len(mm) and mm[i]:
            mids.append(mm[i])
        short = (cl.get("ids") or [None] * (i + 1))[i] or name
        mids += req_dev.get(norm(short), []) if not mids else []
        maps.append((B.bind(mids) if mids else None) or B.mock("%s › %s" % (cl["name"], name)))
    if gv:
        for mid, v in sorted(B.vkey.items()):
            if norm(v.split("/")[0]) == norm(gv) and "/" in v and mid not in B.used:
                label = v.split("/", 1)[1]
                cl["devices"].append(label)
                for k in ("ids", "short"):
                    if k in cl:
                        cl[k].append(label)
                for k in ("copyKeys", "transit"):
                    if k in cl:
                        cl[k].append(None)
                maps.append(B.bind([mid]))
        cl["map"] = B.bind(B.under(gv))
    cl["maps"] = maps
    # accounts: bound to the modules that require them (MANIFEST requires.accounts; not probed: declared)
    req_acc = {}
    for r in B.inst.values():
        for x in r.get("missing") or []:
            if x.get("kind") == "accounts":
                req_acc.setdefault(norm(x["name"]), []).append(r["module"])
    for k in ("accounts", "interfaces"):
        A = g.get(k)
        if not A:
            continue
        for it in A.get("items", []):
            mids = list(filter(None, [it.pop("module", None)]))
            vk1 = it.pop("views", None)
            if vk1:
                mids += [mid for mid, v in B.vkey.items() if norm(v) == norm(vk1)]
            if not mids:
                for cand in (it.get("id"), it.get("name"), "google" + norm(it.get("name"))):
                    mids += req_acc.get(norm(cand), [])
            it["map"] = (B.bind(sorted(set(mids)), "required by these modules; the account itself is not probed")
                         if mids else B.mock("%s › %s" % (A["name"], it["name"])))
    # memory section
    M = g.get("memory")
    if M:
        key = M.pop("views", None)
        for L in M.get("layers", []):
            mids = list(L.pop("modules", []) or [])
            vk1 = L.pop("views", None)
            if vk1:
                mids += [mid for mid, v in B.vkey.items() if norm(v) == norm(vk1)]
            L["map"] = (B.bind(mids) if mids else None) or B.mock("%s › %s" % (M["name"], L["name"]))
        M["map"] = (B.bind(B.under(key)) if key else None) or B.mock(M["name"])
    if g.get("helio"):
        for c in g["helio"].get("clouds", []):
            c["map"] = B.mock(c["name"])
    return b


def place_unplaced(B, b, m):
    """Modules no drawn element shows: grouped by the first segment of their views key (else by source) and added as
    planets of the brain on its outer orbit, their sub keys as moons."""
    groups = {}
    for c in m.get("catalogue", []):
        mid = c["id"]
        if mid in B.used or (B.inst.get(mid) or {}).get("state") in (None, "available", "archived"):
            continue
        v = B.vkey.get(mid, "")
        groups.setdefault(v.split("/")[0] if v else "Unplaced", []).append(mid)
    o = len(b["orbits"]) - 1
    taken = [p["a"] for p in b.get("planets", []) if p.get("o") == o]
    for name, mids in sorted(groups.items(), key=lambda kv: (kv[0] == "Unplaced", kv[0])):
        a = _free_angle(taken)
        taken.append(a)
        moons = []
        own = []
        for mid in mids:
            v = B.vkey.get(mid, "")
            if "/" in v:
                moons.append({"name": v.split("/", 1)[1], "map": B.bind([mid])})
            else:
                own.append(mid)
        p = {"name": name, "o": o, "a": a,
             "desc": "Placed by alta-map: %s." % ", ".join(mids) if name != "Unplaced"
             else "Modules with no galaxy place in views.yaml: %s." % ", ".join(mids),
             "map": B.bind(mids)}
        if moons:
            p["moons"] = moons
        b.setdefault("planets", []).append(p)


def peer_galaxy(peer, slot, owner_brain_id, copy_ok):
    sl = slot
    bid = peer["slug"] + "-brain"
    g = {"id": peer["slug"], "name": peer["name"], "owner": peer["name"], "title": "GALAXY · " + peer["name"].upper(),
         "sub": "peer · via " + peer["via"], "opaque": True,
         "desc": "Another owner's system, declared as a peer. Reached through %s; nothing inside it is read or "
                 "measured from here." % peer["via"],
         "frame": sl["frame"], "seed": sl.get("seed", 7), "sizing": sl.get("sizing", {"k": 115, "base": 24}),
         "dock": sl["dock"],
         "cluster": {"name": "", "x": sl["brain"]["x"], "y": sl["brain"]["y"], "r": 0, "devices": []},
         "wormhole": {"from": [0, 0], "to": [0, 0], "label": None, "copy": "peer-system"},
         "brain": {"id": bid, "name": peer["name"], "sub": "opaque · via " + peer["via"],
                   "x": sl["brain"]["x"], "y": sl["brain"]["y"], "sunR": sl["brain"].get("sunR", 20),
                   "orbits": sl["brain"].get("orbits") or [[90, 44]], "label": sl["brain"].get("label", {"dx": 0, "dy": -60}),
                   "status": "live", "desc": "Opaque peer system: a name only.", "planets": [], "copy": "peer-system",
                   "map": {"modules": [], "state": "declared", "prov": peer.get("prov", "declared"),
                           "note": "Declared in system.toml [peers.%s]; reachable via %s. Nothing else is known here."
                                   % (peer["slug"], peer["via"])}},
         "systems": [], "copy": "peer-system",
         "map": {"modules": [], "state": "declared", "prov": peer.get("prov", "declared"),
                 "note": "Peer declared in system.toml; opaque."}}
    lk = sl.get("link") or {}
    lane = {"id": "exchange-" + peer["slug"], "type": "exchange", "name": "alta-exchange · " + peer["name"],
            "desc": "alta-exchange link to %s's system (opaque peer)." % peer["name"], "a": owner_brain_id,
            "b": bid, "aAnchor": lk.get("aAnchor", [1, 0]), "bAnchor": lk.get("bAnchor", [-1, 0]),
            "ctrlY": lk.get("ctrlY", sl["brain"]["y"]), "ctrlDx": lk.get("ctrlDx", [60, -60]),
            "label": {"text": "alta-exchange", "x": (lk.get("label") or {}).get("x", sl["frame"][0]),
                      "y": (lk.get("label") or {}).get("y", sl["brain"]["y"] - 20)},
            "copy": "alta-exchange"}
    return g, lane


def default_drawing(m, base):
    """Generic layout for a system with no owner drawing: one galaxy (the owner's brain), the station, peer slots."""
    owner = m["generated_on"]["owner"]
    name = owner.capitalize()
    d = _copy.deepcopy(base)
    gid = owner
    d["galaxies"] = [{
        "id": gid, "name": name, "owner": name, "title": "GALAXY · " + name.upper(), "sub": "", "desc": name + "'s galaxy.",
        "frame": [36, 178, 654, 650], "seed": 101, "sizing": {"k": 115, "base": 24}, "dock": [[716, 470], [690, 470]],
        "cluster": {"name": "Personal devices", "x": 140, "y": 300, "r": 52,
                    "title": {"text": "Personal devices", "x": 140, "y": 236, "anchor": "middle"},
                    "devices": [], "ids": [], "groupViews": "Personal devices"},
        "wormhole": {"from": [190, 310], "to": [380, 360], "label": [280, 350], "copy": None},
        "brain": {"id": gid + "-brain", "name": name + " Brain", "sub": "personal brain", "x": 412, "y": 420,
                  "sunR": 20, "orbits": [[56, 28], [92, 46], [128, 64]], "label": {"dx": 0, "dy": -100},
                  "status": "live", "desc": "Personal brain.", "planets": [], "companionRing": [166, 98],
                  "companions": [], "agent": "main"},
        "systems": []}]
    d["peerSlots"] = [{"frame": [910, 178, 654, 562], "dock": [[884, 470], [910, 470]],
                       "brain": {"x": 1230, "y": 340, "sunR": 20, "orbits": [[90, 44]], "label": {"dx": 0, "dy": -60}},
                       "link": {"aAnchor": [1, -0.2], "bAnchor": [-1, 0], "ctrlY": 300, "ctrlDx": [60, -60],
                                "label": {"x": 1000, "y": 290}}}]
    return d


def build(m, drawing=None, legacy=None):
    """system-map.json (dict) + owner drawing (dict or None) -> page data (dict). `legacy`: optional dict of
    already-computed blocks (live, library, machine, fleet) to carry over unchanged."""
    with open(BASE, encoding="utf-8") as f:
        base = json.load(f)
    d = _copy.deepcopy(drawing) if drawing else default_drawing(m, base)
    # vocabulary and generic copy from the Engine base fill what the drawing lacks
    d.setdefault("palette", base["palette"])
    for k, v in base["types"].items():
        d.setdefault("types", {}).setdefault(k, v)
    d.setdefault("meta", {}).update({k: v for k, v in base["meta"].items() if k not in d["meta"]})
    d.setdefault("station", base["station"])
    cp = d.setdefault("copy", {"concepts": {}, "objects": {}})
    for k, v in base["copy"]["concepts"].items():
        cp.setdefault("concepts", {}).setdefault(k, v)
    for k, v in base["copy"]["objects"].items():
        cp.setdefault("objects", {}).setdefault(k, v)
    d.setdefault("comets", [])
    B = Binder(m)
    st = d["station"]
    reserve_core(B, m, d.pop("coreArchitectViews", None) or "Architect OS")
    key = st.pop("views", None)
    st["map"] = (B.bind(list(B.under(key))) if key else None) or B.mock(st["name"])
    st["belt"]["map"] = B.mock(st["belt"]["name"])
    gals = d["galaxies"]
    own = gals[0]
    brain = bind_galaxy(B, own, m)
    if not own.get("focus"):
        own["focus"] = make_focus(own, d.pop("focusLayout", None))
    place_unplaced(B, brain, m)
    for c in d["comets"]:
        c.pop("mock", None)
        c["map"] = B.mock(c["name"])
    # peers: opaque, in the drawing's peer slots (extra peers are listed in meta only)
    d["shared"] = []
    slots = d.pop("peerSlots", []) or []
    shown = []
    for i, p in enumerate(m.get("peers", [])):
        if i >= len(slots):
            break
        g, lane = peer_galaxy(p, slots[i], brain["id"], True)
        gals.append(g)
        shown.append(p["slug"])
    d["comets"] = [c for c in d["comets"] if c.get("to") in {brain["id"]} | {s + "-brain" for s in shown}
                   or c.get("from") in {brain["id"]} | {s + "-brain" for s in shown}]
    # real counts (alta-map), never typed
    cnt = m.get("counts") or {}
    inst = list(B.inst.values())
    n_run = sum(1 for r in inst if r.get("state") == "running")
    n_bld = sum(1 for r in inst if r.get("state") == "building")
    own["sub"] = "%d modules · %d running · %d building · %d core agents" % (len(inst), n_run, n_bld,
                                                                           len(m.get("core_agents", [])))
    meta = d["meta"]
    meta["ownerGalaxy"] = own["id"]
    meta["draft"] = "alta-map · %s · %d real · %d MAQUETTE on the page · map: %s real, %s mock" % (
        str(m.get("generated_at", ""))[:16].replace("T", " "), B.real_n, B.mock_n, cnt.get("real", "?"),
        cnt.get("mock", "?"))
    meta["source"] = "alta-map build: system-map.json (%s) + overlays/galaxy/drawing.json" % m.get("schema", "")
    meta["counts"] = {"page_real": B.real_n, "page_mock": B.mock_n, "modules": len(inst), "running": n_run,
                      "building": n_bld, "peers": len(m.get("peers", [])), "peers_shown": len(shown),
                      "map": cnt}
    d.pop("legacy", None)
    d.pop("_note", None)
    for k, v in (legacy or {}).items():
        if v is not None:
            d[k] = v
    # pulsars from the repo's automations (alta-map collect): they replace the legacy collector's list, so a fresh
    # install has its own pulsars; the page hangs each one on the planet of its module, its core agent or the brain
    pul = automation_pulsars(m)
    if pul:
        live = d.get("live") if isinstance(d.get("live"), dict) else {}
        d["live"] = dict(live, items=live.get("items") or {}, pulsars=pul)
    meta["counts"]["pulsars"] = len(pul)
    meta["counts"]["orphans"] = sum(1 for p in pul if p.get("orphan"))
    meta["structVersion"] = struct_version(d)
    return d


def struct_version(d):
    """Hash of what needs a new layout: everything but the pulsar states, the live block's other keys and the
    build time. The page polls /api/map and reloads only when this changes; state changes are patched in place."""
    import hashlib
    x = {k: v for k, v in d.items() if k != "live"}
    x["meta"] = {k: v for k, v in d["meta"].items() if k not in ("draft", "structVersion")}
    x["pulsars"] = sorted(p["id"] + ("~" if p.get("orphan") else "") for p in ((d.get("live") or {}).get("pulsars") or []))
    return hashlib.sha1(json.dumps(x, sort_keys=True, default=str).encode()).hexdigest()[:12]


def automation_pulsars(m):
    """Page pulsars (id, label, period s, state, module, agent, desc) for the enabled automations of the map."""
    out = []
    for a in m.get("automations") or []:
        if not a.get("enabled") or not a.get("period_s"):
            continue
        when = a.get("times")
        sched = (", ".join(when[:3]) + (" …" if len(when) > 3 else "") + " daily") if when else human(a["period_s"])
        desc = "Scheduled %s · %s%s." % ("automation" if a.get("kind") == "automation" else "LaunchAgent", sched,
                                        (" · module " + a["module"]) if a.get("module") else "")
        if a.get("orphan"):
            desc += " Orphan: %s." % a["orphan"]
        out.append({"id": "auto:" + a["id"], "label": a["name"], "period": a["period_s"], "state": a.get("state", "ok"),
                    "module": a.get("module"), "agent": a.get("agent"), "times": when, "desc": desc,
                    "src": a.get("src"), "kind": a.get("kind"), "orphan": a.get("orphan")})
    return out


def human(sec):
    for unit, n in (("month", 30 * 86400), ("week", 7 * 86400), ("day", 86400), ("hour", 3600), ("minute", 60)):
        if sec >= n * 0.95:
            k = round(sec / n)
            return "every " + unit if k == 1 else "every %d %ss" % (k, unit)
    return "every %d s" % sec


def owner_name(m, data):
    g = (data.get("galaxies") or [{}])[0]
    return g.get("owner") or m["generated_on"]["owner"]


def peer_name(data):
    p = [g for g in data.get("galaxies", []) if g.get("opaque")]
    return p[0]["name"] if p else "a peer"
