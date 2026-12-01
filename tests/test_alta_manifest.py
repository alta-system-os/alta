#!/usr/bin/env -S /usr/bin/python3 -I
"""Salvaged from Engine kuro/2026-11-25-owner-manifest-list and kuro/2026-11-26-host-checks (Kuro), ported to the
folder layout (scripts/run/ instead of bin/). Tests for lib/alta_manifest.py and its use by scripts/checks/alta-os-check (both MANIFEST layouts). Temp dirs only: a temp
HOME (so ~/.local/bin, ~/Library/LaunchAgents and ~/.openclaw are empty fixtures), a temp owner repo, no network.

Run (from the repo root, both interpreters are supported):
  /usr/bin/python3 -I tests/test_alta_manifest.py
  /opt/homebrew/bin/python3 -I tests/test_alta_manifest.py
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
ENGINE = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
sys.path.insert(0, os.path.join(ENGINE, "lib"))
import alta_manifest as am  # noqa: E402

HELLO_ID = "11111111-2222-3333-4444-555555555555"
TWIN_IDS = ("aaaaaaaa-0000-0000-0000-000000000001", "aaaaaaaa-0000-0000-0000-000000000002")

LIST_MANIFEST = """\
# list layout (older owner repos)
modules:
  - name: hello
    playbook: hello.md
    files: [scripts/run/hello.sh]
    automations: ["Hello job", "Ghost job"]
    used_by: ["automation:%s (Hello job)", "agent:main"]
    outputs: ["~/.local/share/hello"]
    checks: ["test -f MANIFEST.yaml"]
  - name: quiet
    files: []
    used_by: []
    checks: []
""" % HELLO_ID

MAPPING_MANIFEST = """\
modules:
  hello:
    files: [scripts/run/hello.sh]
    automations: [{id: %s, name: Hello job}]
    used_by:
      scripts/run/hello.sh: ["automation:%s (Hello job)"]
    check: ["test ! -f MANIFEST.yaml"]
