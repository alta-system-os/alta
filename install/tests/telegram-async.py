#!/usr/bin/env python3
"""The Alta window's Telegram hand-over after the install (server.py Telegram.start / telegram_into_openclaw), against a
fake openclaw: an unset `config get` prints an error object on stdout and exits 1 (what OpenClaw 2026.12 does), the
batch write is slow (a deferred channel reload), the channel comes up afterwards. Checks: the token reference is
written, all config goes in ONE write, the step returns at once (pending) and progress goes saving -> starting ->
connected. No network, temp HOME. Usage: python3 install/tests/telegram-async.py"""
import importlib.util, json, os, stat, sys, tempfile, time

HERE = os.path.dirname(os.path.realpath(__file__))
tmp = tempfile.mkdtemp(prefix="alta-tg-test-")
bindir = os.path.join(tmp, "bin"); os.makedirs(bindir)
state = os.path.join(tmp, "state"); os.makedirs(state)
fake = os.path.join(bindir, "openclaw")
open(fake, "w").write(f'''#!/bin/sh
S="{state}"
echo "$*" >> "$S/log"
case "$1 $2" in
  "config get") f="$S/$(echo "$3" | tr '/' '_')"
     if [ -f "$f" ]; then cat "$f"; exit 0; fi
     printf '{{"ok":false,"error":{{"message":"Config path is valid but unset: %s"}}}}' "$3"; exit 1 ;;
  "config set") sleep 2; python3 -c 'import json,sys,os
for op in json.loads(sys.argv[2]): open(os.path.join(sys.argv[1], op["path"].replace("/","_")),"w").write(json.dumps(op.get("value", op.get("ref"))))' "$S" "$4"
     touch "$S/written"; exit 1 ;;
  "channels status") if [ -f "$S/up" ]; then echo '{{"channels":{{"telegram":{{"running":true}}}}}}'
     elif [ "$3" = "--json" ]; then echo '{{"channels":{{"telegram":{{"running":false,"lastError":null}}}}}}'
     else echo "Warnings: channel configuration reload is deferred while active work finishes"; fi ;;
esac
exit 0
''')
os.chmod(fake, 0o755)
os.environ["PATH"] = bindir + os.pathsep + os.environ["PATH"]
os.environ["HOME"] = tmp
spec = importlib.util.spec_from_file_location("server", os.path.join(HERE, "..", "onboarding", "server.py"))
S = importlib.util.module_from_spec(spec); spec.loader.exec_module(S)
S.openclaw = lambda: fake

passed = failed = 0
def t(name, cond, detail=""):
    global passed, failed
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else "  " + str(detail)[-800:]))
    passed += cond; failed += not cond

done = []
tg = S.Telegram(None, on_done=done.append, installing=lambda: False)
tg.available = lambda: True
tg.token, tg.bot, tg.group, tg.sender = "123456:" + "A" * 35, "nova_home_bot", -1001234567, {"id": 42}
t0 = time.time()
code, out = tg.step({"step": "owner", "yes": True})
t("owner step answers at once with pending", code == 200 and out == {"pending": True, "bot": "nova_home_bot"} and time.time() - t0 < 1, (code, out))
code, p = tg.step({"step": "progress"})
t("progress: saving while OpenClaw writes", p.get("phase") == "saving", p)
for _ in range(50):
    if tg.step({"step": "progress"})[1].get("phase") != "saving": break
    time.sleep(0.2)
code, p = tg.step({"step": "progress"})
t("progress: starting, waiting for the agents (deferred reload)", p.get("phase") == "starting" and p.get("detail", "").startswith("waiting"), p)
log = open(os.path.join(state, "log")).read()
sets = [l for l in log.splitlines() if l.startswith("config set")]
t("one config write holding the token reference, the group and the owner",
  len(sets) == 1 and "channels.telegram.botToken" in sets[0] and "TELEGRAM_BOT_TOKEN" in sets[0]
  and "groups.-1001234567" in sets[0] and "groupAllowFrom" in sets[0], log)
t("the token never reaches a command line", "A" * 35 not in log, log)
open(os.path.join(state, "up"), "w").close()
code, p = tg.step({"step": "progress"})
t("progress: connected once the channel runs, on_done called", p.get("phase") == "connected" and done == ["nova_home_bot"], (p, done))
print(f"telegram-async: {passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
