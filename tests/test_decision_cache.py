#!/usr/bin/env -S /opt/homebrew/bin/python3 -I
"""Unit tests for scripts/run/decision-cache.py (fixture registries in a temp dir, no network, no writes outside it).

Run: /opt/homebrew/bin/python3 -I -m unittest discover -s tests -p 'test_decision_cache.py' -v   (from the repo root)
  or: tests/test_decision_cache.py"""
import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
SCRIPT = os.path.join(REPO, "scripts", "run", "decision-cache.py")
spec = importlib.util.spec_from_file_location("decision_cache", SCRIPT)
dc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dc)

TODAY = "2026-11-24"
RULES = "# Rules\n\n## R-015 Legal sources\n- Rule: x\n\n## R-016 RAM headroom\n- Rule: y\n"


def entry(eid, *, decided="2026-11-24", ttl=30, expires="2026-12-24", pointers="[]", constraints='["R-016"]',
          extra=""):
    def lit(v):
        return v if (v[:1].isdigit() or v.startswith('"')) else f'"{v}"'
    return textwrap.dedent(f"""
        [[decision]]
        id = "{eid}"
        scope = {{ agent = "main", module = "m", stage = "s" }}
        question = "Which thing for {eid}?"
        choice = "model-a"
        fallback = "model-b"
        pointers = {pointers}
        criteria = ["quality"]
        constraints = {constraints}
        watch_tags = ["tag-{eid}"]
        evidence = []
        decided_at = {lit(decided)}
        decided_by = "{{OWNER_NAME}}, test"
        ttl_days = {ttl}
        expires_at = {lit(expires)}
        owner = "main"
        review_status = "cached"
        budget_usd = 10
        candidates = []
        history = []
        {extra}
        """)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        self.rules = os.path.join(self.d, "rules-registry.md")
        with open(self.rules, "w") as f:
            f.write(RULES)
        # pointer targets
        with open(os.path.join(self.d, "cfg.yaml"), "w") as f:
            f.write("# comment\nlocal_model: model-a   # inline comment\nstages:\n  reader: claude\n"
                    "notify: {channel: telegram, thread_id: 3}\n")
        with open(os.path.join(self.d, "cfg.json"), "w") as f:
            json.dump({"a": {"b": {"model": "model-a"}}, "tts": {"model": "old-voice"}}, f)

    def tearDown(self):
        self.tmp.cleanup()

    def registry(self, *entries, budget="[budget]\nper_test_usd = 15\nper_month_usd = 40\n"):
        p = os.path.join(self.d, "registry.toml")
        with open(p, "w") as f:
            f.write(budget + "".join(entries))
        return p

    def run_cli(self, *args, registry):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            try:
                rc = dc.main(list(args) + ["--registry", registry, "--rules", self.rules, "--today", TODAY])
            except SystemExit as ex:  # usage errors
                rc = ex.code if isinstance(ex.code, int) else 2
                out.write(str(ex.code))
        return rc, out.getvalue()


