#!/usr/bin/env python3
"""Unit tests for the rhythms clock: lib/alta_rhythm.py, scripts/run/alta-rhythm and the trigger of the automation
"Daemon · rhythm" (templates/automations/rhythms/ritual.trigger.js, run with node when it is installed).

Offline, temp dirs only. Reference instants come from an independent ephemeris (PyEphem 4.2, VSOP87 and ELP).
Run: python3 -m unittest discover -s tests -p 'test_alta_rhythm.py' -v   (from the repo root)"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import timezone

REPO = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
sys.path.insert(0, os.path.join(REPO, "lib"))
import alta_rhythm as R  # noqa: E402

CLI = os.path.join(REPO, "scripts", "run", "alta-rhythm")
TRIGGER = os.path.join(REPO, "templates", "automations", "rhythms", "ritual.trigger.js")
UTC = timezone.utc
NEW_MOON = 1796777506          # 2026-12-09 00:51 UTC
WINTER_SOLSTICE = 1797886199   # 2026-12-21 20:50 UTC
MOON_REF = [("new", 947182419), ("first-quarter", 947856852), ("full", 948429627), ("last-quarter", 949046202),
            ("new", NEW_MOON), ("first-quarter", 1797486156), ("full", 1813365854), ("new", 2531608820)]
SUN_REF = [("march", 953537717), ("june", 1782030271), ("september", 1790121909), ("december", WINTER_SOLSTICE),
           ("december", 1829443313), ("june", 2507838416)]


class Astronomy(unittest.TestCase):
    def test_lunar_phases_within_two_minutes(self):
        for kind, ref in MOON_REF:
            ev = [e for e in R.moon_events(ref - 3 * 86400, ref + 3 * 86400) if e["kind"] == kind]
            self.assertTrue(ev, kind)
            self.assertLess(min(abs(e["at"] - ref) for e in ev), 120, f"{kind} {ref}")

    def test_equinoxes_and_solstices_within_two_minutes(self):
        for kind, ref in SUN_REF:
            ev = [e for e in R.solar_events(ref - 3 * 86400, ref + 3 * 86400) if e["kind"] == kind]
            self.assertTrue(ev, kind)
            self.assertLess(min(abs(e["at"] - ref) for e in ev), 120, f"{kind} {ref}")

    def test_lunation_number_and_illumination(self):
        m = R.moon_at(NEW_MOON + 3600)
        self.assertEqual(m["lunation"], 1286)            # Brown's lunation number of the December 2026 new moon
        self.assertLess(m["illumination"], 0.01)
        self.assertGreater(R.illumination(948429627), 0.99)

    def test_hemispheres_swap_the_seasons(self):
        self.assertEqual(R.season_at(WINTER_SOLSTICE + 86400, "north")["name"], "winter")
        self.assertEqual(R.season_at(WINTER_SOLSTICE + 86400, "south")["name"], "summer")
        s = R.season_at(WINTER_SOLSTICE - 86400, "north", 18)
        self.assertTrue(s["earth"]["active"])
        self.assertEqual(s["mode_hint"], "prod")


class Calendar(unittest.TestCase):
    def test_every_ritual_has_its_skill_and_order(self):
        self.assertEqual(R.RITUAL_ORDER, ["planning", "checkin", "scorecard", "cleanup", "quarterly", "charter"])
        for rid, r in R.RITUALS.items():
            self.assertEqual(r["skill"], f"rhythm-{rid}")
            self.assertTrue(r["name"] and r["does"] and r["sky"] and r["inspiration"])

    def test_every_ritual_has_its_runbook(self):
        # What the pages show inside a checkpoint: reads, rules, gives, and one example run with one question.
        self.assertEqual(set(R.RUNBOOK), set(R.RITUAL_ORDER))
        for rid in R.RITUAL_ORDER:
            r = R.RITUALS[rid]
            self.assertGreaterEqual(len(r["reads"]), 3, rid)
            self.assertGreaterEqual(len(r["rules"]), 2, rid)
            self.assertTrue(r["gives"].startswith("a note"), rid)
            ex = r["example"]
            self.assertTrue(1 <= len(ex["cards"]) <= 3, rid)
            self.assertTrue(all(c.startswith(r["name"] + " · ") for c in ex["cards"]), rid)
            self.assertTrue(ex["note"] and ex["question"].endswith("?"), rid)
            text = json.dumps(r, ensure_ascii=False)
            self.assertNotIn("\u2014", text, rid)

    def test_event_ids_carry_the_utc_date_and_tech_title_first(self):
        ev = R.events(NEW_MOON - 3600, NEW_MOON + 3600)
        e = [x for x in ev if x["kind"] == "moon"][0]
        self.assertEqual(e["id"], "moon-new-2026-12-09")
        self.assertEqual(e["title"], "Planning")
        self.assertTrue(e["label"].startswith("Planning · "))
        self.assertEqual(e["rituals"], ["planning"])

    def test_winter_solstice_holds_quarterly_then_charter(self):
        ev = [e for e in R.events(WINTER_SOLSTICE - 60, WINTER_SOLSTICE + 60) if e["kind"] == "season"]
        self.assertEqual(ev[0]["rituals"], ["quarterly", "charter"])
        ev = [e for e in R.events(1790121909 - 60, 1790121909 + 60, "north") if e["kind"] == "season"]
        self.assertEqual(ev[0]["rituals"], ["quarterly"])
        ev = [e for e in R.events(1782030271 - 60, 1782030271 + 60, "south") if e["kind"] == "season"]
        self.assertEqual(ev[0]["rituals"], ["quarterly", "charter"])   # June solstice: winter in the south

    def test_due_today_and_for_36_hours_only(self):
        ids = lambda t: [e["id"] for e in R.due(t, UTC, "north", 18, 36)]   # noqa: E731
        self.assertIn("moon-first-quarter-2026-12-17", ids(1797486156 - 3 * 3600))   # same local date, before the instant
        self.assertNotIn("moon-new-2026-12-09", ids(NEW_MOON - 3600))   # the evening before (UTC): not yet
        self.assertIn("moon-new-2026-12-09", ids(NEW_MOON + 30 * 3600))  # a Mac asleep on the day
        self.assertNotIn("moon-new-2026-12-09", ids(NEW_MOON + 3 * 86400))

    def test_window_per_ritual(self):
        w = R.window("planning", NEW_MOON + 3600, UTC, event_id="moon-new-2026-12-09")
        self.assertEqual(w["event"]["id"], "moon-new-2026-12-09")
        self.assertAlmostEqual(w["until"], NEW_MOON, delta=1)
        self.assertAlmostEqual((w["until"] - w["since"]) / 86400, 29.7, delta=0.5)   # the cycle the new moon closes
        w = R.window("checkin", 1797486156 + 3600, UTC)
        self.assertEqual(w["event"]["id"], "moon-first-quarter-2026-12-17")
        self.assertAlmostEqual(w["since"], NEW_MOON, delta=120)                     # the current cycle
        w = R.window("quarterly", WINTER_SOLSTICE + 3600, UTC)
        self.assertAlmostEqual(w["since"], 1790121909, delta=120)                   # the quarter that ends
        w = R.window("charter", WINTER_SOLSTICE + 3600, UTC)
        self.assertAlmostEqual((w["until"] - w["since"]) / 86400, 365.2, delta=1)   # the year
        w = R.window("planning", NEW_MOON + 10 * 86400, UTC, event_id="manual-2026-12-19")
        self.assertIsNone(w["event"])
        self.assertAlmostEqual(w["since"], NEW_MOON, delta=120)                     # on request: the cycle so far
        w = R.window("planning", NEW_MOON + 3600, UTC, event_id="moon-full-2026-11-24")
        self.assertTrue(w["unknown"])
        self.assertIsNone(w["event"])

    def test_now_is_tech_first(self):
        n = R.now(NEW_MOON + 5 * 86400, UTC, R.load_config("/nonexistent"))
        keys = list(n)
        self.assertLess(keys.index("cycle"), keys.index("moon"))
        self.assertLess(keys.index("quarter"), keys.index("season"))
        self.assertEqual(n["cycle"]["number"], 1286)
        self.assertEqual(n["cycle"]["next"]["name"], "Check-in")
        self.assertNotIn("moon", R.line(n).split(" · ")[1])

    def test_ics_is_a_valid_calendar(self):
        text = R.ics(1796000000, 1800000000, UTC, "north", 18, stamp="20261202T000000Z")
        self.assertTrue(text.startswith("BEGIN:VCALENDAR\r\n"))
        self.assertTrue(text.rstrip().endswith("END:VCALENDAR"))
        self.assertTrue(all(len(ln.encode()) <= 75 for ln in text.split("\r\n")))
        self.assertIn("SUMMARY:Planning · new moon", text)


class Cli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="rhythm-test-")
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("ALTA_")}
        self.env.update(HOME=self.tmp, ALTA_RHYTHM_DIR=os.path.join(self.tmp, "state"),
                        ALTA_LIFECYCLE_DIR=os.path.join(self.tmp, "life"),
                        ALTA_SYSTEM_TOML=os.path.join(self.tmp, "system.toml"))
        os.makedirs(os.path.join(self.tmp, "core", "overlays", "rhythms"))
        with open(self.env["ALTA_SYSTEM_TOML"], "w") as f:
            f.write(f'owner = "testowner"\nos_repo = "{self.tmp}/core"\n')
        self.skills = os.path.join(self.tmp, "skills")
        os.makedirs(os.path.join(self.skills, "rhythm-planning"))
        with open(os.path.join(self.skills, "rhythm-planning", "SKILL.md"), "w") as f:
            f.write("---\nname: rhythm-planning\n---\n")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_cli(self, *args, ok=True):
        p = subprocess.run([sys.executable, CLI, "--tz", "UTC", *args], capture_output=True, text=True, env=self.env,
                           timeout=60)
        if ok:
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        return p

    def test_due_pending_then_done_after_record(self):
        at = str(NEW_MOON + 3600)
        d = json.loads(self.run_cli("due", "--json", "--at", at, "--skills-dir", self.skills).stdout)
        e = [x for x in d["due"] if x["id"] == "moon-new-2026-12-09"][0]
        self.assertEqual(e["pending"], ["rhythm-planning"])
        d = json.loads(self.run_cli("due", "--json", "--at", at, "--skills-dir", self.tmp + "/none").stdout)
        self.assertEqual(d["due"][0]["missing"], ["rhythm-planning"])
        self.assertIn("OK record planning", self.run_cli("record", "rhythm-planning", "moon-new-2026-12-09",
                                                          "--summary", "test").stdout)
        d = json.loads(self.run_cli("due", "--json", "--at", at, "--skills-dir", self.skills).stdout)
        self.assertEqual(d["due"][0]["pending"], [])
        self.assertTrue(d["due"][0]["rituals"][0]["done"])
        self.assertEqual(self.run_cli("record", "planning", "../x", ok=False).returncode, 2)

    def test_context_gives_the_owner_label_overlays_and_period(self):
        c = json.loads(self.run_cli("context", "planning", "--json", "--at", str(NEW_MOON + 3600),
                                    "--event", "moon-new-2026-12-09").stdout)
        self.assertEqual(c["wait_label"], "wait:testowner")
        self.assertEqual(c["boards"], {"agents": "default", "owner": "testowner"})
        self.assertEqual([os.path.basename(o["path"]) for o in c["overlays"]], ["rhythms.md", "rhythm-planning.md"])
        self.assertEqual(c["event_id"], "moon-new-2026-12-09")
        self.assertTrue(c["note"].endswith("/2026-12-09-planning.md"))
        self.assertTrue(c["since"].startswith("2026-11-09"))
        c = json.loads(self.run_cli("context", "cleanup", "--json", "--at", str(NEW_MOON + 3600)).stdout)
        self.assertTrue(c["event_id"].startswith("manual-"))
        self.assertEqual(self.run_cli("context", "nope", ok=False).returncode, 2)

    def test_context_without_owner_config_warns(self):
        os.remove(self.env["ALTA_SYSTEM_TOML"])
        c = json.loads(self.run_cli("context", "scorecard", "--json").stdout)
        self.assertIsNone(c["wait_label"])
        self.assertTrue(any("no owner core repo" in w for w in c["warnings"]))

    def test_measure_reads_the_pulse_log(self):
        os.makedirs(self.env["ALTA_LIFECYCLE_DIR"])
        t0 = NEW_MOON
        with open(os.path.join(self.env["ALTA_LIFECYCLE_DIR"], "pulse.jsonl"), "w") as f:
            for i in range(10):
                if i in (4, 5, 6):
                    continue
                v = {"mem_free_pct": 10 if i == 2 else 50, "disk_free_pct": 40, "heavy": ["a", "b"] if i == 3 else [],
                     "gateway_ok": True, "build_modules": 2}
                f.write(json.dumps({"ts_s": t0 + i * 3600, "exit": 0, "vitals": v,
                                    "anomalies": ["ram-low(10%)"] if i == 2 else []}) + "\n")
            f.write("garbage\n")
        m = json.loads(self.run_cli("measure", "--json", "--since", str(t0), "--until", str(t0 + 86400)).stdout)
        self.assertEqual((m["samples"], m["gaps_over_2h"], m["ram_low"], m["heavy_overlap"]), (7, 1, 1, 1))
        self.assertEqual(m["anomalies"], {"ram-low": 1})
        self.assertEqual(m["build_modules_max"], 2)

    def test_pages_render_with_one_script_and_no_marker_left(self):
        out = os.path.join(self.tmp, "site")
        self.run_cli("pages", "--dir", out, "--no-local")
        for name in ("rhythms.html", "universe.html"):
            with open(os.path.join(out, name), encoding="utf-8") as f:
                html = f.read()
            self.assertNotIn("__DATA__", html)
            self.assertEqual(html.count("<script>"), 1)
            self.assertIn("const SKY = {", html)


@unittest.skipUnless(shutil.which("node"), "node not installed: trigger cases not run")
class Trigger(unittest.TestCase):
    HARNESS = r"""
