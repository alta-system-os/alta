#!/usr/bin/env python3
"""Offline tests of views/alta-map (stdlib unittest). Temp folders only; no network, nothing written outside /tmp.

  python3 views/galaxy/tests/test_alta_map.py      # exit 0 when every test passes

Fixtures: a fake OS repo with a MANIFEST (states running / building / degraded / incomplete / available, pending
module, mock stub) and a demo-only repo (the day-1 case of a new owner: no MANIFEST, one demos/<owner>.toml).
"""
import json, os, shutil, subprocess, sys, tempfile, textwrap, unittest

HERE = os.path.dirname(os.path.realpath(__file__))
REPO = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
TOOL = os.path.join(REPO, "views", "alta-map")
EXAMPLE = os.path.join(REPO, "views", "galaxy", "examples", "example.toml")

MANIFEST = textwrap.dedent("""\
    version: 1
    modules:
      ok-mod:      {layer: catalogue, phase: run, check: ["true"], requires: {bins: [sh]}}
      new-mod:     {layer: catalogue, phase: build, phase_since: 2026-11-25}
      broken-mod:  {layer: catalogue, phase: run, check: ["false"]}
      needy-mod:   {layer: catalogue, phase: run, requires: {bins: [{name: no-such-bin-xyz, how: "install it"}], devices: [a-device], min_ram_gb: 1}}
      paused-mod:  {layer: owner, phase: paused}
    """)


def run(*args, env=None):
    e = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "ALTA_"))}
    e.update(env or {})
    e = {k: v for k, v in e.items() if v != ""}
    r = subprocess.run([sys.executable, "-I", TOOL, *args], capture_output=True, text=True, env=e, timeout=300)
    return r.returncode, r.stdout, r.stderr


def owner_words():
    """Owner strings the generic page must never hold (lowercased): a home path, plus, when this checkout carries the
    owner drawing (overlays/galaxy/drawing.json, owner module galaxy-live, never in the Engine), every drawn name,
    owner, builder and key that the Engine files (base.json, galaxy.html) do not already use. No name is written here."""
    words = {"/users/"}
    p = os.path.join(REPO, "overlays", "galaxy", "drawing.json")
    if not os.path.exists(p):
        return words
    engine_text = "".join(open(os.path.join(REPO, "views", "galaxy", "site", f), encoding="utf-8").read()
                          for f in ("base.json", "galaxy.html")).lower()

    def walk(v):
        if isinstance(v, dict):
            for k, x in v.items():
                if k in ("name", "owner", "builder", "key") and isinstance(x, str):
                    yield x
                yield from walk(x)
        elif isinstance(v, list):
            for x in v:
                yield from walk(x)
    for value in walk(json.load(open(p, encoding="utf-8"))):
        for w in value.replace("\u00b7", " ").replace("/", " ").split():
            w = w.strip(".,:;()'\"").lower()
            if len(w) >= 4 and w[0].isalpha() and w not in engine_text:
                words.add(w)
    return words


class AltaMapTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="alta-map-test-")
        self.env = {"ALTA_MAP_HOME": os.path.join(self.tmp, "out"), "ALTA_CONFIG_DIR": os.path.join(self.tmp, "cfg"),
                    "ALTA_SYSTEM_TOML": os.path.join(self.tmp, "cfg", "system.toml"), "ALTA_OS_REPO": "",
                    "ALTA_OWNER": "", "HOME": self.tmp,
                    "ALTA_AUTOMATIONS_LIST": "",   # no test reads a real Gateway or the real journals
                    "ALTA_LIFE_DIR": os.path.join(self.tmp, "life"), "ALTA_REVIEWER_STATE": os.path.join(self.tmp, "rev")}
        # an OS repo with a MANIFEST, under <root>/tester-system/tester-os
        self.root = os.path.join(self.tmp, "root")
        self.os_repo = os.path.join(self.root, "tester-system", "tester-os")
        os.makedirs(os.path.join(self.os_repo, "overlays", "galaxy"))
        open(os.path.join(self.os_repo, "MANIFEST.yaml"), "w").write(MANIFEST)
        open(os.path.join(self.os_repo, "overlays", "galaxy", "pending.toml"), "w").write(
            '[[pending]]\nid = "soon-mod"\nkind = "feature"\nnote = "fixture"\n')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def collect(self, *extra):
        rc, out, err = run("collect", "--json", "--alta-root", self.root, *extra, env=self.env)
        self.assertEqual(rc, 0, err)
        return json.loads(out)

    def test_states_from_manifest(self):
        m = self.collect("--os-repo", self.os_repo)
        self.assertEqual(m["schema"], "alta.map/1")
        self.assertEqual(m["generated_on"]["owner"], "tester")      # derived from the org folder <owner>-system
        st = {r["module"]: r["state"] for r in m["installs"]}
        self.assertEqual(st["ok-mod"], "running")
        self.assertEqual(st["new-mod"], "building")
        self.assertEqual(st["broken-mod"], "degraded")
        self.assertEqual(st["needy-mod"], "incomplete")
        self.assertEqual(st["paused-mod"], "paused")
        self.assertEqual(st["soon-mod"], "building")                # pending overlay
        needy = next(r for r in m["installs"] if r["module"] == "needy-mod")
        kinds = {(x["kind"], x["ok"]) for x in needy["missing"]}
        self.assertIn(("bins", False), kinds)
        self.assertIn(("devices", None), kinds)                    # no probe -> "not checked", never ok
        self.assertEqual(next(x for x in needy["missing"] if x["kind"] == "bins")["how"], "install it")
        ok = next(r for r in m["installs"] if r["module"] == "ok-mod")
        self.assertEqual(ok["prov"], "measured")                    # check ran here
        self.assertEqual(m["counts"]["mock"], 4)                    # the four core agents: no definition in the fixture

    def test_no_checks_is_declared(self):
        m = self.collect("--os-repo", self.os_repo, "--no-checks")
        ok = next(r for r in m["installs"] if r["module"] == "ok-mod")
        self.assertEqual(ok["prov"], "declared")

    def test_demo_only_system(self):
        # day 1 of a new owner: no MANIFEST, one demo file; catalogue from a snapshot of the first system
        rc, out, err = run("catalogue", "--os-repo", self.os_repo, "--out", os.path.join(self.tmp, "cat.json"), env=self.env)
        self.assertEqual(rc, 0, err)
        demo_repo = os.path.join(self.tmp, "other", "example-system", "example-core")
        os.makedirs(os.path.join(demo_repo, "demos"))
        d = open(EXAMPLE).read().replace('"os-core", "agent-repos", "backup"', '"ok-mod", "needy-mod", "new-mod"')
        d = d.replace('"briefing", "plaud-pull"', '"broken-mod"')
        open(os.path.join(demo_repo, "demos", "example.toml"), "w").write(d)
        m = self.collect("--os-repo", demo_repo, "--catalogue", os.path.join(self.tmp, "cat.json"))
        self.assertEqual(m["generated_on"]["owner"], "example")
        st = {r["module"]: r["state"] for r in m["installs"]}
        self.assertEqual(st["ok-mod"], "running")          # bins/requires probed on this machine
        self.assertEqual(st["needy-mod"], "incomplete")
        self.assertEqual(st["new-mod"], "declared")        # selected, no probe available
        self.assertEqual(st["broken-mod"], "available")    # optional
        self.assertEqual(st["paused-mod"], "available")    # in the catalogue, not selected
        self.assertEqual(st["not-a-catalogue-module"], "unknown")
        stub = next(c for c in m["catalogue"] if c["id"] == "not-a-catalogue-module")
        self.assertEqual(stub["prov"], "mock")
        self.assertEqual(m["counts"]["mock"], 5)                    # the stub + the four undefined core agents
        rc, out, err = run("check", "--os-repo", demo_repo, "--catalogue", os.path.join(self.tmp, "cat.json"),
                           "--alta-root", self.root, env=self.env)
        self.assertEqual(rc, 0, out + err)
        self.assertIn("5 MAQUETTE", out)
        self.assertIn("MOCK catalogue not-a-catalogue-module", out)

    def test_examples_are_marked(self):
        m = self.collect("--os-repo", self.os_repo, "--no-checks", "--examples")
        ex = [o for o in m["owners"] if o["slug"] == "example"]
        self.assertEqual(ex[0]["prov"], "example")
        self.assertTrue(all(r["prov"] == "example" for r in m["installs"] if r["owner"] == "example"))

    def test_build_and_modules(self):
        rc, out, err = run("build", "--os-repo", self.os_repo, "--alta-root", self.root, "--no-checks", env=self.env)
        self.assertEqual(rc, 0, err)
        page = open(os.path.join(self.env["ALTA_MAP_HOME"], "site", "modules.html")).read()
        self.assertIn("needy-mod", page)
        for name in ("rhythms.html", "universe.html"):   # module rhythms: rendered next to the galaxy page
            self.assertTrue(os.path.exists(os.path.join(self.env["ALTA_MAP_HOME"], "site", name)), out)
        rc, out, err = run("modules", "--os-repo", self.os_repo, "--alta-root", self.root, "--state", "incomplete", env=self.env)
        self.assertEqual(rc, 0, err)
        self.assertIn("needy-mod", out)
        self.assertNotIn("ok-mod", out)

    def write_system_toml(self, body):
        os.makedirs(os.path.join(self.tmp, "cfg"), exist_ok=True)
        open(self.env["ALTA_SYSTEM_TOML"], "w").write(body)

    def test_owner_from_system_toml_and_peers_opaque(self):
        self.write_system_toml('owner = "alice"\nos_repo = "%s"\n\n[peers.bob]\nname = "Bob"\nvia = "alta-exchange"\n'
                               'modules = ["x"]\nstatus = "running"\n' % self.os_repo)
        rc, out, err = run("collect", "--json", "--no-checks", "--alta-root", self.root, env=self.env)
        self.assertEqual(rc, 0, err)
        m = json.loads(out)
        self.assertEqual(m["generated_on"]["owner"], "alice")       # system.toml wins over the org folder name
        self.assertEqual([o["slug"] for o in m["owners"]], ["alice"])
        self.assertEqual(len(m["peers"]), 1)
        peer = m["peers"][0]
        self.assertEqual(set(peer), {"slug", "name", "kind", "via", "src", "prov"})   # no modules, no status
        self.assertEqual(peer["prov"], "declared")
        self.assertFalse(any(r["owner"] == "bob" for r in m["installs"]))

    def test_malformed_system_toml_is_an_error(self):
        self.write_system_toml('owner = \n')
        rc, out, err = run("collect", "--json", "--no-checks", env=self.env)
        self.assertEqual(rc, 2, out + err)

    def test_other_owner_demos_not_read(self):
        os.makedirs(os.path.join(self.os_repo, "demos"))
        shutil.copy(EXAMPLE, os.path.join(self.os_repo, "demos", "someone.toml"))
        m = self.collect("--os-repo", self.os_repo, "--no-checks")
        self.assertEqual([o["slug"] for o in m["owners"]], ["tester"])
        self.assertFalse(any(r["owner"] != "tester" for r in m["installs"]))

    def test_core_agents_sources_and_holders(self):
        views = os.path.join(self.os_repo, "architect")
        os.makedirs(views)
        open(os.path.join(views, "views.yaml"), "w").write(textwrap.dedent("""\
            modules: {}
            holders:
              run: {element: Fire, holder: "operator", watched_by: {controller: {element: Water, who: "pulse.py"}, mother: {element: Wood, who: "main"}}}
            """))
        eng = os.path.join(self.tmp, "engine")
        os.makedirs(os.path.join(eng, "agents", "operator"))
        open(os.path.join(eng, ".alta-engine"), "w").close()
        open(os.path.join(eng, "agents", "operator", "agent.toml"), "w").write(
            'id = "operator"\nmanifest_module = "agent-operator"\n')
        m = self.collect("--os-repo", self.os_repo, "--no-checks", "--engine", eng)
        core = {a["id"]: a for a in m["core_agents"]}
        self.assertEqual(list(core), ["architect", "operator", "reviewer", "guardian"])
        self.assertEqual(core["operator"]["element"], "Fire")
        self.assertEqual(core["operator"]["prov"], "declared")
        self.assertEqual(core["operator"]["definition"]["where"], "engine")
        self.assertEqual(core["operator"]["holder"]["watched_by"]["controller"]["who"], "pulse.py")
        self.assertEqual(core["guardian"]["prov"], "mock")           # no definition, no workspace: MAQUETTE
        cat = {c["id"]: c for c in m["catalogue"]}
        self.assertEqual(cat["agent-operator"]["source"], "engine")
        self.assertEqual(cat["ok-mod"]["source"], "owner")
        self.assertEqual(m["counts"]["sources"]["engine"], 1)

    def write_layout(self, body):
        open(os.path.join(self.os_repo, "overlays", "galaxy", "layout.toml"), "w").write(body)

    def test_layout_mock_unless_linked(self):
        self.write_layout('[[group]]\nid = "co"\nname = "A company"\nkind = "company"\n'
                          'items = [{name = "Drawn only"}, {name = "Real", module = "ok-mod"}, {name = "Ghost", module = "no-such"}]\n')
        m = self.collect("--os-repo", self.os_repo, "--no-checks")
        lay = {e["id"]: e for e in m["layout"]}
        self.assertEqual(lay["co"]["prov"], "mock")                  # hand-drawn group: MAQUETTE
        self.assertEqual(lay["co"]["kind"], "company")
        self.assertEqual(lay["co/0"]["prov"], "mock")
        self.assertIsNone(lay["co/0"]["src"])
        self.assertEqual(lay["co/0"]["drawn_from"]["key"], "group[0].items[0]")
        self.assertEqual(lay["co/1"]["prov"], "declared")             # linked to a catalogue module: real
        self.assertEqual(lay["co/1"]["state"], "running")
        self.assertEqual(lay["co/2"]["prov"], "mock")                 # unknown module: stays MAQUETTE, WARN
        self.assertTrue(any("no-such" in w for w in m["notes"]["warn"]))
        self.assertEqual(m["counts"]["mock"], 4 + 3)                  # four undefined core agents + three drawn
        rc, out, err = run("check", "--os-repo", self.os_repo, "--alta-root", self.root, env=self.env)
        self.assertIn("MOCK layout co/0", out)

    def page_data(self, page):
        a, b = page.index("/*DATA-START*/") + len("/*DATA-START*/"), page.index("/*DATA-END*/")
        return json.loads(page[a:b])

    def galaxy_build(self, system_toml=True):
        if system_toml:
            self.write_system_toml('owner = "alice"\nos_repo = "%s"\n\n[peers.bob]\nname = "Bob"\nvia = "alta-exchange"\n'
                                   'modules = ["x"]\nstatus = "running"\n' % self.os_repo)
        rc, out, err = run("build", "--no-checks", "--alta-root", self.root, env=self.env)
        self.assertEqual(rc, 0, out + err)
        site = os.path.join(self.env["ALTA_MAP_HOME"], "site")
        page = open(os.path.join(site, "index.html")).read()
        return page, self.page_data(page), site

    def page_data(self, page):
        a = page.index("/*DATA-START*/const GALAXY = ") + len("/*DATA-START*/const GALAXY = ")
        b = page.index(";/*DATA-END*/")
        return json.loads(page[a:b])

    def test_galaxy_page_schema_and_opaque_peer(self):
        # no owner drawing: generic layout in the schema of the original page; peers are one opaque system each
        page, d, site = self.galaxy_build()
        self.assertTrue(os.path.exists(os.path.join(site, "modules.html")))
        self.assertNotIn("__DATA__", page)
        self.assertNotIn("__OWNER__", page)
        self.assertNotIn("__PEER__", page)
        for k in ("meta", "palette", "types", "station", "galaxies", "shared", "comets", "copy"):
            self.assertIn(k, d)
        self.assertEqual(d, json.load(open(os.path.join(site, "galaxy-data.json"))))
        own, peer = d["galaxies"]
        self.assertEqual(own["id"], "alice")
        self.assertEqual(d["meta"]["ownerGalaxy"], "alice")
        self.assertTrue(peer["opaque"])
        self.assertEqual(peer["name"], "Bob")
        self.assertEqual((peer["brain"]["planets"], peer["systems"], peer["cluster"]["devices"]), ([], [], []))
        self.assertNotIn("running", json.dumps(peer))                    # nothing measured about a peer
        self.assertEqual(d["shared"], [])                                 # no lane between galaxies: the station links them
        self.assertEqual(peer["sub"], "peer · via alta-exchange")
        # every installed module is drawn somewhere with its state; core agents are companion stars
        drawn = json.dumps(own)
        for mid in ("ok-mod", "new-mod", "broken-mod", "needy-mod", "paused-mod"):
            self.assertIn('"%s"' % mid, drawn)
        self.assertFalse(any(c.get("core") for c in own["brain"]["companions"]))   # not companion stars any more
        comps = own["brain"]["core"]                                      # their own inner orbit
        self.assertEqual([c["agent"] for c in comps], ["architect", "operator", "reviewer", "guardian"])
        self.assertTrue(all(c["copy"] == "core-agent" and c["element"] for c in comps))
        self.assertLess(own["brain"]["coreOrbit"][0], own["brain"]["orbits"][0][0])      # inside the planets
        F = own["focus"]                                                  # focus geometry: the galaxy fills the screen
        self.assertGreater(F["frame"][2] / F["frame"][3], 1.5)
        self.assertLess(F["brain"]["coreOrbit"][0], F["brain"]["orbits"][0][0])
        self.assertNotIn("architect", d["station"])                       # the Architect is a core star, not the station
        self.assertEqual(d["types"]["exchange"]["label"], "alta-exchange")
        self.assertTrue(all(c["map"].get("mock") for c in comps))         # undefined in the fixture: MAQUETTE
        self.assertIn("counts", d["meta"])
        self.assertGreaterEqual(d["meta"]["counts"]["page_mock"], 1)

    def test_galaxy_drawing_bindings(self):
        # an owner drawing: an element naming a views key takes its modules' state; the rest is MAQUETTE
        views = os.path.join(self.os_repo, "architect")
        os.makedirs(views)
        open(os.path.join(views, "views.yaml"), "w").write(
            "modules:\n  ok-mod: {galaxy: Brief}\n  new-mod: {galaxy: Brief/night}\n  needy-mod: {galaxy: Brief/day}\n")
        drawing = {"meta": {"title": "T", "universe": "U", "universeFrame": [24, 146, 1552, 840]},
                   "galaxies": [{"id": "alice", "name": "Alice", "owner": "Alice", "frame": [36, 178, 654, 650],
                                 "seed": 1, "sizing": {"k": 115, "base": 24}, "dock": [[716, 470], [690, 470]],
                                 "cluster": {"name": "Devices", "x": 140, "y": 300, "r": 52, "devices": ["Pad"]},
                                 "wormhole": {"from": [1, 1], "to": [2, 2], "label": [1, 1]},
                                 "brain": {"id": "alice-brain", "name": "Alice Brain", "x": 412, "y": 420, "sunR": 20,
                                           "orbits": [[56, 28], [92, 46], [128, 64]], "label": {"dx": 0, "dy": -90},
                                           "companionRing": [166, 98], "companions": [],
                                           "planets": [{"name": "Briefs", "o": 0, "a": 0, "views": "Brief",
                                                        "moons": [{"name": "night"}]},
                                                       {"name": "Dream", "o": 1, "a": 90}]},
                                 "systems": [{"id": "co", "key": "Co", "name": "Co", "x": 300, "y": 700, "alloc": 50,
                                              "label": {"side": "left", "dy": 0},
                                              "planets": [{"name": "Sales", "o": 0, "a": 0, "moons": [{"name": "x"}]}]}]}],
                   "peerSlots": []}
        open(os.path.join(self.os_repo, "overlays", "galaxy", "drawing.json"), "w").write(json.dumps(drawing))
        page, d, _ = self.galaxy_build()
        self.assertEqual(len(d["galaxies"]), 1)                            # no peer slot: peer not drawn
        pl = {p["name"]: p for p in d["galaxies"][0]["brain"]["planets"]}
        b = pl["Briefs"]
        self.assertEqual(sorted(m["id"] for m in b["map"]["modules"]), ["needy-mod", "new-mod", "ok-mod"])
        self.assertEqual(b["map"]["state"], "incomplete")                # a problem wins over running
        moons = {m["name"]: m for m in b["moons"]}
        self.assertEqual(moons["night"]["map"]["modules"][0]["id"], "new-mod")
        self.assertEqual(moons["day"]["map"]["modules"][0]["id"], "needy-mod")   # added as a moon
        self.assertTrue(pl["Dream"]["map"]["mock"])                       # no source: MAQUETTE
        co = d["galaxies"][0]["systems"][0]
        self.assertTrue(co["map"]["mock"] and co["planets"][0]["map"]["mock"] and co["planets"][0]["moons"][0]["map"]["mock"])
        self.assertTrue(d["galaxies"][0]["cluster"]["maps"][0]["mock"])
        self.assertIn("Unplaced", pl)                                       # modules with no views row
        self.assertNotIn("views", json.dumps(d["galaxies"][0]["brain"]["planets"][0]))

    def test_core_agent_modules_fold_into_the_star(self):
        # agent-<id> modules and views values ending in /<id> show only in the core star, never as planets
        views = os.path.join(self.os_repo, "architect")
        os.makedirs(views)
        open(os.path.join(views, "views.yaml"), "w").write(
            "modules:\n  ok-mod: {galaxy: Brain/Operator}\n  new-mod: {galaxy: Architect OS}\n")
        page, d, _ = self.galaxy_build()
        b = d["galaxies"][0]["brain"]
        names = json.dumps(b["planets"])
        self.assertNotIn("ok-mod", names)
        self.assertNotIn("new-mod", names)
        core = {c["agent"]: c for c in b["core"]}
        self.assertIn("ok-mod", [m["id"] for m in core["operator"]["map"]["modules"]])
        self.assertIn("new-mod", [m["id"] for m in core["architect"]["map"]["modules"]])

    def test_companion_modules_fold_into_the_companion(self):
        # views "<brain key>/<companion name>" goes to that companion's panel, never to a planet named after the brain
        views = os.path.join(self.os_repo, "architect")
        os.makedirs(views)
        open(os.path.join(views, "views.yaml"), "w").write("modules:\n  ok-mod: {galaxy: Alice Brain/Healer}\n")
        drawing = {"meta": {"title": "T", "universe": "U", "universeFrame": [24, 146, 1552, 840]},
                   "galaxies": [{"id": "alice", "name": "Alice", "owner": "Alice", "frame": [36, 178, 654, 650],
                                 "seed": 1, "sizing": {"k": 115, "base": 24}, "dock": [[716, 470], [690, 470]],
                                 "cluster": {"name": "Devices", "x": 140, "y": 300, "r": 52, "devices": ["Pad"]},
                                 "wormhole": {"from": [1, 1], "to": [2, 2], "label": [1, 1]},
                                 "brain": {"id": "alice-brain", "name": "Alice Brain", "views": "Alice Brain",
                                           "x": 412, "y": 420, "sunR": 20,
                                           "orbits": [[56, 28], [92, 46], [128, 64]], "label": {"dx": 0, "dy": -90},
                                           "companionRing": [166, 98],
                                           "companions": [{"name": "Healer", "a": 0, "sunR": 8, "orbits": [[20, 12]],
                                                           "planets": []}],
                                           "planets": []},
                                 "systems": []}],
                   "peerSlots": []}
        open(os.path.join(self.os_repo, "overlays", "galaxy", "drawing.json"), "w").write(json.dumps(drawing))
        page, d, _ = self.galaxy_build()
        b = d["galaxies"][0]["brain"]
        self.assertNotIn("ok-mod", json.dumps(b["planets"]))
        self.assertNotIn("Alice Brain", [p["name"] for p in b["planets"]])
        self.assertIn("ok-mod", [m["id"] for m in b["companions"][0]["map"]["modules"]])

    def test_page_template_is_generic(self):
        tpl = open(os.path.join(REPO, "views", "galaxy", "site", "galaxy.html")).read()
        self.assertNotIn("/Users/", tpl)
        self.assertNotIn(os.path.expanduser("~"), tpl)
        self.assertIn("/*DATA-START*/const GALAXY = __DATA__;/*DATA-END*/", tpl)
        self.assertIn("__OWNER__", tpl)
        for fn in ("function drawGalaxy(", "function drawSystem(", "function drawStation(", "function drawMaquette(",
                   "function mapHtml("):
            self.assertIn(fn, tpl)                                       # the original page code, plus the badge
        base = open(os.path.join(REPO, "views", "galaxy", "site", "base.json")).read()
        self.assertNotIn("/Users/", base)

    def test_pulsars_from_repo_automations(self):
        # phase 0 of the live Alta Map: the galaxy's pulsars come from the repo's automations export (schedule,
        # module named in MANIFEST), the installed ai.altasystem LaunchAgents and the pulse's failing list, with no
        # legacy collector. Disabled automations and KeepAlive services are not pulsars; no payload text is copied.
        import plistlib, time
        auto = os.path.join(self.os_repo, "automations")
        os.makedirs(auto)
        jobs = [{"id": "a1", "name": "Morning brief", "agentId": "main", "enabled": True,
                 "schedule": {"kind": "cron", "expr": "10 6 * * *", "tz": "UTC"},
                 "payload": {"kind": "agentTurn", "message": "PRIVATE-PAYLOAD"}, "description": "PRIVATE-DESC"},
                {"id": "a2", "name": "Ops watch", "agentId": "operator", "enabled": True,
                 "schedule": {"kind": "every", "everyMs": 300000}},
                {"id": "a3", "name": "Old job", "agentId": "reviewer", "enabled": False,
                 "schedule": {"kind": "cron", "expr": "0 20 * * 0"}}]
        for j in jobs:
            open(os.path.join(auto, j["id"] + ".json"), "w").write(json.dumps(j))
        open(os.path.join(self.os_repo, "MANIFEST.yaml"), "w").write(MANIFEST.replace(
            'ok-mod:      {layer: catalogue, phase: run, check: ["true"], requires: {bins: [sh]}}',
            'ok-mod:      {layer: catalogue, phase: run, check: ["true"], requires: {bins: [sh]}, '
            'automations: [{id: a1, name: "Morning brief"}]}'))
        la = os.path.join(self.tmp, "LaunchAgents")
        os.makedirs(la)
        with open(os.path.join(la, "ai.altasystem.galaxy-status.plist"), "wb") as f:
            plistlib.dump({"Label": "ai.altasystem.galaxy-status", "StartInterval": 900}, f)
        with open(os.path.join(la, "ai.altasystem.daemon.plist"), "wb") as f:
            plistlib.dump({"Label": "ai.altasystem.daemon", "KeepAlive": True}, f)
        st = os.path.join(self.tmp, "status.json")
        open(st, "w").write(json.dumps({"ts_s": time.time() - 60,
                                        "vitals": {"automations": {"failing": ["Ops watch"], "overdue": []}}}))
        self.env.update(ALTA_LIFECYCLE_STATUS=st, ALTA_LAUNCHAGENTS_DIR=la)
        m = self.collect("--os-repo", self.os_repo, "--no-checks")
        a = {x["id"]: x for x in m["automations"]}
        self.assertEqual(sorted(a), ["a1", "a2", "a3", "ai.altasystem.galaxy-status"])
        self.assertEqual((a["a1"]["module"], a["a1"]["period_s"], a["a1"]["times"]), ("ok-mod", 86400, ["06:10"]))
        self.assertEqual((a["a2"]["state"], a["a2"]["period_s"], a["a2"]["prov"]), ("error", 300, "measured"))
        self.assertEqual(a["a3"]["state"], "idle")
        self.assertEqual(a["ai.altasystem.galaxy-status"]["period_s"], 900)
        page, d, site = self.galaxy_build()
        pul = {p["id"]: p for p in d["live"]["pulsars"]}
        self.assertEqual(sorted(pul), ["auto:a1", "auto:a2", "auto:ai.altasystem.galaxy-status"])
        self.assertEqual((pul["auto:a1"]["module"], pul["auto:a2"]["agent"], pul["auto:a2"]["state"]),
                         ("ok-mod", "operator", "error"))
        self.assertIn("06:10 daily", pul["auto:a1"]["desc"])
        self.assertEqual(d["meta"]["counts"]["pulsars"], 3)
        for name in ("index.html", "galaxy-data.json"):
            text = open(os.path.join(site, name), encoding="utf-8").read()
            self.assertNotIn("PRIVATE-", text)
        self.assertNotIn("PRIVATE-", json.dumps(m))
        self.assertIn("pulsarHost", page)

    def test_pulsars_from_gateway_on_fresh_install(self):
        # a fresh install has no automations export in the OS repo: the Gateway's list (every page) is the source.
        # Its copy wins over the repo's on id, its run record gives the state, the MANIFEST names the module by name,
        # and nothing but id, name, enabled, agentId, schedule and state is kept.
        import time
        bindir = os.path.join(self.tmp, "bin")
        os.makedirs(bindir)
        now = int(time.time() * 1000)
        p1 = {"jobs": [{"id": "g1", "name": "Daemon \u00b7 rhythm", "agentId": "main", "enabled": True,
                        "schedule": {"kind": "every", "everyMs": 1800000}, "payload": {"message": "PRIVATE-PAYLOAD"},
                        "state": {"consecutiveErrors": 0, "lastRunStatus": "ok", "nextRunAtMs": now + 60000}}],
              "offset": 0, "limit": 1, "hasMore": True, "nextOffset": 1, "total": 2}
        p2 = {"jobs": [{"id": "g2", "name": "Memory Dreaming", "agentId": "main", "enabled": True,
                        "description": "PRIVATE-DESC", "schedule": {"kind": "cron", "expr": "0 3 * * *"},
                        "state": {"consecutiveErrors": 2, "lastRunStatus": "error"}}],
              "offset": 1, "limit": 1, "hasMore": False, "total": 2}
        open(os.path.join(bindir, "p1.json"), "w").write(json.dumps(p1))
        open(os.path.join(bindir, "p2.json"), "w").write(json.dumps(p2))
        oc = os.path.join(bindir, "openclaw")
        open(oc, "w").write('#!/bin/sh\ncase "$1" in automations) cat "%s/p1.json";; gateway) cat "%s/p2.json";; '
                            '*) exit 3;; esac\n' % (bindir, bindir))
        os.chmod(oc, 0o755)
        open(os.path.join(self.os_repo, "MANIFEST.yaml"), "w").write(MANIFEST.replace(
            'ok-mod:      {layer: catalogue, phase: run, check: ["true"], requires: {bins: [sh]}}',
            'ok-mod:      {layer: catalogue, phase: run, check: ["true"], requires: {bins: [sh]}, '
            'automations: [{name: "Memory Dreaming"}]}'))
        self.env.pop("ALTA_AUTOMATIONS_LIST")
        self.env.update(ALTA_OPENCLAW_BIN=oc, ALTA_LAUNCHAGENTS_DIR=os.path.join(self.tmp, "none"))
        m = self.collect("--os-repo", self.os_repo, "--no-checks")
        a = {x["id"]: x for x in m["automations"]}
        self.assertEqual(sorted(a), ["g1", "g2"])
        self.assertEqual((a["g1"]["period_s"], a["g1"]["state"], a["g1"]["prov"]), (1800, "ok", "measured"))
        self.assertEqual((a["g2"]["module"], a["g2"]["state"], a["g2"]["times"]), ("ok-mod", "error", ["03:00"]))
        cache = os.path.join(self.env["ALTA_MAP_HOME"], "automations-live.json")
        self.assertTrue(os.path.exists(cache))
        page, d, site = self.galaxy_build()
        self.assertEqual(sorted(p["id"] for p in d["live"]["pulsars"]), ["auto:g1", "auto:g2"])
        for text in (json.dumps(m), open(cache).read(), open(os.path.join(site, "galaxy-data.json")).read()):
            self.assertNotIn("PRIVATE-", text)

    def test_cheng_signals(self):
        # cheng = the controller holds a lot AND the controlled side stalls, both measured over 7 days; one signal
        # alone is a strict-but-useful control (ok); a missing journal is `unmeasured`; only counts leave the journals.
        sys.path.insert(0, os.path.join(REPO, "views", "galaxy"))
        import lens_data
        from datetime import datetime
        now = 1796300000
        life, rev = os.path.join(self.tmp, "life"), os.path.join(self.tmp, "rev")
        os.makedirs(os.path.join(life, "guardian"))
        with open(os.path.join(life, "pulse.jsonl"), "w") as f:
            for i in range(20):
                f.write(json.dumps({"ts_s": now - i * 900, "anomalies": ["ram-low(8%)"] if i < 10 else [],
                                    "vitals": {"heavy": ["build"] if i < 4 else []},
                                    "escalation": {"budget": {"over": i < 8}}}) + "\n")
            f.write(json.dumps({"ts_s": now - 9 * 86400, "anomalies": ["old"], "escalation": {"budget": {"over": True}}}) + "\n")
        with open(os.path.join(life, "guardian", "actions.jsonl"), "w") as f:
            f.write(json.dumps({"ts": "2026-12-01T10:00:00+0700", "verb": "defer", "marker": "PROPOSED",
                                "reason": "PRIVATE-REASON"}) + "\n")
        autos = [{"enabled": True, "agent": "operator", "state": "error", "name": "Ops"},
                 {"enabled": True, "agent": "main", "state": "ok", "name": "Dreaming"}]
        act = {"branches": [{"name": "build/a", "at": "2026-11-20T10:00:00+00:00"},
                            {"name": "build/b", "at": "2026-11-21T10:00:00+00:00"}], "merges_7d": 0}
        c = lens_data.control_signals(life, rev, act, autos, now_s=now)
        P = {(p["controller"], p["controlled"]): p for p in c["pairs"]}
        self.assertEqual(c["pulses"], 20)
        self.assertEqual(P[("Water", "Fire")]["state"], "cheng")          # 8/20 over budget, Operator job failing
        self.assertEqual(P[("Water", "Fire")]["pressure"]["value"], 0.4)
        self.assertEqual(P[("Metal", "Wood")]["state"], "cheng")          # 2 branches > 3 days, no merge in 7 days
        self.assertEqual(P[("Wood", "Earth")]["state"], "ok")             # heavy + low RAM 4 times, memory jobs fine
        self.assertEqual(P[("Fire", "Metal")]["state"], "unmeasured")     # no reviewer state dir
        self.assertEqual(P[("Earth", "Water")]["state"], "unmeasured")
        self.assertNotIn("PRIVATE-", json.dumps(c))
        os.makedirs(rev)
        for i in (1, 2, 3, 4, 5):
            os.makedirs(os.path.join(rev, datetime.fromtimestamp(now - i * 86400).strftime("%Y-%m-%d")))
        c = lens_data.control_signals(life, rev, act, autos, now_s=now, cfg={"busy_share": 0.9})
        P = {(p["controller"], p["controlled"]): p for p in c["pairs"]}
        self.assertEqual((P[("Fire", "Metal")]["state"], P[("Fire", "Metal")]["stagnation"]["value"]), ("ok", 2))
        # a detached engine checkout: no build branch, no merge -> nothing held, not a stall
        c = lens_data.control_signals(life, rev, {"branches": [], "merges_7d": 0}, autos, now_s=now)
        mw = [p for p in c["pairs"] if p["controller"] == "Metal"][0]
        self.assertEqual((mw["state"], mw["stagnation"]["value"], mw["stagnation"]["over"]), ("ok", 0, False))
        c = lens_data.control_signals(os.path.join(self.tmp, "none"), rev, {}, [], now_s=now)
        self.assertEqual({p["state"] for p in c["pairs"]}, {"unmeasured"})

    def test_cheng_on_body_lens(self):
        # the live map carries the cheng signals; the Body lens marks the watch row of a measured cheng pair
        import time
        life = self.env["ALTA_LIFE_DIR"]
        os.makedirs(life)
        with open(os.path.join(life, "pulse.jsonl"), "w") as f:
            for i in range(8):
                f.write(json.dumps({"ts_s": int(time.time()) - i * 900, "anomalies": [],
                                    "escalation": {"budget": {"over": True}}}) + "\n")
        lst = os.path.join(self.tmp, "list.json")
        open(lst, "w").write(json.dumps({"jobs": [{"id": "o1", "name": "Ops", "agentId": "operator", "enabled": True,
                                                   "schedule": {"kind": "every", "everyMs": 600000},
                                                   "state": {"consecutiveErrors": 3}}]}))
        self.env["ALTA_AUTOMATIONS_LIST"] = lst
        views = os.path.join(self.os_repo, "architect")
        os.makedirs(views)
        open(os.path.join(views, "views.yaml"), "w").write(textwrap.dedent("""\
            holders:
              run: {element: Fire, holder: "operator", watched_by: {controller: {element: Water, who: "g"}, mother: {element: Wood, who: "a"}}}
            """))
        page, d, site = self.galaxy_build()
        rc, out, err = run("live", "--json", "--alta-root", self.root, env=self.env)
        self.assertEqual(rc, 0, err)
        b = json.loads(out)["body"]
        self.assertEqual([p["state"] for p in b["control"]["pairs"] if p["controller"] == "Water"], ["cheng"])
        self.assertEqual([i["kind"] for c in b["checks"] for i in c["issues"]], ["cheng"])
        self.assertIn("Control strength", open(os.path.join(site, "body.html"), encoding="utf-8").read())

    def test_live_map_and_lens_pages(self):
        # phase 1-3: build writes the Body and Cycles pages next to the galaxy; `live --json` returns the galaxy, body
        # and cycles data with the same structure version as the pages on disk; a new automation changes the version
        # and `live --write` rewrites the pages so a reload shows it.
        auto = os.path.join(self.os_repo, "automations")
        os.makedirs(auto)
        job = {"id": "b1", "name": "Night job", "agentId": "operator", "enabled": True,
               "schedule": {"kind": "cron", "expr": "0 3 * * *"}}
        open(os.path.join(auto, "b1.json"), "w").write(json.dumps(job))
        views = os.path.join(self.os_repo, "architect")
        os.makedirs(views)
        open(os.path.join(views, "views.yaml"), "w").write(textwrap.dedent("""\
            modules:
              ok-mod: {galaxy: Brief, organ: voice, cycle: {element: Metal, slot: "05-07 + 21-23"}, why: "w"}
            holders:
              run: {element: Fire, holder: "operator", watched_by: {controller: {element: Metal, who: "x"}, mother: {element: Water, who: "y"}}}
            """))
        page, d, site = self.galaxy_build()
        for name in ("body.html", "cycles.html"):
            text = open(os.path.join(site, name), encoding="utf-8").read()
            self.assertNotIn("__DATA__", text)
            self.assertNotIn("__OWNER__", text)
        rc, out, err = run("live", "--json", "--alta-root", self.root, env=self.env)
        self.assertEqual(rc, 0, err)
        L = json.loads(out)
        self.assertEqual(L["version"], d["meta"]["structVersion"])
        self.assertNotIn("written", L)
        b = L["body"]
        mods = {m["id"]: m for m in b["modules"]}
        self.assertEqual((mods["ok-mod"]["phase"], mods["ok-mod"]["organ"]), ("Metal", "voice"))
        kinds = sorted(i["kind"] for c in b["checks"] for i in c["issues"])
        self.assertEqual(kinds, ["mismatch", "wu"])        # Fire controls Metal (reversed), Water is not Fire's mother
        self.assertIn("not health advice", b["disclaimer"])
        c = L["cycles"]
        self.assertEqual([t["times"] for t in c["timed"]], [["03:00"]])
        self.assertEqual({m["id"]: m["slots"] for m in c["modules"]}["ok-mod"], [5, 21])
        self.assertEqual(len(c["slots"]), 12)
        job2 = dict(job, id="b2", name="Second job")
        open(os.path.join(auto, "b2.json"), "w").write(json.dumps(job2))
        rc, out, err = run("live", "--json", "--write", "--alta-root", self.root, env=self.env)
        self.assertEqual(rc, 0, err)
        L2 = json.loads(out)
        self.assertNotEqual(L2["version"], L["version"])
        self.assertTrue(L2.get("written"))
        self.assertEqual(json.load(open(os.path.join(site, "galaxy-data.json")))["meta"]["structVersion"], L2["version"])

    def test_orphans_gauge_and_versions(self):
        # Galaxy: an automation of an archived module and one whose agent does not exist are orphans, a held one is
        # not; Body: the gauge counts them; Cycles: the version comes from the ritual records with its seeds.
        open(os.path.join(self.os_repo, "MANIFEST.yaml"), "a").write(
            "  old-mod:     {layer: catalogue, phase: archived, automations: [{id: a1}]}\n"
            "  held-mod:    {layer: catalogue, phase: run, automations: [{id: a3}]}\n")
        auto = os.path.join(self.os_repo, "automations")
        os.makedirs(auto)
        for j in ({"id": "a1", "name": "Old digest", "agentId": "operator"},
                  {"id": "a2", "name": "Ghost sync", "agentId": "ghost-agent"},
                  {"id": "a3", "name": "Held job", "agentId": "operator"},
                  {"id": "a4", "name": "Default agent job"}):
            open(os.path.join(auto, j["id"] + ".json"), "w").write(json.dumps(
                dict(j, enabled=True, schedule={"kind": "cron", "expr": "0 4 * * *"})))
        rdir = os.path.join(self.tmp, "rhythms")
        os.makedirs(rdir)
        with open(os.path.join(rdir, "records.jsonl"), "w") as f:
            f.write(json.dumps({"ritual": "cleanup", "unix": 1, "at": "2026-11-23", "summary": "1 ending",
                                "seeds": ["retire the old digest"]}) + "\n")
            f.write(json.dumps({"ritual": "planning", "unix": 2, "at": "2026-12-01"}) + "\n")
        self.env["ALTA_RHYTHM_DIR"] = rdir
        page, d, site = self.galaxy_build()
        orph = {p["id"]: p.get("orphan") for p in d["live"]["pulsars"]}
        self.assertIn("archived", orph["auto:a1"])
        self.assertIn("ghost-agent", orph["auto:a2"])
        self.assertIsNone(orph["auto:a3"])
        self.assertIsNone(orph["auto:a4"])          # no agent id: the default agent holds it
        self.assertEqual(d["meta"]["counts"]["orphans"], 2)
        rc, out, err = run("live", "--json", "--alta-root", self.root, env=self.env)
        self.assertEqual(rc, 0, err)
        L = json.loads(out)
        g = L["body"]["imbalance"]
        self.assertEqual(sum(1 for i in g["items"] if i["kind"] == "orphan"), 2)
        self.assertEqual(g["total"], round(sum(i["weight"] for i in g["items"]), 1))
        self.assertIn(g["zone"], ("calm", "tense", "out of balance"))
        v = L["cycles"]["rhythm"]["versions"]
        self.assertEqual((v["current"], v["seeds"], v["phase"]["holling"]), ("v1.1", ["retire the old digest"], "alpha"))
        for name in ("index.html", "body.html", "cycles.html"):
            text = open(os.path.join(site, name), encoding="utf-8").read().lower().replace("watch matrix", "") \
                .replace("watch-matrix", "")                         # the older name of the holders table
            for w in ("matrix", "neo", "morpheus", "zion", "oracle", "red pill", "blue pill", "agent smith"):
                self.assertNotRegex(text, r"\b%s\b" % w, "%s names the film" % name)

    def test_cron_periods(self):
        import importlib.machinery, importlib.util
        ld = importlib.machinery.SourceFileLoader("alta_map_tool", TOOL)
        mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("alta_map_tool", ld))
        ld.exec_module(mod)
        self.assertEqual(mod.cron_period("30 6 * * *"), (86400, ["06:30"]))
        self.assertEqual(mod.cron_period("0 20 * * 0"), (604800, None))
        self.assertEqual(mod.cron_period("*/10 6-9 * * *")[0], 3600)
        self.assertEqual(mod.cron_period("0 18 1 * *")[0], 2630016)
        self.assertEqual(mod.cron_period("not cron"), (None, None))
        self.assertEqual(mod.launchagent_schedule({"StartCalendarInterval": {"Hour": 1, "Minute": 0}}), (86400, ["01:00"]))
        self.assertEqual(mod.launchagent_schedule({"KeepAlive": True}), (None, None))
        self.assertEqual(mod.human_period(300), "every 5 min")

    def test_clean_mac_no_overlays(self):
        # card 6c896b76: a clean Mac installed from the Engine has no overlays/galaxy/ at all (no drawing.json,
        # layout.toml or pending.toml). alta-map build still renders the galaxy page from base.json, at the default
        # path under the (fake) HOME, with no owner string of the reference system and no error for the missing files.
        shutil.rmtree(os.path.join(self.os_repo, "overlays"))
        self.write_system_toml('owner = "tester"\nos_repo = "%s"\n' % self.os_repo)
        env = dict(self.env, ALTA_MAP_HOME="")                         # the job's default output folder
        rc, out, err = run("build", "--no-checks", env=env)
        self.assertEqual(rc, 0, out + err)
        share = os.path.join(self.tmp, ".local", "share", "galaxy")
        site = os.path.join(share, "site")
        page = open(os.path.join(site, "index.html"), encoding="utf-8").read()
        d = self.page_data(page)
        self.assertNotIn("__DATA__", page)
        self.assertEqual(d["galaxies"][0]["id"], "tester")             # generic layout, the local owner's galaxy
        m = json.load(open(os.path.join(share, "system-map.json")))
        self.assertEqual(m["notes"]["fail"], [])
        for msg in m["notes"]["warn"] + (out + err).splitlines():
            self.assertNotRegex(msg.lower(), r"layout\.toml|pending\.toml|drawing\.json|traceback|error")
        self.assertNotIn("WARN", out + err)                            # no legacy folder named: nothing to warn about
        words = owner_words()
        self.assertIn("/users/", words)
        for name in ("index.html", "galaxy-data.json", "modules.html"):
            text = open(os.path.join(site, name), encoding="utf-8").read().lower()
            for w in words:
                self.assertNotIn(w, text, "%s holds an owner string of the reference drawing" % name)

    def test_secret_values_never_read(self):
        src = open(TOOL).read()
        self.assertNotIn('"-w"', src)
        self.assertNotIn('"-g"', src)


if __name__ == "__main__":
    unittest.main(verbosity=1)