class TestCheck(Base):
    def test_valid_registry_ok(self):
        ptr = f'[{{ file = "{self.d}/cfg.yaml", key = "local_model" }}, {{ file = "{self.d}/cfg.json", key = "a.b.model" }}]'
        rc, out = self.run_cli("check", "--offline", registry=self.registry(entry("good", pointers=ptr)))
        self.assertEqual(rc, 0, out)
        self.assertFalse([l for l in out.splitlines() if l.startswith(("FAIL", "WARN"))], out)
        self.assertIn("OK good: model-a valid until 2026-12-24", out)

    def test_expired_is_warn(self):
        reg = self.registry(entry("old", decided="2026-10-01", ttl=30, expires="2026-10-31"))
        rc, out = self.run_cli("check", "--offline", registry=reg)
        self.assertEqual(rc, 0, out)
        self.assertIn("WARN old: expired 2026-10-31 (24 days ago)", out)

    def test_due_within_7_is_ok_note(self):
        reg = self.registry(entry("soon", decided="2026-10-29", ttl=30, expires="2026-11-28"))
        rc, out = self.run_cli("check", "--offline", registry=reg)
        self.assertEqual(rc, 0, out)
        self.assertIn("OK soon: due in 4 days", out)

    def test_bad_dates_fail(self):
        reg = self.registry(entry("baddate", expires='"2026-13-40"'),
                            entry("badsum", decided="2026-11-24", ttl=30, expires="2026-12-25"),
                            entry("strdate", decided='"24/11/2026"'))
        rc, out = self.run_cli("check", "--offline", registry=reg)
        self.assertEqual(rc, 1, out)
        self.assertIn("FAIL baddate: expires_at '2026-13-40' is not a date", out)
        self.assertIn("FAIL badsum: expires_at 2026-12-25 != decided_at 2026-11-24 + 30 days (2026-12-24)", out)
        self.assertIn("FAIL strdate: decided_at '24/11/2026' is not a date", out)

    def test_bad_toml_date_literal_fails_parse(self):
        p = os.path.join(self.d, "broken.toml")
        with open(p, "w") as f:
            f.write("[budget]\nper_test_usd = 15\nper_month_usd = 40\n[[decision]]\nid = \"x\"\ndecided_at = 2026-02-30\n")
        rc, out = self.run_cli("check", registry=p)
        self.assertEqual(rc, 1)
        self.assertIn("FAIL decision-cache: registry does not parse", out)

    def test_missing_pointer_file_fails(self):
        ptr = f'[{{ file = "{self.d}/nope.yaml", key = "local_model" }}]'
        rc, out = self.run_cli("check", "--offline", registry=self.registry(entry("lost", pointers=ptr)))
        self.assertEqual(rc, 1, out)
        self.assertIn("FAIL lost: pointer file missing", out)

    def test_missing_pointer_key_fails(self):
        ptr = f'[{{ file = "{self.d}/cfg.yaml", key = "stages.writer" }}]'
        rc, out = self.run_cli("check", "--offline", registry=self.registry(entry("nokey", pointers=ptr)))
        self.assertEqual(rc, 1, out)
        self.assertIn("FAIL nokey: pointer key not found", out)

    def test_planned_pointer_missing_is_warn(self):
        ptr = f'[{{ file = "{self.d}/nope.json", key = "tts.model", status = "planned" }}]'
        rc, out = self.run_cli("check", "--offline", registry=self.registry(entry("plan", pointers=ptr)))
        self.assertEqual(rc, 0, out)
        self.assertIn("WARN plan: drift, planned pointer not wired yet", out)

    def test_drift_is_warn(self):
        ptr = f'[{{ file = "{self.d}/cfg.json", key = "tts.model" }}]'
        rc, out = self.run_cli("check", "--offline", registry=self.registry(entry("drift", pointers=ptr)))
        self.assertEqual(rc, 0, out)
        self.assertIn("WARN drift: drift at", out)
        self.assertIn("'old-voice', expected 'model-a'", out)

    def test_expect_overrides_choice(self):
        ptr = f'[{{ file = "{self.d}/cfg.yaml", key = "stages.reader", expect = "claude" }}]'
        rc, out = self.run_cli("check", "--offline", registry=self.registry(entry("exp", pointers=ptr)))
        self.assertEqual(rc, 0, out)
        self.assertIn("stages.reader = claude", out)

    def test_cmd_pointer_skipped_offline_and_run_online(self):
        ptr = '[{ cmd = "/bin/echo model-a" }]'
        reg = self.registry(entry("cmd", pointers=ptr))
        rc, out = self.run_cli("check", "--offline", registry=reg)
        self.assertIn("skipped (--offline)", out)
        rc, out = self.run_cli("check", registry=reg)
        self.assertEqual(rc, 0, out)
        self.assertIn("cmd `/bin/echo model-a` = model-a", out)

    def test_missing_fields_and_unknown_constraint_fail(self):
        reg = self.registry('[[decision]]\nid = "thin"\nchoice = "x"\n', entry("rule", constraints='["R-999"]'))
        rc, out = self.run_cli("check", "--offline", registry=reg)
        self.assertEqual(rc, 1)
        self.assertIn("FAIL thin: missing fields", out)
        self.assertIn("FAIL rule: constraint R-999 not found", out)

    def test_missing_budget_fails(self):
        rc, out = self.run_cli("check", "--offline", registry=self.registry(entry("a"), budget=""))
        self.assertEqual(rc, 1)
        self.assertIn("FAIL [budget] section missing", out)

    def test_duplicate_id_and_bad_status_fail(self):
        reg = self.registry(entry("dup"), entry("dup", extra=""),
                            entry("st").replace('review_status = "cached"', 'review_status = "maybe"'))
        rc, out = self.run_cli("check", "--offline", registry=reg)
        self.assertEqual(rc, 1)
        self.assertIn("FAIL dup: duplicate id", out)
        self.assertIn("FAIL st: review_status 'maybe'", out)