import fs from 'node:fs';
const [,, file, out, stateJson, nowMs] = process.argv;
const body = fs.readFileSync(file, 'utf8').replaceAll('{{home}}', '/nonexistent');
const realNow = Date.now; Date.now = () => Number(nowMs);
const fn = new (Object.getPrototypeOf(async function(){}).constructor)('trigger', 'exec', body);
try { console.log(JSON.stringify(await fn({state: JSON.parse(stateJson)}, async () => ({aggregated: out})))); }
catch (e) { console.log(JSON.stringify({error: String(e.message)})); }
"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="rhythm-trigger-")
        self.harness = os.path.join(self.tmp, "run.mjs")
        with open(self.harness, "w") as f:
            f.write(self.HARNESS)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def fire(self, due, state, now_ms):
        out = json.dumps({"date": "2026-12-09", "line": "Wednesday · build · cycle day 0", "due": due})
        p = subprocess.run(["node", self.harness, TRIGGER, "noise " + out, json.dumps(state), str(now_ms)],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)

    def test_fires_once_retries_once_after_six_hours_then_stops(self):
        due = [{"id": "moon-new-2026-12-09", "label": "Planning · new moon", "at": "2026-12-09T01:51+01:00",
                "pending": ["rhythm-planning"], "missing": []}]
        t = 1796800000000
        r = self.fire(due, {}, t)
        self.assertTrue(r["fire"])
        self.assertIn("- rhythm-planning for moon-new-2026-12-09 (Planning · new moon, 2026-12-09T01:51+01:00)", r["message"])
        self.assertTrue(r["message"].startswith("RHYTHM 2026-12-09 ("))
        r2 = self.fire(due, r["state"], t + 3600000)
        self.assertFalse(r2["fire"])                              # fired an hour ago: wait
        r3 = self.fire(due, r2["state"], t + 7 * 3600000)
        self.assertTrue(r3["fire"])                               # no record after 6 h: one more try
        r4 = self.fire(due, r3["state"], t + 14 * 3600000)
        self.assertFalse(r4["fire"])                              # twice is enough: left to the owner

    def test_quiet_without_pending_and_says_which_skill_is_missing(self):
        due = [{"id": "moon-new-2026-12-09", "label": "Planning · new moon", "at": "x", "pending": [],
                "missing": ["rhythm-planning"]}]
        r = self.fire(due, {}, 1796800000000)
        self.assertFalse(r["fire"])
        self.assertIn("no-skill rhythm-planning", r["state"]["last"])
        self.assertFalse(self.fire([], {}, 1796800000000)["fire"])

    def test_unreadable_output_is_an_error(self):
        p = subprocess.run(["node", self.harness, TRIGGER, "no json here", "{}", "1796800000000"],
                           capture_output=True, text=True, timeout=60)
        self.assertIn("alta-rhythm due unreadable", json.loads(p.stdout)["error"])


if __name__ == "__main__":
    unittest.main()
