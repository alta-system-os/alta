#!/usr/bin/env python3
"""Offline hook regression: cloned runtime, staged mirrors, moved worktree.

The checker is a fixture, not the whole machine's health check. This isolates
Git's actual hook/index semantics, including temporary indexes for --only/-a.
No real repo config, index or worktree registry is changed.
"""
import os
import shutil
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
HOOK = (ROOT / "hooks/pre-commit").read_text()


class IndexIsolation(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="precommit-index-")
        self.addCleanup(self.tmp.cleanup)
        self.top = Path(self.tmp.name).resolve()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                        GIT_AUTHOR_NAME="selftest", GIT_AUTHOR_EMAIL="test@example.invalid",
                        GIT_COMMITTER_NAME="selftest", GIT_COMMITTER_EMAIL="test@example.invalid")
        seed = self.top / "seed"
        self.git(self.top, "init", "-q", "-b", "main", str(seed))
        (seed / "hooks").mkdir()
        (seed / "hooks/pre-commit").write_text(HOOK)
        (seed / "hooks/pre-commit").chmod(0o755)
        (seed / "scripts/checks").mkdir(parents=True)
        # Require the hook to run, with ALTA_OS_REPO resolving to the moved tree.
        checker = seed / "scripts/checks/alta-os-check"
        checker.write_text('#!/bin/sh\n[ "$ALTA_OS_REPO" = "$PWD" ] || exit 1\n'
                           'printf "checked\\n" >> "$ALTA_OS_REPO/.hook-ran"\n')
        checker.chmod(0o755)
        (seed / ".gitignore").write_text(".hook-ran\n")
        for name in ("own.txt", "mirror.txt", "other.txt"):
            (seed / name).write_text("base\n")
        self.git(seed, "add", ".")
        self.git(seed, "-c", "core.hooksPath=/dev/null", "commit", "-qm", "fixture")
        self.runtime = self.top / "runtime"
        self.git(self.top, "clone", "-q", "--no-local", str(seed), str(self.runtime))
        self.git(self.runtime, "config", "core.hooksPath", "hooks")
        old = self.top / "original"
        self.wt = self.top / "moved worktree"
        self.git(self.runtime, "worktree", "add", "-q", "-b", "build/test", str(old))
        (old / "own.txt").write_text("own first\n")
        self.git(old, "add", "own.txt")
        self.git(old, "commit", "-qm", "own change")
        self.git(self.runtime, "worktree", "move", str(old), str(self.wt))
        (self.runtime / "mirror.txt").write_text("runtime staged mirror\n")
        self.git(self.runtime, "add", "mirror.txt")
        self.runtime_index = self.runtime / ".git/index"
        self.snapshot = self.runtime_index.read_bytes()
        (self.wt / "own.txt").write_text("own amended\n")
        self.git(self.wt, "add", "own.txt")

    def git(self, cwd, *args, extra=None, check=True):
        env = dict(self.env, **(extra or {}))
        p = subprocess.run(["git", "-c", "commit.gpgsign=false", *args], cwd=cwd,
                           env=env, text=True, capture_output=True)
        if check and p.returncode:
            self.fail(f"git {args}: {p.stdout}{p.stderr}")
        return p

    def amend(self, *args, extra=None, check=True):
        return self.git(self.wt, "commit", "--amend", "-m", "amended\n\nAgent: main",
                        *args, extra=extra, check=check)

    def assert_isolated(self):
        self.assertEqual(self.git(self.wt, "diff", "HEAD^", "HEAD", "--name-only").stdout.strip(), "own.txt")
        self.assertEqual(self.git(self.wt, "show", "HEAD:own.txt").stdout, "own amended\n")
        self.assertEqual(self.runtime_index.read_bytes(), self.snapshot)
        self.assertGreaterEqual((self.wt / ".hook-ran").read_text().count("checked"), 2)
        print(self.git(self.wt, "show", "--stat", "--oneline", "HEAD").stdout.strip())

    def test_legacy_reproduces_foreign_runtime_index(self):
        # Reconstruct the old hook by removing only the two new guards.
        legacy = HOOK
        (self.wt / "hooks/pre-commit").write_text(legacy)
        if "GIT_PRIVATE_DIR=" in legacy:
            legacy = legacy[:legacy.index("# Git keeps")] + legacy[legacy.index("# 0. private/"):]
            legacy = legacy[:legacy.index("# Read-only checks must not change")]
            (self.wt / "hooks/pre-commit").write_text(legacy)
        self.amend(extra={"GIT_INDEX_FILE": str(self.runtime_index)})
        names = self.git(self.wt, "diff", "HEAD^", "HEAD", "--name-only").stdout.splitlines()
        self.assertEqual(names, ["mirror.txt"])
        print("REPRO old hook accepts runtime index instead of own.txt:")
        print(self.git(self.wt, "show", "--stat", "--oneline", "HEAD").stdout.strip())

    def test_foreign_index_refused_without_changing_staged_content(self):
        runtime_entries = self.git(self.runtime, "ls-files", "--stage").stdout
        head = self.git(self.wt, "rev-parse", "HEAD").stdout
        own = Path(self.git(self.wt, "rev-parse", "--absolute-git-dir").stdout.strip()) / "index"
        before = own.read_bytes()
        p = self.amend(extra={"GIT_INDEX_FILE": str(self.runtime_index)}, check=False)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("index is outside this worktree", p.stdout + p.stderr)
        self.assertEqual(self.git(self.wt, "rev-parse", "HEAD").stdout, head)
        self.assertEqual(own.read_bytes(), before)
        # Git refreshes stat/cache metadata before invoking a hook, even when
        # refused. Staged blobs/modes must remain identical; never auto-restore.
        self.assertEqual(self.git(self.runtime, "ls-files", "--stage").stdout, runtime_entries)
        self.snapshot = self.runtime_index.read_bytes()
        self.amend()
        self.assert_isolated()

    def test_moved_worktree_amend_uses_only_own_index(self):
        self.amend()
        self.assert_isolated()

    def test_partial_amend_keeps_temporary_index(self):
        (self.wt / "other.txt").write_text("keep staged\n")
        self.git(self.wt, "add", "other.txt")
        self.amend("--only", "own.txt")
        self.assert_isolated()
        self.assertEqual(self.git(self.wt, "diff", "--cached", "--name-only").stdout.strip(), "other.txt")

    def test_all_amend_keeps_temporary_index(self):
        (self.wt / "own.txt").write_text("own amended\n")
        self.amend("-a")
        self.assert_isolated()

    def test_checker_helpers_drop_git_context(self):
        # Run the production checker, with only its depmap/sync helpers replaced
        # by probes. Neither helper may inherit the committing process's index.
        (self.wt / "lib").mkdir()
        for name in ("alta_owner.py", "automation_privacy.py", "automation_templates.py", "alta_core.py", "alta_manifest.py"):
            shutil.copy2(ROOT / "lib" / name, self.wt / "lib" / name)
        shutil.copy2(ROOT / "scripts/checks/alta-os-check", self.wt / "scripts/checks/alta-os-check")
        (self.wt / "MANIFEST.yaml").write_text("modules: {probe: {files: []}}\n")
        depmark, syncmark = self.top / "dep-ok", self.top / "sync-ok"
        (self.wt / "scripts/checks/depmap.py").write_text(
            "import os\nfrom pathlib import Path\n"
            "assert not any(k.startswith('GIT_') for k in os.environ)\n"
            f"Path({str(depmark)!r}).touch()\nprint('{{}}')\n")
        (self.wt / "scripts/sync").mkdir()
        (self.wt / "scripts/sync/sync-skills.sh").write_text(
            '#!/bin/zsh\n[[ -z "${GIT_INDEX_FILE-}${GIT_DIR-}" ]] || exit 1\n'
            f'touch "{syncmark}"\n')
        env = dict(self.env, ALTA_OS_REPO=str(self.wt), GIT_INDEX_FILE=str(self.runtime_index),
                   GIT_DIR=str(self.runtime / ".git"))
        p = subprocess.run([str(self.wt / "scripts/checks/alta-os-check"), "--module", "probe"],
                           cwd=self.wt, env=env, text=True, capture_output=True)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertTrue(depmark.exists(), p.stdout + p.stderr)
        self.assertTrue(syncmark.exists(), p.stdout + p.stderr)
        self.assertEqual(self.runtime_index.read_bytes(), self.snapshot)

    def test_checker_index_mutation_refused(self):
        checker = self.wt / "scripts/checks/alta-os-check"
        checker.write_text('#!/bin/sh\nprintf "unexpected\\n" > other.txt\ngit add other.txt\n')
        before = self.git(self.wt, "rev-parse", "HEAD").stdout
        p = self.amend(check=False)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("checks changed the commit index", p.stdout + p.stderr)
        self.assertEqual(self.git(self.wt, "rev-parse", "HEAD").stdout, before)
        self.assertEqual(self.runtime_index.read_bytes(), self.snapshot)


if __name__ == "__main__":
    unittest.main(verbosity=2)