""" % (HELLO_ID, HELLO_ID)


def write(p, text, mode=None):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(text)
    if mode:
        os.chmod(p, mode)


def automation(repo, aid, name, argv=None, message=None):
    a = {"id": aid, "name": name, "enabled": True, "payload": {}}
    if argv:
        a["payload"] = {"kind": "command", "argv": argv}
    if message:
        a["payload"] = {"kind": "agentTurn", "message": message}
    write(os.path.join(repo, "automations", aid + ".json"), json.dumps(a, ensure_ascii=False))


class Normalize(unittest.TestCase):
    def setUp(self):
        self.repo = tempfile.mkdtemp(prefix="alta-manifest-")
        self.addCleanup(shutil.rmtree, self.repo)
        automation(self.repo, HELLO_ID, "Hello job", message="hi")
        for i in TWIN_IDS:
            automation(self.repo, i, "Twin job", message="twin")

    def load(self, text):
        write(os.path.join(self.repo, "MANIFEST.yaml"), text)
        return am.load(self.repo)

    def test_list_layout_keyed_by_name(self):
        doc, warns = self.load(LIST_MANIFEST)
        self.assertEqual(doc["_layout"], "list")
        self.assertEqual(sorted(doc["modules"]), ["hello", "quiet"])
        m = doc["modules"]["hello"]
        self.assertNotIn("name", m)
        self.assertEqual(m["check"], ["test -f MANIFEST.yaml"])
        self.assertNotIn("checks", m)
        self.assertEqual(m["playbook"], "hello.md")            # unknown keys kept
        self.assertEqual(m["outputs"], ["~/.local/share/hello"])
        self.assertEqual(m["used_by"], {})
        self.assertEqual(m["used_by_flat"], ["automation:%s (Hello job)" % HELLO_ID, "agent:main"])
        self.assertEqual(doc["check_cwd"], "repo")

    def test_name_resolved_to_id_and_missing_name_warns(self):
        doc, warns = self.load(LIST_MANIFEST)
        self.assertEqual(doc["modules"]["hello"]["automations"],
                         [{"id": HELLO_ID, "name": "Hello job"}, {"id": None, "name": "Ghost job"}])
        self.assertEqual(len(warns), 1)
        self.assertEqual(warns[0][0], "hello")
        self.assertIn("'Ghost job' not found", warns[0][1])

    def test_ambiguous_name_takes_first_id_and_warns(self):
        doc, warns = self.load("modules:\n  - name: t\n    automations: [Twin job]\n")
        self.assertEqual(doc["modules"]["t"]["automations"], [{"id": TWIN_IDS[0], "name": "Twin job"}])
        self.assertTrue(any("ambiguous" in w for _, w in warns))

    def test_mapping_layout_unchanged(self):
        doc, warns = self.load(MAPPING_MANIFEST)
        self.assertEqual(doc["_layout"], "mapping")
        self.assertEqual(warns, [])
        m = doc["modules"]["hello"]
        self.assertEqual(m["automations"], [{"id": HELLO_ID, "name": "Hello job"}])
        self.assertEqual(m["used_by"], {"scripts/run/hello.sh": ["automation:%s (Hello job)" % HELLO_ID]})
        self.assertNotIn("used_by_flat", m)
        self.assertEqual(m["check"], ["test ! -f MANIFEST.yaml"])
        self.assertEqual(doc["check_cwd"], "/tmp")

    def test_mapping_with_automation_names(self):
        doc, warns = self.load("modules:\n  x:\n    automations: [Hello job]\n")
        self.assertEqual(doc["modules"]["x"]["automations"], [{"id": HELLO_ID, "name": "Hello job"}])

    def test_empty_and_template_manifests(self):
        self.assertEqual(self.load("modules: {}\n")[0]["modules"], {})
        self.assertEqual(self.load("version: 1\n")[0]["modules"], {})
        self.assertEqual(self.load("")[0]["modules"], {})

    def test_bad_entries_warn_and_bad_shapes_raise(self):
        doc, warns = self.load("modules:\n  - files: []\n  - name: a\n  - name: a\n    status: dup\n")
        self.assertEqual(list(doc["modules"]), ["a"])
        self.assertEqual(doc["modules"]["a"], {})
        self.assertTrue(any("no name" in w for _, w in warns))
        self.assertTrue(any("listed twice" in w for _, w in warns))
        with self.assertRaises(am.ManifestError):
            self.load("modules: 3\n")
        with self.assertRaises(am.ManifestError):
            self.load("- a\n- b\n")
        with self.assertRaises(am.ManifestError):
            self.load("modules: [\n")

    def test_check_and_checks_both_set(self):
        doc, warns = self.load("modules:\n  - name: a\n    check: [x]\n    checks: [y]\n")
        self.assertEqual(doc["modules"]["a"]["check"], ["x"])
        self.assertTrue(any("both" in w for _, w in warns))

    def test_check_cwd_override(self):
        self.assertEqual(self.load("check_cwd: /tmp\nmodules: []\n")[0]["check_cwd"], "/tmp")
        doc, warns = self.load("check_cwd: elsewhere\nmodules: {}\n")
        self.assertEqual(doc["check_cwd"], "/tmp")
        self.assertTrue(warns)

    def test_missing_manifest(self):
        self.assertEqual(am.modules(self.repo), {})

    def test_used_by_drift(self):
        m = {"files": ["scripts/run/a.sh", "scripts/run/b.sh", "README.md"], "skills": ["s"],
             "used_by_flat": ["script:b.sh", "skill:s", "automation:x (X)", "launchagent:gone.plist", "agent:main"]}
        fresh = {"script:a.sh": ["script:b.sh", "automation:x (X)"], "script:b.sh": ["hook:pre-commit"],
                 "skill:s": [], "script:other.sh": ["script:a.sh"]}
        missing, extra = am.used_by_drift(m, fresh)
        self.assertEqual(missing, ["hook:pre-commit"])          # own files and skills are neutral, agent:* ignored
        self.assertEqual(extra, ["launchagent:gone.plist"])
        self.assertIsNone(am.used_by_drift({"files": ["scripts/run/a.sh"], "used_by": {}}, fresh))   # mapping layout
        self.assertIsNone(am.used_by_drift({"files": ["x.md"], "used_by_flat": []}, fresh))  # nothing comparable
        self.assertEqual(am.module_keys(m), ["script:a.sh", "script:b.sh", "skill:s"])


class OsCheck(unittest.TestCase):
    """scripts/checks/alta-os-check end to end against a temp owner repo (temp HOME: the real ~/.local/bin is never read)."""

    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="alta-oscheck-")
        self.addCleanup(shutil.rmtree, self.t)
        self.home = os.path.join(self.t, "home")
        self.repo = os.path.join(self.home, "os")
        r = lambda *p: os.path.join(self.repo, *p)
        for f in ("AGENTS.md", "ARCHITECTURE.md"):
            write(r(f), "# fixture\n")
        write(r(".gitignore"), "*.pyc\n")
        write(r("scripts", "run", "hello.sh"), "#!/bin/zsh\nprint hi\n", 0o755)
        # the plain English word must not be a reserved-id FAIL for an owner that never used the id
        write(r("templates", "agent.md"), "You are the guardian of the knowledge base.\n")
        automation(self.repo, HELLO_ID, "Hello job", argv=["/bin/zsh", os.path.join(self.home, ".local/bin/hello.sh")])
        os.makedirs(os.path.join(self.home, ".local", "bin"))
        os.symlink(r("scripts", "run", "hello.sh"), os.path.join(self.home, ".local", "bin", "hello.sh"))

    def run_check(self, manifest):
        write(os.path.join(self.repo, "MANIFEST.yaml"), manifest)
        git = ["git", "-C", self.repo, "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
        subprocess.run(git + ["init", "-q"], check=True)
        subprocess.run(git + ["add", "-A"], check=True)
        subprocess.run(git + ["commit", "-q", "-m", "fixture"], check=True)
        env = {k: v for k, v in os.environ.items() if not k.startswith(("ALTA_", "GIT_"))}
        env.update(HOME=self.home, ALTA_OS_REPO=self.repo, ALTA_SYSTEM_TOML=os.path.join(self.t, "none.toml"))
        p = subprocess.run([os.path.join(ENGINE, "scripts", "checks", "alta-os-check")], capture_output=True, text=True,
                           cwd="/tmp", env=env, timeout=300)
        out = p.stdout + p.stderr
        m = re.search(r"(\d+) checked: (\d+) OK, (\d+) WARN, (\d+) FAIL", out)
        self.assertTrue(m, out)
        return p.returncode, out, int(m.group(4))

    def test_list_layout(self):
        rc, out, nfail = self.run_check(LIST_MANIFEST)
        self.assertEqual((rc, nfail), (0, 0), out)
        self.assertNotIn("Traceback", out)
        self.assertIn("'Ghost job' not found", out)               # unresolved name: WARN under the module
        self.assertNotIn("used_by drift for module hello", out)   # flat used_by matches the depmap union
        self.assertNotIn("reserved id", out)
        self.assertRegex(out, r"(?m)^OK\s+quiet$")

    def test_list_layout_drift_is_a_warning(self):
        rc, out, nfail = self.run_check(LIST_MANIFEST.replace('"automation:%s (Hello job)", ' % HELLO_ID, ""))
        self.assertEqual((rc, nfail), (0, 0), out)
        self.assertIn("used_by drift for module hello: depmap adds ['automation:%s (Hello job)']" % HELLO_ID, out)

    def test_mapping_layout(self):
        rc, out, nfail = self.run_check(MAPPING_MANIFEST)   # its check passes only from /tmp (cwd unchanged)
        self.assertEqual((rc, nfail), (0, 0), out)
        self.assertNotIn("reserved id", out)

    def test_reserved_ids_owner_key(self):
        rc, out, nfail = self.run_check(MAPPING_MANIFEST + "reserved_ids:\n  guardian: [\"MANIFEST.yaml\"]\n")
        self.assertEqual(rc, 1, out)
        self.assertIn("reserved id 'guardian' outside its history allowlist (MANIFEST.yaml reserved_ids): "
                      "templates/agent.md", out)

    def test_reserved_ids_fallback_only_with_views(self):
        write(os.path.join(self.repo, "architect", "views.yaml"), "modules: {}\n")
        rc, out, nfail = self.run_check(MAPPING_MANIFEST)
        self.assertEqual(rc, 1, out)
        self.assertIn("RESERVED_IDS in scripts/checks/alta-os-check", out)
        rc, out, nfail = self.run_check(MAPPING_MANIFEST + "reserved_ids: {}\n")
        self.assertNotIn("reserved id", out)

    def test_quoted_paths_with_spaces_and_runtime_outputs(self):
        # a quoted path keeps its spaces; a path matching a module's `optional_paths:` is runtime data
        write(os.path.join(self.home, "My Docs", "report.md"), "x\n")
        msg = ('Read "$HOME/My Docs/report.md" then write ~/.local/share/hello/today.md; '
               'notes may be in ~/notes/optional.md; run "%s/.local/bin/hello.sh today"' % self.home)
        automation(self.repo, "99999999-0000-0000-0000-000000000009", "Note job", message=msg)
        manifest = LIST_MANIFEST.replace('automations: ["Hello job", "Ghost job"]',
                                         'automations: ["Hello job", "Note job"]\n    optional_paths: ["~/notes/*.md", "~/.local/share/hello"]')
        manifest = manifest.replace('"agent:main"]', '"agent:main", "automation:99999999-0000-0000-0000-000000000009 (Note job)"]')
        rc, out, nfail = self.run_check(manifest)
        self.assertEqual((rc, nfail), (0, 0), out)
        self.assertNotIn("missing path", out)
        # without optional_paths both missing paths fail (enabled automation), the quoted one still resolves
        # outputs: alone exempts nothing
        rc, out, nfail = self.run_check(manifest.replace('    optional_paths: ["~/notes/*.md", "~/.local/share/hello"]\n', ""))
        self.assertEqual(rc, 1, out)
        self.assertIn("references missing path ~/.local/share/hello/today.md", out)
        self.assertIn("references missing path ~/notes/optional.md", out)
        self.assertNotIn("$HOME/My", out)
        self.assertNotIn("hello.sh today", out)   # quoted command + argument: the script path alone is checked

    def test_host_checks_and_unlisted_skill(self):
        # dangling ~/.local/bin link: FAIL; LaunchAgent with a system prefix not in any module: WARN;
        # mirrored skill not in any module: WARN
        os.symlink(os.path.join(self.t, "gone.sh"), os.path.join(self.home, ".local", "bin", "gone.sh"))
        la = os.path.join(self.home, "Library", "LaunchAgents")
        os.makedirs(la)
        for label in ("ai.altasystem.stray", "com.example.other"):
            write(os.path.join(la, label + ".plist"), "<plist/>\n")
        write(os.path.join(self.repo, "skills", "lonely", "SKILL.md"), "# lonely\n")
        rc, out, nfail = self.run_check(LIST_MANIFEST)
        self.assertEqual(rc, 1, out)
        self.assertIn("dangling link ~/.local/bin/gone.sh", out)
        self.assertIn("LaunchAgent ai.altasystem.stray is not listed", out)
        self.assertNotIn("com.example.other", out)
        self.assertIn("skill lonely (skills/lonely/SKILL.md) is not listed", out)
        os.remove(os.path.join(self.home, ".local", "bin", "gone.sh"))
        rc, out, nfail = self.run_check(LIST_MANIFEST + 'launchagent_prefixes: ["com.example."]\n')
        self.assertEqual((rc, nfail), (0, 0), out)
        self.assertIn("LaunchAgent com.example.other is not listed", out)
        self.assertNotIn("ai.altasystem.stray", out)

    def test_checks_ignore_git_hook_variables(self):
        # a git hook exports GIT_DIR / GIT_INDEX_FILE; a module check reading another repo must not see them
        other = os.path.join(self.t, "other")
        subprocess.run(["git", "init", "-q", "-b", "elsewhere", other], check=True)
        manifest = LIST_MANIFEST.replace('checks: ["test -f MANIFEST.yaml"]',
                                         'checks: ["test \\"$(git -C %s symbolic-ref --short HEAD)\\" = elsewhere"]' % other)
        write(os.path.join(self.repo, "MANIFEST.yaml"), manifest)
        rc, out, nfail = self.run_check(manifest)
        self.assertEqual((rc, nfail), (0, 0), out)
        gd = os.path.join(self.repo, ".git")
        env = {k: v for k, v in os.environ.items() if not k.startswith(("ALTA_", "GIT_"))}
        env.update(HOME=self.home, ALTA_OS_REPO=self.repo, ALTA_SYSTEM_TOML=os.path.join(self.t, "none.toml"),
                   GIT_DIR=gd, GIT_INDEX_FILE=os.path.join(gd, "index"))
        p = subprocess.run([os.path.join(ENGINE, "scripts", "checks", "alta-os-check")], capture_output=True, text=True,
                           cwd="/tmp", env=env, timeout=300)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