class TestLookupDue(Base):
    def test_lookup_hit_by_id_and_text(self):
        reg = self.registry(entry("library-reader-model"), entry("other"))
        rc, out = self.run_cli("lookup", "library-reader-model", registry=reg)
        self.assertEqual(rc, 0)
        self.assertTrue(out.startswith("HIT library-reader-model model-a"), out)
        rc, out = self.run_cli("lookup", "tag-other", registry=reg)
        self.assertIn("HIT other", out)
        self.assertNotIn("library-reader-model", out)

    def test_lookup_miss(self):
        rc, out = self.run_cli("lookup", "no such decision", registry=self.registry(entry("a")))
        self.assertEqual(rc, 1)
        self.assertEqual(out.strip(), "MISS no such decision")

    def test_lookup_expired_still_returns_choice(self):
        reg = self.registry(entry("old", decided="2026-10-01", ttl=30, expires="2026-10-31"))
        rc, out = self.run_cli("lookup", "old", registry=reg)
        self.assertEqual(rc, 0)
        self.assertTrue(out.startswith("EXPIRED old model-a (expired 24 days ago"), out)

    def test_due_within(self):
        reg = self.registry(entry("soon", decided="2026-10-29", ttl=30, expires="2026-11-28"),
                            entry("old", decided="2026-10-01", ttl=30, expires="2026-10-31"),
                            entry("later"))
        rc, out = self.run_cli("due", "--within", "7", registry=reg)
        self.assertEqual(rc, 0)
        lines = out.strip().splitlines()
        self.assertEqual(len(lines), 2, out)
        self.assertTrue(lines[0].startswith("EXPIRED old expires 2026-10-31 (24 days ago)"), out)
        self.assertTrue(lines[1].startswith("DUE soon expires 2026-11-28 (in 4 days)"), out)
        rc, out = self.run_cli("due", "--within", "30", registry=reg)
        self.assertIn("DUE later", out)

    def test_due_nothing(self):
        rc, out = self.run_cli("due", registry=self.registry(entry("later")))
        self.assertEqual(rc, 0)
        self.assertIn("OK nothing due within 7 days", out)

    def test_due_bad_date(self):
        rc, out = self.run_cli("due", registry=self.registry(entry("bad", expires='"soon"')))
        self.assertIn("FAIL bad: expires_at is not a date", out)


class TestNoRegistry(Base):
    """A fresh owner has no decisions/registry.toml yet (M4 Pro clean install, card 7dd8da1b)."""

    def test_check_without_registry_is_ok(self):
        rc, out = self.run_cli("check", "--offline", registry=os.path.join(self.d, "none.toml"))
        self.assertEqual(rc, 0, out)
        self.assertIn("OK decision-cache check: no registry yet", out)
        self.assertNotIn("\nFAIL", "\n" + out)

    def test_lookup_without_registry_is_miss(self):
        rc, out = self.run_cli("lookup", "tts-voice", registry=os.path.join(self.d, "none.toml"))
        self.assertEqual(rc, 1)
        self.assertIn("MISS tts-voice", out)

    def test_due_without_registry_is_nothing_due(self):
        rc, out = self.run_cli("due", registry=os.path.join(self.d, "none.toml"))
        self.assertEqual(rc, 0, out)
        self.assertIn("OK nothing due", out)


class TestOwnerRepo(unittest.TestCase):
    def test_registry_default_follows_the_owner_os_repo(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "decisions"))
            with open(os.path.join(d, "decisions", "registry.toml"), "w") as f:
                f.write("[budget]\nper_test_usd = 1\nper_month_usd = 2\n")
            env = dict(os.environ, ALTA_OS_REPO=d)
            r = subprocess.run([SCRIPT, "check", "--offline"], capture_output=True, text=True, timeout=30, env=env)
            self.assertIn(os.path.join(os.path.realpath(d), "decisions", "registry.toml"), r.stdout, r.stdout + r.stderr)


class TestYamlSubset(unittest.TestCase):
    def test_parse(self):
        y = dc.yaml_subset("a: 1  # c\nb:\n  c: \"x # not comment\"\n  d: {e: f, g: {h: i}}\nlist: [1, 2]\n- item\n")
        self.assertEqual(y["a"], "1")
        self.assertEqual(y["b"]["c"], "x # not comment")
        self.assertEqual(dc.dig(y, "b.d.g.h"), "i")
        self.assertEqual(y["list"], "[1, 2]")


class TestRealRegistry(unittest.TestCase):
    def test_repo_registry_has_no_fail_offline(self):
        r = subprocess.run([SCRIPT, "check", "--offline"], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("\nFAIL", "\n" + r.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
