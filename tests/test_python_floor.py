#!/usr/bin/env python3
"""Every tracked script that runs under the macOS system Python (/usr/bin/python3, Python 3.9) must not import a
3.11+ module at top level without a version guard. intake-act did (tomllib) and every "Daemon · intake" run failed with
ModuleNotFoundError on a fresh install (2026-12-04): the syntax check compiles with the checker's own Python, so it never
saw it. Usage: python3 tests/test_python_floor.py [ENGINE]"""
import os
import re
import subprocess
import sys

ENGINE = os.path.realpath(sys.argv[1]) if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
NEW_MODULES = ("tomllib",)   # stdlib modules that Python 3.9 does not have
SYSTEM_PY = re.compile(r"^#!\s*(?:/usr/bin/env\s+-S\s+)?/usr/bin/python3(?:\s|$)")
TOP_IMPORT = re.compile(r"^(?:import\s+[^#\n]*\b(%s)\b|from\s+(%s)\s+import)" % ("|".join(NEW_MODULES), "|".join(NEW_MODULES)), re.M)
GUARD = re.compile(r"sys\.version_info\s*<\s*\(3,\s*1[1-9]\)")

files = subprocess.run(["git", "-C", ENGINE, "ls-files"], capture_output=True, text=True, check=True).stdout.split()
bad = []
for rel in files:
    path = os.path.join(ENGINE, rel)
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError):
        continue
    if not SYSTEM_PY.match(text.split("\n", 1)[0]):
        continue
    m = TOP_IMPORT.search(text)
    if m and not GUARD.search(text[:m.start()]):
        bad.append(f"{rel}: top-level import of {m.group(1) or m.group(2)} under /usr/bin/python3 (3.9 on macOS)")

for b in bad:
    print("FAIL " + b)
print(("FAIL" if bad else "OK") + f" python floor: {len(bad)} script(s) need Python 3.11+ under the system Python")
sys.exit(1 if bad else 0)
