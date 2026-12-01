#!/usr/bin/env python3
"""Full fresh-HOME apply with real sunrise; service/API adapters are the bootstrap selftest's.
Usage: python3 tests/test_bootstrap_full_workflow.py ENGINE WORKFLOWS PROOF_DIR
Also run by `alta-bootstrap selftest` (section 9) on a --shared clone of the seed-pinned checkout inside its temp dir.
No real launchctl, brew services, Gateway, hosted project creation or Telegram calls.
Not a VM/production-service proof: verifies orchestration, rendered files, owner seed,
agents, modules and real workflow installation/check/selection. Keeps all artifacts.
"""
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys

engine, workflows, proof = map(lambda s: Path(s).resolve(), sys.argv[1:])
proof.mkdir(parents=True, exist_ok=False)
home, shims, gitbase = (proof / n for n in ("home", "shims", "git"))
for p in (home, shims, gitbase):
    p.mkdir()
bootstrap = engine / "scripts/install/alta-bootstrap"
b = runpy.run_path(str(bootstrap), run_name="bootstrap_test_helpers")
lock = b["read_toml"](str(engine / "templates/owner-os-repo/alta-lock.toml"))["repo"][0]
pin, pin_tag = lock["commit"], lock["tag"]
def git(*args):
    return subprocess.check_output(["/usr/bin/git", "-C", str(workflows), *args], text=True).strip()
assert git("rev-parse", "HEAD") == git("rev-parse", pin_tag + "^{}") == pin
state = proof / "state.json"
state.write_text(json.dumps({"groups": {"proofowner-os": {"id": 42, "visibility": "private"}},
    "projects": {}, "git_base": str(gitbase),
    "config": {"agents": {"entries": {"main": {"name": "main"}}}, "channels": {}},
    "approvals": {"version": 1, "agents": {}}, "jobs": []}))
for name, key in {"glab": "GLAB", "openclaw": "OPENCLAW", "launchctl": "LAUNCHCTL",
                  "brew": "BREW", "psql": "PG", "createdb": "PG", "pg_isready": "PG",
                  "lsof": "LSOF", "ollama": "OLLAMA", "docker": "DOCKER", "open": "OPEN"}.items():
    p = shims / name
    p.write_text(b["SHIM_" + key])
    p.chmod(0o755)
p = home / ".bun/bin/gbrain"
p.parent.mkdir(parents=True)
p.write_text(b["SHIM_GBRAIN"])
p.chmod(0o755)
(home / ".gbrain").mkdir()
(home / ".gbrain/config.json").write_text("{}")
(home / ".gbrain/fake-status.json").write_text(json.dumps({
    "schema_version": 1, "brain_id": "host", "thin_client": False,
    "database_url": "postgresql://***@127.0.0.1:5432/gbrain",
    "effective_engine": "postgres", "config_file_engine": "postgres"}))
p = home / ".local/bin/decision-cache.py"
p.parent.mkdir(parents=True)
p.write_text("#!/bin/sh\necho 'HIT test/model-1 (selftest)'\n")
p.chmod(0o755)
(home / ".gitconfig").write_text("[user]\n name = Proof Owner\n email = proof@example.invalid\n[init]\n defaultBranch = main\n")
env = {"HOME": str(home), "PATH": str(shims) + ":/usr/bin:/bin:/opt/homebrew/bin",
       "BOOTSTRAP_FAKE_STATE": str(state), "ALTA_BOOTSTRAP_GIT_BASE": gitbase.as_uri(),
       "ALTA_WORKFLOWS": str(workflows), "ALTA_BOOTSTRAP_PG_BIN": str(shims),
       "ALTA_BOOTSTRAP_FULLNAME": "Proof Owner", "ALTA_BOOTSTRAP_LOCALE": "en_US",
       "ALTA_BOOTSTRAP_TZ": "UTC", "ALTA_TELEGRAM": "skip",
       "GIT_AUTHOR_NAME": "Proof Owner", "GIT_AUTHOR_EMAIL": "proof@example.invalid",
       "GIT_COMMITTER_NAME": "Proof Owner", "GIT_COMMITTER_EMAIL": "proof@example.invalid",
       "GIT_CEILING_DIRECTORIES": str(proof), "TMPDIR": str(proof),
       "ALTA_BOOTSTRAP_RELOAD_TIMEOUT": "5", "ALTA_BOOTSTRAP_WB_WAIT": "5"}
for name in ("glab", "openclaw", "launchctl", "brew", "lsof", "ollama", "docker", "open"):
    env["ALTA_BOOTSTRAP_" + name.upper()] = str(shims / name)
cmd = [sys.executable, str(bootstrap), "apply", "--yes", "--non-interactive",
       "--slug", "proofowner", "--channel", "none", "--embeddings", "ollama", "--with", "sunrise"]
live = Path.home() / "Library/LaunchAgents"
before = {str(p): p.read_bytes() for p in live.glob("*.plist")}
r = subprocess.run(cmd, env=env, cwd=proof, text=True, capture_output=True,
                   stdin=subprocess.DEVNULL, start_new_session=True, timeout=600)
log = ("FULL BOOTSTRAP: " + " ".join(cmd) + "\n"
       "ISOLATION: existing selftest service/API shims; real workflow HEAD/tag verified " + pin + "\n"
       + r.stdout + r.stderr + f"\nFULL_BOOTSTRAP_RC={r.returncode}\n")
(proof / "bootstrap.log").write_text(log)
print(log, end="")
assert before == {str(p): p.read_bytes() for p in live.glob("*.plist")}, "live plists changed"
assert r.returncode == 0, "full apply failed; see bootstrap.log"
link = home / ".local/bin/sunrise.py"
assert link.resolve() == workflows / "sunrise/sunrise.py"
manifest = home / "alta_system/proofowner-os/core/MANIFEST.yaml"
assert "alta-system/workflows/sunrise" in manifest.read_text()
assert (home / ".config/alta/system.toml").exists()
assert (home / ".openclaw/workspace-reviewer/AGENTS.md").is_file()
assert "== modules" in r.stdout
result = ("PASS full fresh-HOME apply --with sunrise; owner selection + link + agents/modules verified\n"
          "PASS live LaunchAgents unchanged; services/API simulated, no real launchctl invoked\n")
with (proof / "bootstrap.log").open("a") as f:
    f.write(result)
print(result, end="")
