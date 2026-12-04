#!/usr/bin/env python3
"""Every `~/.local/bin/<name>` that an agent's rules tell it to run (templates/main-workspace/*.md, agents/*/*.md) is a
script the Engine links (lib/alta_owner.linked_files). main's rules called ~/.local/bin/reviewer-fresh.sh on every review
hand-off, but no such script was ever shipped (2026-12-04). Usage: python3 tests/test_template_commands.py [ENGINE]"""
import glob
import os
import re
import sys

ENGINE = os.path.realpath(sys.argv[1]) if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
sys.path.insert(0, os.path.join(ENGINE, "lib"))
import alta_owner  # noqa: E402

linked = {os.path.basename(r) for r in alta_owner.linked_files(ENGINE)}
docs = glob.glob(os.path.join(ENGINE, "templates", "main-workspace", "*.md")) + glob.glob(os.path.join(ENGINE, "agents", "*", "*.md"))
missing = []
for d in sorted(docs):
    for name in sorted(set(re.findall(r"~/\.local/bin/([A-Za-z0-9._-]+)", open(d, encoding="utf-8").read()))):
        if name not in linked:
            missing.append(f"{os.path.relpath(d, ENGINE)}: ~/.local/bin/{name} is not a linked Engine script")
for m in missing:
    print("FAIL " + m)
print(("FAIL" if missing else "OK") + f" template commands: {len(missing)} missing")
sys.exit(1 if missing else 0)
