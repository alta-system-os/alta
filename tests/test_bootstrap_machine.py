#!/usr/bin/env python3
"""The machine phase (lib/alta_machine.py) and `alta-bootstrap install`, against fakes.
Usage: python3 tests/test_bootstrap_machine.py [ENGINE]
Also run by `alta-bootstrap selftest` (section 10).

These are the install steps that used to live in install.sh (its steps 6 to 14): the cases install/tests/flow.sh,
telegram-handoff.sh, embeddings-key.sh, gbrain-gateway.sh, answers.sh (consumers) and onboarding.sh (rhythm, workflow
selection) ran against slices of install.sh, now run against the Python steps. Every case is a child Python process
with a temp HOME, fake binaries first on PATH (brew, openclaw, claude, curl, hdiutil, gbrain, git, ...), a scripted
terminal (ALTA_MACHINE_FAKE_TTY) and no controlling terminal at all (new session). No network, no sudo, no Keychain,
no real Terminal window; nothing is written outside the temp dir.
"""
import hashlib
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time

ENGINE = os.path.realpath(sys.argv[1]) if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
LIB = os.path.join(ENGINE, "lib")
BOOTSTRAP = os.path.join(ENGINE, "scripts", "install", "alta-bootstrap")
PY = sys.executable
TMP = os.path.realpath(tempfile.mkdtemp(prefix="alta-machine-test-"))
passed, failed = [], []


def t(name, cond, detail=""):
    if cond:
        passed.append(name)
        print(f"PASS {name}")
    else:
        failed.append(name)
        print(f"FAIL {name}")
        if detail:
            print("  " + str(detail)[-3000:].replace("\n", "\n  "))


def write(path, text, mode=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    if mode is not None:
        os.chmod(path, mode)


def read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def fake(bindir, name, body):
    write(os.path.join(bindir, name), "#!/bin/bash\n" + body.lstrip("\n"), 0o755)


PRELUDE = f"""
import json, os, sys
sys.path.insert(0, {LIB!r})
import alta_machine as M
import alta_platform as P
"""


SUDO_FAKE = r"""
[ "$1" = -n ] || { echo "sudo without -n: $*" >> "$HOME/sudo.calls"; exit 1; }
shift
echo "sudo $*" >> "$HOME/sudo.calls"
[ "${FAKE_SUDO_DENY:-0}" = 1 ] && { echo "sudo: a password is required" >&2; exit 1; }
exec "$@"
"""
SCUTIL_FAKE = r"""
case "$1" in
  --get) cat "$HOME/scutil.$2" 2>/dev/null || echo "Test Mac" ;;
  --set) printf '%s\n' "$3" > "$HOME/scutil.$2" ;;
  *) exit 1 ;;
esac
"""
PMSET_FAKE = r"""
if [ "$1 $2" = "-g custom" ]; then
  echo "AC Power:"
  if [ -f "$HOME/pmset.ac" ]; then cat "$HOME/pmset.ac"; else printf ' sleep 0\n disksleep 0\n autorestart 1\n womp 1\n'; fi
  exit 0
fi
if [ "$1" = -c ]; then shift; : > "$HOME/pmset.ac"
  while [ $# -ge 2 ]; do printf ' %s %s\n' "$1" "$2" >> "$HOME/pmset.ac"; shift 2; done; exit 0; fi
exit 1
"""


class Case:
    """One temp HOME, its own fake bin dir and scripted terminal; run() a driver snippet in a child process."""

    def __init__(self, name):
        self.name = name
        self.dir = os.path.join(TMP, name)
        self.home = os.path.join(self.dir, "home")
        self.bin = os.path.join(self.dir, "bin")
        self.tmp = os.path.join(self.dir, "tmp")
        for d in (self.home, self.bin, self.tmp):
            os.makedirs(d, exist_ok=True)
        self.tty_out = os.path.join(self.dir, "tty.out")
        self.out = ""

    def fake(self, name, body):
        fake(self.bin, name, body)

    def answers(self, data):
        write(os.path.join(self.home, ".config", "alta", "onboarding.json"), json.dumps(data, ensure_ascii=False), 0o600)

    def run(self, code, tty=(), env=None, path_extra=(), timeout=120):
        tty_file = os.path.join(self.dir, "tty.json")
        write(tty_file, json.dumps(list(tty)))
        e = {"HOME": self.home, "PATH": ":".join([self.bin] + list(path_extra) + ["/usr/bin", "/bin", "/usr/sbin", "/sbin"]),
             "TMPDIR": self.tmp, "USER": "tester", "LANG": "en_US.UTF-8", "PYTHONIOENCODING": "utf-8",
             "PYTHONDONTWRITEBYTECODE": "1", "ALTA_MACHINE_FAKE_TTY": tty_file, "ALTA_MACHINE_FAKE_TTY_OUT": self.tty_out,
             "ALTA_PLATFORM_SECURITY": os.path.join(self.bin, "security"), "ALTA_OPEN_CMD": "/usr/bin/false",
             "ALTA_PLATFORM_APPS": os.path.join(self.dir, "Apps"), "ALTA_TG_RELOAD_SLEEP": "0",
             "ALTA_GATEWAY_POLL": "0", "ALTA_OC_RETRY_SLEEP": "0", "ALTA_NO_PREFETCH": "1",
             "ALTA_WHISPER_URL": "file:///nonexistent/alta-whisper-model"}   # never the real 550 MB download
        if not os.path.exists(e["ALTA_PLATFORM_SECURITY"]):
            fake(self.bin, "security", "exit 44\n")   # never this Mac's Keychain
        # never this Mac's sudo, name or power settings: sudo -n runs the command itself (logged), scutil and pmset
        # keep their state in files under the temp HOME (a server-ready AC section unless pmset.ac says otherwise)
        if not os.path.exists(os.path.join(self.bin, "brew")):   # never this Mac's Homebrew: everything listed, nothing installed
            fake(self.bin, "brew", '[ "$1" = list ] && exit 0; exit 1\n')
        for name, body in (("sudo", SUDO_FAKE), ("scutil", SCUTIL_FAKE), ("pmset", PMSET_FAKE)):
            e["ALTA_PLATFORM_" + name.upper()] = os.path.join(self.bin, name)
            if not os.path.exists(e["ALTA_PLATFORM_" + name.upper()]):
                fake(self.bin, name, body)
        os.makedirs(e["ALTA_PLATFORM_APPS"], exist_ok=True)
        e.update(env or {})
        argv = code if isinstance(code, list) else [PY, "-c", PRELUDE + code]
        try:
            p = subprocess.run(argv, env=e, cwd=self.dir, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, text=True, timeout=timeout, start_new_session=True)
            self.out, self.rc = p.stdout, p.returncode
        except subprocess.TimeoutExpired as x:
            self.out, self.rc = f"TIMEOUT {x}\n{x.stdout or ''}", -1
        return self.out

    @property
    def tty(self):
        return read(self.tty_out)

    def show(self):
        return f"--- out (rc {getattr(self, 'rc', '?')})\n{self.out}\n--- tty\n{self.tty}"


if sys.platform != "darwin":
    print("SKIP machine phase tests: macOS only (alta_platform has no other implementation yet)")
    print("MACHINE_TESTS_RC=0")
    sys.exit(0)

# ====================================================================== answers and the workflow selection
c = Case("answers")
c.answers({"telegram": "later", "briefing": "yes", "tablet": "ipad"})
out = c.run("""
print("TG=" + M.answers_get("telegram") + " NOTHING=" + M.answers_get("nothing"))
m = M.Machine("apply", M.Out("install"))
print("SEL1=" + M.welcome_selection(m, "sunrise"))
os.environ["ALTA_ANSWERS_IMPORTED"] = "0"
print("SEL2=" + M.welcome_selection(m, ""))
""", env={"ALTA_ANSWERS_IMPORTED": "1", "ALTA_ANSWERS_WORKFLOWS": "briefing,ipad"})
t("answers: Telegram 'later' read back, a missing answer is empty", "TG=later NOTHING=\n" in out, c.show())
t("answers: website answers select workflows without the app (google, rhythms added, no duplicates)",
  "SEL1=sunrise,google,rhythms,briefing,ipad\n" in out, c.show())
t("answers: nothing selected without imported answers", "SEL2=\n" in out, c.show())
out = c.run("""
print("CHECK=" + str(M.answers_save({"model": "claude"})) + str(M.answers_save({"token": "x"})) + str(M.answers_save({"tablet": "shell"})))
d = json.load(open(M.ANSWERS_FILE)); print("MERGED=" + d["model"] + d["telegram"])
print("MODE=%o" % (os.stat(M.ANSWERS_FILE).st_mode & 0o777))
""")
t("answers: saved merged and 0600; credentials and options not offered refused",
  "CHECK=TrueFalseFalse" in out and "MERGED=claudelater" in out and "MODE=600" in out, c.show())

c = Case("welcome-sel")
fx = os.path.join(c.dir, "fixture")
os.makedirs(os.path.join(fx, "install", "onboarding"))
shutil.copy(os.path.join(ENGINE, "install", "onboarding", "server.py"), os.path.join(fx, "install", "onboarding", "server.py"))
c.answers({"daemon_name": "Nova", "briefing": "yes", "tablet": "ipad", "import_ai": "no"})
out = c.run('m = M.Machine("apply", M.Out("install")); print("SEL=" + M.welcome_selection(m, "sunrise,ipad"))',
            env={"ALTA_WELCOME_STARTED": "1", "ALTA_WELCOME_TMP": fx, "ALTA_WELCOME_PY": PY})
t("welcome: the Alta window's answers (server.py --workflows) deduplicated into the selection",
  "SEL=sunrise,ipad,google,rhythms,briefing\n" in out, c.show())

# ====================================================================== "Daemon · rhythm" turned on once
c = Case("rhythm")
c.fake("openclaw", r"""
echo "$*" >> "$HOME/oc.log"
case "$1 $2" in
  "automations list") printf '{"jobs":[{"id":"a1","name":"Other","enabled":false},{"id":"r9","name":"Daemon \\u00b7 rhythm","declarationKey":"alta:rhythms:ritual","enabled":false}],"hasMore":false}' ;;
  "automations enable") echo '{"ok":true}' ;;
esac
""")
code = 'm = M.Machine("apply", M.Out("install")); M.rhythm_on(m)'
out = c.run(code)
log1 = read(os.path.join(c.home, "oc.log"))
t("rhythm: \"Daemon · rhythm\" turned on (automations enable r9), marker written",
  'Daemon · rhythm" is on' in out and "automations enable r9\n" in log1
  and os.path.isfile(os.path.join(c.home, ".config", "alta", "rhythm-enabled")), c.show() + log1)
os.unlink(os.path.join(c.home, "oc.log"))
c.run(code)
t("rhythm: never again once the marker is there (the owner may have turned it off)",
  not os.path.exists(os.path.join(c.home, "oc.log")), c.show())
code = 'm = M.Machine("apply", M.Out("install")); M.automations_on(m)'
out = c.run(code)
log1 = read(os.path.join(c.home, "oc.log"))
marker = os.path.join(c.home, ".local", "state", "alta", "bootstrap", "installed")
t("install's last step: every disabled automation turned on, then the install marker",
  "automations enable a1\n" in log1 and "automations enable r9\n" in log1 and os.path.isfile(marker) and "automations are on" in out,
  c.show() + log1)
os.unlink(os.path.join(c.home, "oc.log"))
c.run(code)
t("install's last step: never again once the marker is there (what the owner paused stays paused)",
  not os.path.exists(os.path.join(c.home, "oc.log")), c.show())

# ====================================================================== the dispatcher stays off without alta-protocol
c = Case("needs")
c.fake("openclaw", r"""
echo "$*" >> "$HOME/oc.log"
case "$1 $2" in
  "automations list") printf '{"jobs":[{"id":"a1","name":"Other","enabled":false},{"id":"d5","name":"Task board \\u00b7 dispatcher","declarationKey":"alta:task-board:dispatcher","enabled":false}],"hasMore":false}' ;;
  "automations enable") echo '{"ok":true}' ;;
esac
""")
code = 'm = M.Machine("apply", M.Out("install")); M.automations_on(m)'
out = c.run(code)
log1 = read(os.path.join(c.home, "oc.log"))
marker = os.path.join(c.home, ".local", "state", "alta", "bootstrap", "installed")
t("install's last step: the dispatcher stays off without alta-protocol, the others are turned on, marker written",
  "automations enable a1\n" in log1 and "automations enable d5" not in log1 and "needs alta-protocol" in out
  and os.path.isfile(marker), c.show() + log1)
c = Case("needs-ok")
c.fake("openclaw", r"""
echo "$*" >> "$HOME/oc.log"
case "$1 $2" in
  "automations list") printf '{"jobs":[{"id":"d5","name":"Task board \\u00b7 dispatcher","declarationKey":"alta:task-board:dispatcher","enabled":false}],"hasMore":false}' ;;
  "automations enable") echo '{"ok":true}' ;;
esac
""")
c.fake("alta-protocol", "exit 0\n")
out = c.run(code)
log1 = read(os.path.join(c.home, "oc.log"))
t("install's last step: the dispatcher is turned on when alta-protocol is installed",
  "automations enable d5\n" in log1 and "needs alta-protocol" not in out, c.show() + log1)

# ====================================================================== R2 the model
c = Case("model")
for b in ("brew", "ollama"):
    c.fake(b, "exit 0\n")
code = """
m = M.Machine("apply", M.Out("install"), non_interactive=True)
try:
    M.r2_model(m)
except M.Stop as e:
    print("STOP", e)
print("MODEL=%s LOCAL=%s" % (m.model, m.local_model))
if m.ollama_pull: m.ollama_pull.wait()
"""
out = c.run(code, env={"ALTA_MODEL": "codex"})
t("model: ALTA_MODEL=codex, no local download", "MODEL=codex LOCAL=\n" in out, c.show())
c.answers({"model": "claude"})
out = c.run(code)
t("model: the journey's answer is used", "MODEL=claude LOCAL=\n" in out, c.show())
os.unlink(os.path.join(c.home, ".config", "alta", "onboarding.json"))
out = c.run(code, env={"ALTA_MODEL": "bogus", "ALTA_LOCAL_MODEL": "qwen3:4b"})
t("model: nothing valid and no terminal means local, said so (install keeps install.sh's default)",
  "MODEL=local LOCAL=qwen3:4b\n" in out and "no model chosen" in out
  and os.path.isfile(os.path.join(c.home, "Library", "Logs", "alta-ollama-pull.log")), c.show())
os.unlink(os.path.join(c.home, ".config", "alta", "onboarding.json"))
out = c.run(code.replace("non_interactive=True", "non_interactive=False"), tty=["7", "2"])
t("model: the menu on the terminal (a wrong key asked again, 2 = Claude), saved with the answers",
  "MODEL=claude" in out and "Type 1, 2 or 3" in c.tty and '"model": "claude"' in read(os.path.join(c.home, ".config/alta/onboarding.json")),
  c.show())
os.unlink(os.path.join(c.home, ".config", "alta", "onboarding.json"))
out = c.run(code.replace("non_interactive=True", "non_interactive=False"), tty=["<EOF>"])
t("model: end of input at the menu stops with the re-run hint", "STOP input closed (Ctrl-D?): run the same command again" in out,
  c.show())
out = c.run(code.replace("non_interactive=True", "non_interactive=False"), env={"ALTA_MODEL_WAIT": "10", "ALTA_LOCAL_MODEL": "qwen3:4b"})
t("model: the menu wait is bounded (ALTA_MODEL_WAIT), then local", "MODEL=local" in out and "no model chosen" in out, c.show())
os.unlink(os.path.join(c.home, ".config", "alta", "onboarding.json"))
out = c.run("""
class R:
    def line(self, kind, where, text): print(f"LINE {kind} {where} | {text}")
needs = []
m = M.Machine("apply", M.Out("report", report=R(), need_fn=lambda k, q, **h: needs.append(k)), non_interactive=True)
print("RET=%s NEEDS=%s NEEDED=%s" % (M.r2_model(m), needs, sorted(m.needed)))
""")
t("model, report style (apply --machine): no model and no terminal is a need and a FAIL, nothing defaulted",
  "LINE FAIL R2 your-daemon | no model chosen" in out and "RET=fail NEEDS=['model'] NEEDED=['R2']" in out, c.show())
out = c.run('m = M.Machine("apply", M.Out("install")); m.model = "local"; M.r3_claude_code(m); print("CLAUDE=" + m.claude)')
t("model: Claude Code is installed only when Claude is the model", "Claude Code" not in out and "CLAUDE=\n" in out, c.show())

# ====================================================================== R3/R4 Claude Code signed in before OpenClaw
FAKE_CLAUDE = r"""
echo "claude $*" >> "$HOME/claude.calls"
case "$1" in
  --version) echo "2.1.330 (Claude Code)"; exit 0 ;;
  auth) case "$2" in
          status) n=$(( $(cat "$HOME/status.n" 2>/dev/null || echo 0) + 1 )); echo "$n" > "$HOME/status.n"
                  if [ -n "${FAKE_SIGNIN_AFTER:-}" ] && [ "$n" -ge "$FAKE_SIGNIN_AFTER" ]; then
                    [ "$(cat "$HOME/.fake-signed-in" 2>/dev/null)" = new ] || echo new > "$HOME/.fake-signed-in"
                    echo '{"hasCompletedOnboarding": true, "oauthAccount": {}}' > "$HOME/.claude.json"; fi
                  if [ -n "${FAKE_ONBOARD_AFTER:-}" ] && [ "$n" -ge "$FAKE_ONBOARD_AFTER" ] && { [ -z "${FAKE_SIGNIN_AFTER:-}" ] || [ "$n" -lt "$FAKE_SIGNIN_AFTER" ]; }; then
                    echo '{"hasCompletedOnboarding": true}' > "$HOME/.claude.json"; fi
                  [ -f "$HOME/.fake-signed-in" ] && echo "{\"loggedIn\": true, \"as\": \"$(cat "$HOME/.fake-signed-in")\"}" \
                    || echo '{"loggedIn": false}'; exit 0 ;;
          login) touch "$HOME/.fake-signed-in"; exit 0 ;;
        esac ;;
  -p) [ -z "${FAKE_CLAUDE_MUTE:-}" ] && [ -f "$HOME/.fake-signed-in" ] && grep -q '"hasCompletedOnboarding": true' "$HOME/.claude.json" 2>/dev/null \
        && { echo OK; exit 0; }; echo "Invalid API key · Please run /login" >&2; exit 1 ;;
  "") echo "INTERACTIVE pwd=$PWD"; exit 0 ;;
esac
exit 0
"""
CLAUDE_RUN = """
m = M.Machine("apply", M.Out("install")); m.model = "claude"
try:
    M.r3_claude_code(m); M.r4_claude_signin(m)
except M.Stop as e:
    print("FAIL", e)
print("CLAUDE_OK=%s" % m.claude_ok)
"""


def claude_case(name):
    c = Case(name)
    fake(os.path.join(c.home, ".local", "bin"), "claude", FAKE_CLAUDE)
    return c


def calls(c):
    return read(os.path.join(c.home, "claude.calls"))


def never_opened(c):
    return not re.search(r"^claude $", calls(c), re.M) and "auth login" not in calls(c)


FAST = {"ALTA_CLAUDE_POLL": "1"}
c = claude_case("cfresh")
c.run(CLAUDE_RUN, env=dict(FAST, FAKE_SIGNIN_AFTER="3"))
t("Claude fresh (card 6ab98a8a): never opens Claude Code itself, tells to run it in a second window, continues once it answers",
  "open a SECOND Terminal window" in c.tty and "cd ~/alta_system && claude" in c.tty and "signed in, and it answers" in c.out
  and "CLAUDE_OK=True" in c.out and never_opened(c) and "claude -p --no-session-persistence" in calls(c), c.show() + calls(c))
c = claude_case("copen")
c.run(CLAUDE_RUN, env=dict(FAST, FAKE_SIGNIN_AFTER="3", ALTA_OPEN_CMD="/usr/bin/true"))
cmd = os.path.join(c.home, ".config", "alta", "claude-signin.command")
t("Claude fresh, Terminal opens: Claude Code in a second window (a .command file that parses), then continues",
  "SECOND Terminal window just opened" in c.tty and os.access(cmd, os.X_OK) and "type /exit" in read(cmd)
  and subprocess.run(["bash", "-n", cmd]).returncode == 0 and never_opened(c), c.show())
c = claude_case("cdone")
write(os.path.join(c.home, ".fake-signed-in"), "")
write(os.path.join(c.home, ".claude.json"), '{"hasCompletedOnboarding": true}')
c.run(CLAUDE_RUN)
t("Claude already signed in and onboarded (the rerun): no wait, no launch, just the answer check",
  "signed in, and it answers" in c.out and "SECOND Terminal" not in c.tty and never_opened(c), c.show())
c = claude_case("csigned")
write(os.path.join(c.home, ".fake-signed-in"), "")
write(os.path.join(c.home, ".claude.json"), '{"oauthAccount": {}}')
c.run(CLAUDE_RUN, env=dict(FAST, FAKE_ONBOARD_AFTER="5"))
t("Claude signed in, first run not done (the M4 Pro case): waits for /exit in the other window, says so once",
  "signed in, and it answers" in c.out and c.tty.count("waiting for Claude Code's first run") == 1 and never_opened(c), c.show())
c = claude_case("cstale")
write(os.path.join(c.home, ".fake-signed-in"), "old\n")
c.run(CLAUDE_RUN, env=dict(FAST, FAKE_ONBOARD_AFTER="3", FAKE_SIGNIN_AFTER="7"))
lines = calls(c).splitlines()
p1 = next((i for i, l in enumerate(lines) if l.startswith("claude -p")), None)
s7 = [i for i, l in enumerate(lines) if l.startswith("claude auth status")][6:7]
t("Claude: an older sign-in left in the Keychain does not count; only the owner's sign-in in the window does",
  "signed in, and it answers" in c.out and p1 is not None and s7 and p1 > s7[0] and never_opened(c), c.show() + calls(c))
c = claude_case("cmute")
c.run(CLAUDE_RUN, tty=["skip"], env=dict(FAST, FAKE_CLAUDE_MUTE="1"))
t("Claude never answers: skip continues with a warning", "Claude Code not signed in: run 'claude' once" in c.out
  and "CLAUDE_OK=False" in c.out and never_opened(c), c.show())
c = claude_case("cwait")
c.run(CLAUDE_RUN, env=dict(FAST, ALTA_CLAUDE_WAIT="3"))
t("Claude wait is bounded (ALTA_CLAUDE_WAIT): warning, the install continues", "still not answering after" in c.out
  and never_opened(c), c.show())
c = claude_case("ceof")
c.run(CLAUDE_RUN, tty=["<EOF>"], env=dict(FAST, ALTA_CLAUDE_WAIT="3"))
t("Claude wait: end of input never hangs (stops with the re-run hint)", "FAIL input closed (Ctrl-D?)" in c.out and never_opened(c),
  c.show())
c = claude_case("cnotty")
c.run(CLAUDE_RUN.replace('M.Out("install"))', 'M.Out("install"), non_interactive=True)'))
t("Claude, no terminal: no wait, the install keeps install.sh's warning (and records a need)",
  "no terminal to wait for the Claude Code sign-in" in c.out and never_opened(c), c.show())

# claude_answers wants the word OK, not the letters (an expired-token error holds "ok": rehearsal 2026-11-29)
c = Case("cans")
for reply, want in (("OAuth token has expired. Please run /login", False), ("Invalid token", False), ("OK.", True), ("ok", True)):
    fake(c.bin, "fake-ans", f'echo "{reply}"\n')
    out = c.run(f'm = M.Machine("apply", M.Out("install")); m.claude = {os.path.join(c.bin, "fake-ans")!r}; print("ANS=%s" % M.claude_answers(m))')
    t(f"claude_answers: '{reply}' -> {want}", f"ANS={want}" in out, c.show())

# ====================================================================== the OpenClaw smoke turn (card 3be798e3)
c = Case("oc")
c.fake("openclaw", r"""
echo "openclaw $* cwd=$PWD" >> "$HOME/oc.calls"
if [ "${FAKE_OC_BUSY:-0}" -gt 0 ] && [ "$(grep -c 'agent exec' "$HOME/oc.calls")" -le "$FAKE_OC_BUSY" ]; then
  echo '{"ok":false,"final":"","error":{"message":"state is undergoing offline maintenance by sqlite-maintenance process 1; retry when it finishes"}}'; exit 0; fi
[ "${FAKE_OC_FINAL:-}" ] && printf '{"final":"%s","ok":true}\n' "$FAKE_OC_FINAL"; exit 0
""")
OA = """
m = M.Machine("apply", M.Out("install"))
print("ANSWERS" if M.oc_answers(m) else "SILENT"); print("CACHED" if M.oc_answers(m) else "")
print("LEFT=%d" % len(os.listdir(os.environ["TMPDIR"])))
"""
c.run(OA, env={"FAKE_OC_FINAL": "smoke-ok"})
oc_calls = read(os.path.join(c.home, "oc.calls"))
t("oc_answers: smoke-ok -> answers, cached (one call), every tool denied, in a temp dir (removed), not in $HOME",
  "ANSWERS" in c.out and "CACHED" in c.out and "LEFT=0" in c.out and oc_calls.count("\n") == 1
  and '--config-override {"tools":{"deny":["*"]}}' in oc_calls and f"cwd={c.home}\n" not in oc_calls and "--cwd " in oc_calls,
  c.show() + oc_calls)
os.unlink(os.path.join(c.home, "oc.calls"))
c.run(OA, env={"FAKE_OC_FINAL": "nope"})
t("oc_answers: wrong answer -> not answering", "SILENT" in c.out, c.show())
os.unlink(os.path.join(c.home, "oc.calls"))
c.run(OA, env={"FAKE_OC_FINAL": "Smoke OK."})
t("oc_answers: a small local model's 'Smoke OK.' (case, punctuation) -> answers", "ANSWERS" in c.out, c.show())
os.unlink(os.path.join(c.home, "oc.calls"))
c.run(OA, env={"FAKE_OC_FINAL": "smoke-ok", "FAKE_OC_BUSY": "2"})
t("oc_answers: Gateway state in maintenance -> waits and retries, then answers (no setup reopened)",
  "ANSWERS" in c.out and read(os.path.join(c.home, "oc.calls")).count("\n") == 3, c.show())

# ====================================================================== PATH directories searchable (card 06b6a2a6)
c = Case("pathdirs")
locked = os.path.join(c.dir, "locked")
os.makedirs(locked)
os.chmod(locked, 0)
out = c.run('print("\\n".join("BAD=" + d for d in M.path_dirs_unsearchable()))', path_extra=[locked])
os.chmod(locked, 0o755)
t("PATH check: a 000 directory in PATH is reported, a normal one is not", f"BAD={locked}\n" in out and f"BAD={c.bin}" not in out,
  c.show())

# ====================================================================== R5 the OpenClaw app: each failing stage named
c = Case("ocapp")
dmg = os.path.join(c.dir, "dmg-bytes")
write(dmg, "fake dmg bytes\n")
dmg_sum = hashlib.sha256(open(dmg, "rb").read()).hexdigest()
c.fake("curl", f"""
for a in "$@"; do case "$a" in https://api.github.com/*) api=1 ;; esac; done
if [ -n "${{api:-}}" ]; then
  printf '[{{"draft":false,"prerelease":false,"assets":[{{"name":"OpenClaw-2026.11.10-arm64.zip","browser_download_url":"https://x/zip","digest":"sha256:00"}},{{"name":"OpenClaw-2026.11.10-arm64.dmg","browser_download_url":"https://x/OpenClaw-2026.11.10-arm64.dmg","digest":"sha256:%s"}}]}}]' "${{FAKE_SUM:-{dmg_sum}}}"; exit 0
fi
[ -n "${{FAKE_DL_FAIL:-}}" ] && exit 22
while [ $# -gt 0 ]; do [ "$1" = -o ] && cp "{dmg}" "$2"; shift; done; exit 0
""")
c.fake("hdiutil", r"""
echo "hdiutil $*" >> "$HOME/hdiutil.calls"
if [ "$1" = attach ]; then
  [ -n "${FAKE_MOUNT_FAIL:-}" ] && { echo "hdiutil: attach failed - no mountable file systems" >&2; exit 1; }
  while [ $# -gt 0 ]; do [ "$1" = -mountpoint ] && mkdir -p "$2/OpenClaw.app"; shift; done; exit 0
fi
exit 0
""")
c.fake("codesign", "exit 0\n")
c.fake("spctl", "exit 0\n")
apps = os.path.join(c.dir, "Apps")
APP = 'M.oc_app_install(M.Out("install"))'
hd = os.path.join(c.home, "hdiutil.calls")
c.run(APP)
t("OpenClaw app: arm64 DMG picked (not the zip), sha256 matches GitHub's digest, mounted read-only, copied",
  "downloading OpenClaw-2026.11.10-arm64.dmg" in c.out and "OpenClaw.app installed (signed, notarized)" in c.out
  and os.path.isdir(os.path.join(apps, "OpenClaw.app")) and "attach -nobrowse -readonly -noautoopen" in read(hd), c.show())
shutil.rmtree(os.path.join(apps, "OpenClaw.app"))
os.unlink(hd)
c.run(APP, env={"FAKE_DL_FAIL": "1"})
t("OpenClaw app: a failed download says so (curl exit code), no mount",
  "download of OpenClaw-2026.11.10-arm64.dmg failed (curl exit 22)" in c.out and not os.path.exists(hd), c.show())
c.run(APP, env={"FAKE_SUM": "deadbeef"})
t("OpenClaw app: sha256 mismatch -> not mounted, not installed", "does not match GitHub's sha256" in c.out
  and not os.path.exists(hd) and not os.path.isdir(os.path.join(apps, "OpenClaw.app")), c.show())
c.run(APP, env={"FAKE_MOUNT_FAIL": "1"})
t("OpenClaw app: a failed mount says so with hdiutil's own message",
  "hdiutil could not mount OpenClaw-2026.11.10-arm64.dmg: hdiutil: attach failed - no mountable file systems" in c.out
  and not os.path.isdir(os.path.join(apps, "OpenClaw.app")), c.show())
os.makedirs(os.path.join(apps, "OpenClaw.app"))
c.run(APP)
t("OpenClaw app: already there -> nothing downloaded", "already in" in c.out and "downloading" not in c.out, c.show())

# ====================================================================== R11 Telegram: the Alta window's handoff
GOOD = "123456:" + "A" * 35
TG_RUN = """
m = M.Machine("apply", M.Out("install"))
M.r11_telegram(m)
late = os.environ.get("LATE")
if late:
    open(os.path.join(m.welcome_tmp, "telegram.json"), "w").write(late)
M.tg_pending(m)
tg = m.tg
print("TG_SKIP=%d TG_GROUP=%s EXPORT=%s%s" % (tg["skip"], tg["group"], os.environ.get("ALTA_TELEGRAM", ""), os.environ.get("ALTA_TELEGRAM_GROUP", "")))
"""


def tg_case(name, handoff, env=None, answers=None):
    c = Case(name)
    w = os.path.join(c.dir, "w")
    os.makedirs(w)
    if handoff:
        write(os.path.join(w, "telegram.json"), handoff, 0o600)
    if answers:
        c.answers(answers)
    c.fake("curl", f"""c="$(cat)"; case "$c" in *"bot{GOOD}/getMe"*) echo '{{"ok":true,"result":{{"id":42,"username":"nova_home_bot"}}}}' ;; *) echo '{{"ok":false}}' ;; esac\n""")
    c.fake("openclaw", f"""in=""; [ "$1 $2" = "secrets store" ] && in="$(cat)"
echo "argv=$* stdin=${{in:+got:$in}} env=${{TELEGRAM_BOT_TOKEN:+set}}" >> "{c.dir}/oc.log"
case "$1 $2" in "config get") exit 1 ;; esac; exit 0
""")
    c.run(TG_RUN, env=dict({"ALTA_WELCOME_TMP": w}, **(env or {})))
    c.oc = read(os.path.join(c.dir, "oc.log"))
    c.w = w
    return c


c = tg_case("tg-good", json.dumps({"token": GOOD, "group": "-1001234", "owner_id": "777"}))
t("Telegram handoff: read once and deleted", not os.path.exists(os.path.join(c.w, "telegram.json")), c.show())
t("Telegram handoff: bot checked, token to OpenClaw on stdin only, channel with --use-env, group and owner allowed",
  "bot @nova_home_bot and group -1001234, set up in the Alta window" in c.out
  and f"argv=secrets store set TELEGRAM_BOT_TOKEN --kind secret --value-file - stdin=got:{GOOD}" in c.oc
  and "argv=channels add --channel telegram --use-env stdin= env=set" in c.oc
  and "argv=config set channels.telegram.groups.-1001234" in c.oc
  and 'argv=config set channels.telegram.groupAllowFrom ["777"]' in c.oc, c.show() + c.oc)
t("Telegram handoff: the token never in an openclaw argv nor printed",
  all(GOOD not in l.split(" stdin=")[0] for l in c.oc.splitlines()) and GOOD not in c.out, c.show())
t("Telegram handoff: state after (not skipped, the group for alta-bootstrap)", "TG_SKIP=0 TG_GROUP=-1001234 EXPORT=-1001234" in c.out,
  c.show())
c = tg_case("tg-refused", json.dumps({"token": "999:" + "B" * 35, "group": "-1001234", "owner_id": "777"}))
t("Telegram refused token: dropped, nothing stored, Telegram later",
  not os.path.exists(os.path.join(c.w, "telegram.json")) and "the Telegram setup from the Alta window did not check out" in c.out
  and not c.oc and "TG_SKIP=1 TG_GROUP= EXPORT=skip" in c.out, c.show())
c = tg_case("tg-badgroup", json.dumps({"token": GOOD, "group": "12345", "owner_id": "777"}))
t("Telegram: a group id that is not a supergroup is dropped, not even checked",
  "did not check out" in c.out and not c.oc, c.show())
c = tg_case("tg-none", "")
t("Telegram, no handoff: later, as before", "later: your agent sets Telegram up with you after the install" in c.out, c.show())
c = tg_case("tg-late", "", env={"ALTA_WELCOME_STARTED": "1", "LATE": json.dumps({"token": GOOD, "group": "-1009876", "owner_id": "777"})},
            answers={"telegram": "yes"})
t("Telegram late handoff (Mac mini, 2026-12-02): picked up after the setup answers, group exported for the topics",
  "picked up after your setup answers" in c.out and "bot @nova_home_bot and group -1009876, set up in the Alta window" in c.out
  and not os.path.exists(os.path.join(c.w, "telegram.json")) and "argv=channels add --channel telegram --use-env stdin= env=set" in c.oc
  and GOOD not in c.out and "TG_SKIP=0 TG_GROUP=-1009876 EXPORT=-1009876" in c.out, c.show() + c.oc)
c = tg_case("tg-unfinished", "", env={"ALTA_WELCOME_STARTED": "1"}, answers={"telegram": "yes"})
t("Telegram: said yes, never finished in the window -> later, skipped for alta-bootstrap",
  "Telegram not finished in the Alta window" in c.out and not c.oc and "TG_SKIP=1 TG_GROUP= EXPORT=skip" in c.out, c.show())
c = tg_case("tg-journey-later", "", answers={"telegram": "later"})
t("Telegram: the journey's 'later' answer is read", "later (your answer in the journey)" in c.out, c.show())

# ====================================================================== gbrain in the Gateway
TOK = "gbrain_" + "k" * 40
c = Case("gbrain")
c.fake("gbrain", f"""echo "gbrain $*" >> "{c.dir}/calls"
[ "$1 $2" = "auth create" ] && printf 'Token created for "%s":\\n\\n  %s\\n\\nSave this token.\\n' "$3" "{TOK}"
exit 0
""")
c.fake("openclaw", f"""echo "openclaw $*" >> "{c.dir}/calls"
case "$1 $2" in "config get") [ -f "{c.dir}/entry" ] && exit 0; exit 1 ;; "config set") printf '%s' "$4" > "{c.dir}/entry" ;; esac
exit 0
""")
c.fake("launchctl", f'[ -f "{c.dir}/serve-up" ]\n')
GB = 'M.gbrain_into_gateway(M.Machine("apply", M.Out("install")))'
GENV = {"ALTA_BOOTSTRAP_LAUNCHCTL": os.path.join(c.bin, "launchctl")}
gcalls = os.path.join(c.dir, "calls")
c.run(GB, env=GENV)
t("gbrain: serve not running -> nothing minted", "your memory's server is not running yet" in c.out
  and "auth create" not in read(gcalls), c.show())
write(os.path.join(c.dir, "serve-up"), "")
write(gcalls, "")
envf = os.path.join(c.home, ".openclaw", ".env")
write(envf, "OTHER=1\n")
c.run(GB, env=GENV)
envs = read(envf).splitlines()
t("gbrain fresh: token minted once into .env (0600, other lines kept), reference in openclaw.json, Gateway restarted, never shown",
  "your agents reach your memory" in c.out and f"GBRAIN_MCP_BEARER={TOK}" in envs and "OTHER=1" in envs
  and stat.S_IMODE(os.stat(envf).st_mode) == 0o600 and "Bearer ${GBRAIN_MCP_BEARER}" in read(os.path.join(c.dir, "entry"))
  and TOK not in read(os.path.join(c.dir, "entry")) and TOK not in read(gcalls) and TOK not in c.out
  and "openclaw gateway restart" in read(gcalls) and read(gcalls).count("auth create openclaw-gateway --scopes read,write") == 1,
  c.show() + read(gcalls))
write(gcalls, "")
c.run(GB, env=GENV)
t("gbrain re-run: left as it is", not re.search(r"auth create|config set|restart", read(gcalls)), read(gcalls))
os.unlink(os.path.join(c.dir, "entry"))
write(gcalls, "")
c.run(GB, env=GENV)
t("gbrain entry lost: the saved token is reused (no second token)", "auth create" not in read(gcalls)
  and "openclaw config set mcp.servers.gbrain" in read(gcalls), read(gcalls))

# ====================================================================== voice in the Gateway
M_SRC = read(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lib", "alta_machine.py"))
c = Case("voice")
vcfg = os.path.join(c.dir, "cfg")
os.makedirs(vcfg, exist_ok=True)
c.fake("whisper-cli", "exit 0\n")
c.fake("openclaw", f"""echo "openclaw $*" >> "{c.dir}/calls"
f="{vcfg}/$3"
case "$1 $2" in "config get") [ -f "$f" ] && cat "$f" && exit 0; echo '{{"error":"unset"}}'; exit 1 ;;
                "config set") printf '%s' "$4" > "$f" ;; esac
exit 0
""")
src = os.path.join(c.dir, "model.src")
write(src, "fake whisper model\n")
VSHA = hashlib.sha256(b"fake whisper model\n").hexdigest()
VENV = {"ALTA_WHISPER_URL": "file://" + src, "ALTA_WHISPER_SHA": VSHA}
VM = 'M.voice_into_gateway(M.Machine("apply", M.Out("install")))'
vcalls = os.path.join(c.dir, "calls")
vmodel = os.path.join(c.home, ".local", "share", "alta", "models", "whisper", "ggml-large-v3-turbo-q5_0.bin")
c.answers({"language": "French"})
c.run(VM, env=dict(VENV, ALTA_WHISPER_SHA="0" * 64))
t("voice: a model with the wrong sha256 is never used", "did not download completely" in c.out
  and not os.path.exists(vmodel) and not os.path.exists(os.path.join(vcfg, "tools.media.models")), c.show())
c.run(VM, env=VENV)
ents = json.loads(read(os.path.join(vcfg, "tools.media.models")) or "[]")
t("voice fresh: model downloaded and checked, local whisper named as the audio model, audio on",
  "you can talk to your Daemon" in c.out and os.path.isfile(vmodel) and len(ents) == 1
  and ents[0]["command"].endswith("whisper-cli") and vmodel in ents[0]["args"] and "{{AttachmentPath}}" in ents[0]["args"]
  and read(os.path.join(vcfg, "tools.media.audio.enabled")) == "true"
  and "sha256" in read(os.path.join(os.path.dirname(vmodel), "SOURCE.md")), c.show() + read(vcalls))
vsrc = read(os.path.join(os.path.dirname(vmodel), "SOURCE.md"))
t("voice: SOURCE.md has the URL actually used, the commit, its date and the download date",
  "file://" + src in vsrc and "published 2024-10-29" in vsrc and re.search(r"downloaded \d{4}-\d{2}-\d{2}", vsrc) is not None, vsrc)
t("voice: the model URL is pinned to a commit, never a moving branch",
  "/resolve/main/" not in M_SRC and re.search(r'WHISPER_MODEL_REV = "[0-9a-f]{40}"', M_SRC) is not None)
if sys.platform == "darwin":
    t("voice fresh (macOS): Talk on the Mac's voice, in the owner's language",
      read(os.path.join(vcfg, "talk.provider")) == "system" and read(os.path.join(vcfg, "talk.speechLocale")) == "fr-FR",
      read(vcalls))
write(vcalls, "")
c.run(VM, env=VENV)
t("voice re-run: left as it is", "config set" not in read(vcalls) and "you can talk to your Daemon" in c.out, read(vcalls))
os.unlink(os.path.join(os.path.dirname(vmodel), "SOURCE.md"))
c.run(VM, env=VENV)
t("voice: a model already there without SOURCE.md gets one, nothing downloaded",
  "Downloading the voice model" not in c.out and "published 2024-10-29" in read(os.path.join(os.path.dirname(vmodel), "SOURCE.md")),
  c.show())
write(os.path.join(vcfg, "tools.media.models"), json.dumps([{"provider": "openai", "model": "x", "capabilities": ["audio"]}]))
write(os.path.join(vcfg, "talk.provider"), "elevenlabs")
write(vcalls, "")
c.run(VM, env=VENV)
t("voice: the owner's own audio model and Talk voice are kept", "config set" not in read(vcalls), read(vcalls))

# ====================================================================== R12 / R13 / R14 / R15: plan, apply, check
FAKE_BOOT = r'''
import hashlib, json, os, shutil, sys
mode, args = sys.argv[1], sys.argv[2:]
def opt(n):
    return args[args.index(n) + 1] if n in args else None
key = os.environ.get("OPENAI_API_KEY") or os.environ.get("VOYAGE_API_KEY") or ""
with open(os.environ["FAKE_BOOT_LOG"], "a") as f:
    f.write(f"{mode} args={' '.join(args)} token={'set' if os.environ.get('TELEGRAM_BOT_TOKEN') else 'unset'} "
            f"company={os.environ.get('ALTA_BOOTSTRAP_COMPANY','')} tg={os.environ.get('ALTA_TELEGRAM_GROUP','')} "
            f"openai={'set' if os.environ.get('OPENAI_API_KEY') else ''} voyage={'set' if os.environ.get('VOYAGE_API_KEY') else ''} "
            f"match={'yes' if key and hashlib.sha256(key.encode()).hexdigest() == os.environ.get('FAKE_KEY_SHA') else ''}\n")
if mode == "plan":
    slug, group = opt("--slug"), opt("--group")
    if opt("--answers"):
        shutil.copy(opt("--answers"), os.path.join(os.environ["HOME"], "answers.json"))
        a = json.load(open(opt("--answers"), encoding="utf-8"))
        slug = slug or a.get("slug"); group = group or (f"{slug}-os" if a.get("hosting") == "later" else None)
    typed = os.environ.get("FAKE_PLAN_INPUT", "").split("\\n")   # what the owner types at plan's own questions
    if not slug:
        print("Owner slug: ", end=""); slug = typed.pop(0).strip() if typed else ""
    if not group:
        print(f"GitLab group [{slug}-os]: ", end=""); group = (typed.pop(0).strip() if typed else "") or f"{slug}-os"
    if os.environ.get("FAKE_O1") != "fail":
        print(f"  OK    O1 owner             slug {slug}, group {group} (to be recorded in O4)")
    print("== summary: 12 DIFF, 0 FAIL, 0 WARN (plan)")
    sys.exit(int(os.environ.get("FAKE_PLAN_RC", "0")))
if mode == "apply":
    sys.exit(int(os.environ.get("FAKE_APPLY_RC", "0")))
if mode == "check":
    print("== summary: 0 DIFF, 0 FAIL, 1 WARN (check)")
    sys.exit(int(os.environ.get("FAKE_CHECK_RC", "0")))
'''
FAKE_GIT = r"""
case "${3:-}" in
  config) echo https://github.com/alta-system-os/alta.git ;;
  rev-parse)
    if [ "${4:-}" = --show-toplevel ]; then (cd "$2" && pwd -P)
    else echo "${FAKE_ENGINE_HEAD:-${ALTA_ENGINE_PIN:-}}"; fi ;;
  status) [ "${FAKE_ENGINE_DIRTY:-0}" = 0 ] || echo ' M scripts/install/alta-bootstrap' ;;
esac
exit 0
"""
BOOT_RUN = """
inst = M.Install(os.environ["FAKE_BOOT"])
inst.m.tg.update(token="FAKE_TG_TOKEN", group="-1001234567", skip=False)
inst.m.openclaw_ok = True
rc = None
try:
    inst.setup_and_apply()
    if os.environ.get("CASE_VERIFY") == "1":
        rc = inst.finish(inst.verify())
except M.Stop as e:
    print("FAIL", e, "-", M.RERUN)
print("RESULT owner=%s group=%s company=%s rc=%s" % (inst.owner or "", inst.group or "", os.environ.get("ALTA_BOOTSTRAP_COMPANY", ""), rc))
print("AFTER openai=%s voyage=%s" % (os.environ.get("OPENAI_API_KEY") and "set" or "", os.environ.get("VOYAGE_API_KEY") and "set" or ""))
"""
PIN = "1" * 40


def boot_case(name, tty=(), env=None, verify=False, gui=False, answers=None, prep=None):
    c = Case(name)
    eng = os.path.join(c.dir, "engine")
    os.makedirs(os.path.join(eng, ".git"))
    write(os.path.join(eng, "scripts", "install", "alta-bootstrap"), FAKE_BOOT)
    for b in ("openclaw", "gh", "uv", "node", "python3.13", "jq", "ollama", "ffmpeg", "bun", "gbrain", "claude"):
        c.fake(b, "exit 0\n")
    c.fake("git", FAKE_GIT)
    c.fake("brew", f'echo "brew $*" >> "{c.home}/boot.log"; [ "$1" = install ] && exit 0; exit 1\n')
    if answers:
        c.answers(answers)
    if prep:
        prep(c)
    e = {"FAKE_BOOT": os.path.join(eng, "scripts", "install", "alta-bootstrap"), "ALTA_ENGINE_DIR": eng,
         "FAKE_BOOT_LOG": os.path.join(c.home, "boot.log"), "ALTA_INSTALL_LOG": os.path.join(c.dir, "install.log"),
         "CASE_VERIFY": "1" if verify else "0"}
    if not gui:
        e["SKIP_GUI_APPS"] = "1"
    e.update(env or {})
    c.run(BOOT_RUN, tty=tty, env=e)
    c.boot = read(os.path.join(c.home, "boot.log"))
    return c


def boot_has(c, pattern):
    return re.search(pattern, c.boot, re.M) is not None


c = boot_case("asked", tty=[""], env={"FAKE_PLAN_INPUT": "bob\\n"}, verify=True)
t("plan runs without --slug (alta-bootstrap asks), never with the token", boot_has(c, r"^plan args= token=unset"), c.show() + c.boot)
t("apply gets the plan's answers as --slug/--group (no second question); token only in apply's env",
  boot_has(c, r"^apply args=--yes --slug bob --group bob-os token=set"), c.show() + c.boot)
t("owner slug asked exactly once", c.out.count("Owner slug") == 1, c.show())
t("check runs after apply, without the token", boot_has(c, r"^check args= token=unset"), c.boot)
t("verification all ok -> Done", "alta-bootstrap check: 0 DIFF, 0 FAIL" in c.out and "Done in" in c.out and "rc=0" in c.out, c.show())
t("numbered step banner with elapsed time", re.search(r"\[\d\d\] Your setup: who you are.*\(\dm\d\ds\)", c.out), c.show())
t("the Telegram group reaches plan and apply (ALTA_TELEGRAM_GROUP)", boot_has(c, r"^plan .* tg=-1001234567") and boot_has(c, r"^apply .* tg=-1001234567"), c.boot)
t("token never printed", "FAKE_TG_TOKEN" not in c.out and "FAKE_TG_TOKEN" not in c.tty, c.show())
t("Set up now? asked once on the terminal", c.tty.count("Set up your system now?") == 1, c.tty)

c = boot_case("pilot", tty=[""], env={"FAKE_PLAN_INPUT": "bob\\n", "ALTA_ENGINE_PIN": PIN, "ALTA_WITH": "briefing,ipad"}, verify=True)
t("pinned module selection preserved across plan, apply and check",
  boot_has(c, r"^plan args=--with briefing,ipad token=unset") and boot_has(c, r"^apply args=--yes --slug bob --group bob-os --with briefing,ipad token=set")
  and boot_has(c, r"^check args=--with briefing,ipad token=unset") and "Done in" in c.out, c.show() + c.boot)
c = boot_case("pilot-plan-fails", env={"ALTA_ENGINE_PIN": PIN, "ALTA_WITH": "unknown-module", "ALTA_OWNER": "bob", "ALTA_GROUP": "bob-os",
                                         "FAKE_PLAN_RC": "64"}, verify=True)
t("pinned plan failure does not apply", boot_has(c, r"^plan ") and not boot_has(c, r"^apply ") and "no apply attempted" in c.out,
  c.show() + c.boot)
c = boot_case("pilot-check-fails", tty=[""], env={"ALTA_ENGINE_PIN": PIN, "ALTA_OWNER": "bob", "ALTA_GROUP": "bob-os", "FAKE_CHECK_RC": "1"},
              verify=True)
t("pinned check cannot pass on a summary with nonzero exit (rc 1)",
  boot_has(c, r"^check ") and "Done in" not in c.out and "pinned alta-bootstrap check" in c.out and "rc=1" in c.out, c.show() + c.boot)
c = boot_case("pilot-dirty", env={"ALTA_ENGINE_PIN": PIN, "FAKE_ENGINE_DIRTY": "1"}, verify=True)
t("the pinned Engine is re-verified before any bootstrap code runs",
  "args=" not in c.boot and "Pinned Engine changed since checkout" in c.out, c.show() + c.boot)
c = boot_case("pilot-moved", env={"ALTA_ENGINE_PIN": PIN, "FAKE_ENGINE_HEAD": "2" * 40}, verify=True)
t("the pinned Engine at another commit: nothing runs", "args=" not in c.boot and "Pinned Engine changed since checkout" in c.out,
  c.show() + c.boot)
c = boot_case("pilot-notty", env={"ALTA_ENGINE_PIN": PIN, "ALTA_MACHINE_FAKE_TTY": ""})
t("pinned install with no terminal: stops (Run the pinned install in a Terminal window)",
  "Run the pinned install in a Terminal window" in c.out and "args=" not in c.boot, c.show())
c = boot_case("reserved", tty=[""], env={"FAKE_PLAN_INPUT": "alta\\nalta-system-os\\n"})
t("reserved slug confirmed in plan: apply gets ALTA_BOOTSTRAP_COMPANY=1 (not asked again)",
  boot_has(c, r"^apply args=--yes --slug alta --group alta-system-os token=set company=1"), c.show() + c.boot)
c = boot_case("helios", tty=[""], env={"ALTA_OWNER": "alta", "ALTA_BOOTSTRAP_COMPANY": "1"}, verify=True)
t("Helios command: no owner question, plan and apply get alta / alta-system-os",
  boot_has(c, r"^plan args=--slug alta --group alta-system-os token=unset company=1 tg=-1001234567")
  and boot_has(c, r"^apply args=--yes --slug alta --group alta-system-os token=set company=1") and "Owner slug" not in c.out,
  c.show() + c.boot)
c = boot_case("o1fail", tty=[""], env={"FAKE_PLAN_INPUT": "bob\\n", "FAKE_O1": "fail"})
t("no O1 line in plan: apply runs without guessed values", boot_has(c, r"^apply args=--yes token=set"), c.show() + c.boot)
c = boot_case("applyfail", tty=[""], env={"ALTA_OWNER": "bob", "FAKE_APPLY_RC": "3"}, verify=True)
t("apply failure: warning, FAIL line, re-run hint", "apply stopped (exit 3)" in c.out and "check(s) to fix" in c.out, c.show())
t("no check after a failed apply", not boot_has(c, r"^check"), c.boot)
c = boot_case("decline", tty=["n"], env={"ALTA_OWNER": "bob", "ALTA_GROUP": "bob-os"}, verify=True)
t("answer n: not applied", not boot_has(c, r"^apply") and "Not applied" in c.out, c.show() + c.boot)
c = boot_case("eof", tty=["<EOF>"], env={"ALTA_OWNER": "bob", "ALTA_GROUP": "bob-os"})
t("end of input at the apply prompt: not applied", not boot_has(c, r"^apply") and "Not applied" in c.out, c.show() + c.boot)
c = boot_case("onepass", tty=["y", ""], env={"ALTA_OWNER": "bob", "ALTA_GROUP": "bob-os"}, gui=True)
t("1Password: asked in Terminal mode, both casks on a yes (bounded), then apply",
  boot_has(c, r"^brew install --cask --quiet 1password$") and boot_has(c, r"^brew install --cask --quiet 1password-cli$")
  and boot_has(c, r"^apply ") and "Do you use 1Password" in c.tty, c.show() + c.boot)
c = boot_case("onepass-no", tty=["", ""], env={"ALTA_OWNER": "bob", "ALTA_GROUP": "bob-os"}, gui=True)
t("1Password: the default (Enter) installs nothing", "cask" not in c.boot and boot_has(c, r"^apply "), c.show() + c.boot)
APPSETUP = {"daemon_name": "Altaïs", "owner_name": "Cédric Dupont", "language": "French", "timezone": "Europe/Paris",
            "embeddings": "local", "onepassword": "yes", "setup": "done"}
c = boot_case("appsetup", env={"ALTA_WELCOME_STARTED": "1", "ALTA_SETUP_POLL": "1"}, gui=True, answers=APPSETUP)
t("setup from the Alta window: answers file, slug cedric from the owner's name (not the Daemon's), 1Password, no prompts",
  boot_has(c, r"^plan args=--non-interactive --answers ") and boot_has(c, r"^apply args=--yes --slug cedric --group cedric-os --answers ")
  and boot_has(c, r"^brew install --cask --quiet 1password$") and "Owner slug" not in c.out and "Set up your system now" not in c.tty
  and "Do you use 1Password" not in c.tty and "Cédric Dupont, French, Europe/Paris, memory local" in c.out, c.show() + c.boot)
try:
    a = json.load(open(os.path.join(c.home, "answers.json"), encoding="utf-8"))
except (OSError, ValueError):
    a = {}
t("answers file: slug, display name, embeddings ollama, hosting later, nothing else",
  a == {"slug": "cedric", "display_name": "Cédric Dupont", "language": "French", "timezone": "Europe/Paris",
        "embeddings": "ollama", "hosting": "later"}, a)
t("setup answers file removed after apply", not [n for n in os.listdir(c.tmp) if n.startswith("alta-setup.")], os.listdir(c.tmp))
c = boot_case("appwait", tty=["", "", ""], env={"ALTA_WELCOME_STARTED": "1", "ALTA_SETUP_POLL": "1", "ALTA_OWNER": "bob", "ALTA_GROUP": "bob-os"},
              gui=True)
t("window open, setup not answered: Enter falls back to the Terminal questions",
  "Answer there, or press Enter" in c.tty and "Do you use 1Password" in c.tty and boot_has(c, r"^apply args=--yes --slug bob"),
  c.show() + c.boot)
c = boot_case("skipboot", env={"SKIP_BOOTSTRAP": "1"})
t("SKIP_BOOTSTRAP=1: plan not run, said how", "SKIP_BOOTSTRAP=1: run" in c.out and not c.boot, c.show())

# the memory key pasted in the Alta window (cloud embeddings)
KEY = "sk-proj-" + "k" * 40
KSHA = hashlib.sha256(KEY.encode()).hexdigest()


def emb_case(name, handoff, cfg, key_sha=KSHA):
    def prep(c):
        w = os.path.join(c.dir, "w")
        os.makedirs(w)
        if handoff:
            write(os.path.join(w, "embeddings.json"), handoff, 0o600)
        os.makedirs(os.path.join(c.home, ".gbrain"))
        if cfg is not None:
            write(os.path.join(c.home, ".gbrain", "config.json"), cfg, 0o600)
    c = boot_case(name, tty=[""], env={"ALTA_OWNER": "bob", "ALTA_GROUP": "bob-os", "ALTA_WELCOME_TMP": os.path.join(TMP, name, "w"),
                                       "FAKE_KEY_SHA": key_sha}, prep=prep)
    c.cfg = os.path.join(c.home, ".gbrain", "config.json")
    c.w = os.path.join(c.dir, "w")
    return c


c = emb_case("emb-openai", json.dumps({"provider": "openai", "key": KEY}), '{"engine":"postgres"}')
t("memory key: handoff read once and deleted", not os.path.exists(os.path.join(c.w, "embeddings.json")), c.show())
t("memory key: in plan's and apply's environment only (never an argv), never printed",
  len(re.findall(r"openai=set voyage= match=yes", c.boot)) == 2 and KEY not in c.boot and KEY not in c.out, c.show() + c.boot)
try:
    cfg = json.load(open(c.cfg))
except (OSError, ValueError):
    cfg = None
t("memory key: saved in gbrain's config (merged, 0600), reported, environment clean after",
  cfg == {"engine": "postgres", "openai_api_key": KEY} and stat.S_IMODE(os.stat(c.cfg).st_mode) == 0o600
  and "your openai key is saved for your memory" in c.out and "AFTER openai= voyage=\n" in c.out, c.show())
VK = "pa-" + "v" * 30
c = emb_case("emb-voyage", json.dumps({"provider": "voyage", "key": VK}), "{}", hashlib.sha256(VK.encode()).hexdigest())
t("memory key: a Voyage key, same path (voyage_api_key)", "openai= voyage=set match=yes" in c.boot
  and json.load(open(c.cfg)).get("voyage_api_key") == VK, c.show() + c.boot)
c = emb_case("emb-bad", json.dumps({"provider": "openai", "key": "sk-short"}), "{}")
t("memory key malformed: dropped, deleted, nothing in env or config",
  not os.path.exists(os.path.join(c.w, "embeddings.json")) and "the memory key from the Alta window did not check out" in c.out
  and not re.search(r"openai=set|voyage=set", c.boot) and read(c.cfg) == "{}", c.show() + c.boot)
c = emb_case("emb-nocfg", json.dumps({"provider": "openai", "key": KEY}), None)
t("memory key, gbrain never initialised: config not created here, reported",
  not os.path.exists(c.cfg) and "your openai key could not be saved for your memory yet" in c.out, c.show())
c = emb_case("emb-none", "", "{}")
t("memory key, no handoff: nothing", not re.search(r"openai=set|voyage=set", c.boot) and "memory key" not in c.out
  and "key from the Alta window" not in c.out, c.show())

# owner presets (env only: nothing is asked about the owner before plan)
c = Case("presets")
code = 'i = M.Install("/x/scripts/install/alta-bootstrap"); print("OWNER=%s GROUP=%s" % (i.owner, i.group))'
t("presets: no env -> nothing preset", "OWNER= GROUP=\n" in c.run(code), c.show())
t("presets: ALTA_OWNER=alta + company -> group alta-system-os",
  "OWNER=alta GROUP=alta-system-os" in c.run(code, env={"ALTA_OWNER": "alta", "ALTA_BOOTSTRAP_COMPANY": "1"}), c.show())
t("presets: ALTA_OWNER/ALTA_GROUP kept as given", "OWNER=zoe GROUP=zoe-sys" in c.run(code, env={"ALTA_OWNER": "zoe", "ALTA_GROUP": "zoe-sys"}),
  c.show())

# ====================================================================== plan / apply --machine (report lines)
c = Case("machine-plan")
c.fake("openclaw", f'echo "openclaw $*" >> "{c.dir}/oc.calls"; case "$1" in --version) echo "OpenClaw 2026.11.10" ;; *) exit 1 ;; esac\n')
c.fake("gbrain", "exit 0\n")
c.fake("claude", f'echo "claude $*" >> "{c.dir}/claude.calls"; exit 0\n')
MP = """
class R:
    def line(self, kind, where, text): print(f"LINE {kind:<5} {where:<16} {text}")
needs = []
ok = M.machine_phase(dict(mode=os.environ.get("MODE", "plan"), non_interactive=True,
                          machine_steps=[s for s in os.environ.get("ONLY", "").split(",") if s]),
                     R(), lambda k, q, **h: needs.append(k))
print("OK=%s NEEDS=%s" % (ok, needs))
"""
before = sorted(os.listdir(c.home))
out = c.run(MP)
t("plan --machine: report lines under == machine for H1..H6 and R1..R11, nothing written, no paid call, no install",
  out.startswith("== machine") and "OK=True" in out and "LINE OK    H1 machine-nam" in out and "LINE OK    H3 cli-package   jq" in out
  and "LINE DIFF  H6 folders" in out and "LINE DIFF  R1 bun " in out
  and "LINE DIFF  R2 your-daemon" in out and re.search(r"LINE OK +R6 openclaw-cl +OpenClaw 2026.11.10", out)
  and "LINE OK    R10 openclaw-in" in out and "LINE OK    R11 telegram" in out and sorted(os.listdir(c.home)) == before
  and "agent exec" not in read(os.path.join(c.dir, "oc.calls")) and " -p" not in read(os.path.join(c.dir, "claude.calls")),
  c.show() + f"\nhome before {before} after {sorted(os.listdir(c.home))}\n" + read(os.path.join(c.dir, "oc.calls")))
out = c.run(MP, env={"MODE": "apply", "ONLY": "R2"})
t("apply --machine-step R2 with no model and no terminal: a need, a FAIL, the phase stops",
  "LINE FAIL  R2 your-daemon" in out and "OK=False NEEDS=['model']" in out and "R1 " not in out, c.show())

# ====================================================================== alta-bootstrap install, end to end
c = Case("cli-usage")
c.run([PY, BOOTSTRAP, "install", "extra"])
t("alta-bootstrap install: an unknown argument is a usage error (64)", c.rc == 64 and "usage: alta-bootstrap install" in c.out, c.show())


def install_case(name, tty, env, prep=None):
    c = Case(name)
    eng = os.path.join(c.dir, "engine")
    os.makedirs(os.path.join(eng, ".git"))
    write(os.path.join(eng, "scripts", "install", "alta-bootstrap"), FAKE_BOOT)
    fake(os.path.join(c.home, ".bun", "bin"), "bun", 'echo "1.3.4"\n')
    for b in ("git", "gh", "uv", "node", "python3.13", "jq", "ollama", "ffmpeg", "bun", "gbrain"):
        c.fake(b, "exit 0\n")
    c.fake("brew", f'echo "brew $*" >> "{c.home}/boot.log"; exit 0\n')
    c.fake("openclaw", f"""echo "openclaw $*" >> "{c.dir}/oc.calls"
case "$1 $2" in
  "--version "*) echo "OpenClaw 2026.11.10" ;;
  "agent exec") echo '{{"final":"smoke-ok"}}' ;;
  "agents list") echo '[{{"id":"main"}}]' ;;
  "channels status") echo '{{}}' ;;
esac
exit 0
""")
    os.makedirs(os.path.join(c.dir, "Apps", "OpenClaw.app"))
    keep = subprocess.Popen(["sleep", "60"])
    e = {"ALTA_BOOTSTRAP_SELF": os.path.join(eng, "scripts", "install", "alta-bootstrap"), "ALTA_ENGINE_DIR": eng,
         "FAKE_BOOT_LOG": os.path.join(c.home, "boot.log"), "ALTA_INSTALL_LOG": os.path.join(c.dir, "install.log"),
         "ALTA_INSTALL_STEP": "3", "ALTA_INSTALL_STEP_TOTAL": "24", "ALTA_INSTALL_T0": str(time.time()),
         "ALTA_INSTALL_WARNINGS": "\\n  - an earlier warning", "ALTA_SUDO_KEEPALIVE": str(keep.pid), "SKIP_GUI_APPS": "1",
         "TELEGRAM_BOT_TOKEN": "INHERITED_TOKEN"}
    e.update(env)
    if prep:
        prep(c, e)
    c.run([PY, BOOTSTRAP, "install"], tty=tty, env=e, timeout=300)
    time.sleep(0.2)
    c.keepalive_alive = keep.poll() is None
    if c.keepalive_alive:
        keep.kill()
    keep.wait()
    c.boot = read(os.path.join(c.home, "boot.log"))
    return c


c = install_case("install-ok", [""], {"ALTA_MODEL": "local", "ALTA_LOCAL_MODEL": "qwen3:4b", "ALTA_OWNER": "bob", "ALTA_GROUP": "bob-os"})
steps = re.findall(r"==> \[(\d\d)\] ([^\033]+)", c.out)
t("install: every step after install.sh's 3, numbered on (04 = Machine name ... Verification last), rc 0, Done",
  c.rc == 0 and steps and steps[0] == ("04", "Machine name") and ("09", "Bun (user) and gbrain") in steps
  and steps[-1][1] == "Verification"
  and [int(n) for n, _ in steps] == list(range(4, 4 + len(steps))) and "Done in" in c.out, c.show() + c.boot)
t("install: plan, apply (token never inherited) and check of alta-bootstrap, Telegram later",
  boot_has(c, r"^plan args=--slug bob --group bob-os token=unset") and boot_has(c, r"^apply args=--yes --slug bob --group bob-os token=unset")
  and boot_has(c, r"^check ") and "INHERITED_TOKEN" not in c.out, c.show() + c.boot)
t("install: install.sh's warnings carried over, Log line, the sudo keepalive stopped at the end",
  "an earlier warning" in c.out and f"Log: {os.path.join(c.dir, 'install.log')}" in c.out and not c.keepalive_alive, c.show())
t("install: the local model downloads in the background (brew services start ollama)", boot_has(c, r"^brew services start ollama$"), c.boot)


def stopped_prep(c, e):
    w = os.path.join(c.dir, "welcome")
    os.makedirs(w)
    srv = subprocess.Popen(["sleep", "30"])
    win = subprocess.Popen(["sleep", "30"])
    write(os.path.join(w, "server.pid"), str(srv.pid))
    e.update(ALTA_WELCOME_TMP=w, ALTA_WELCOME_PID=str(win.pid))
    c.procs = (srv, win)


c = install_case("install-stop", ["<EOF>"], {}, prep=stopped_prep)
done = os.path.join(c.dir, "welcome", "done.json")
try:
    dj = json.load(open(done))
except (OSError, ValueError):
    dj = {}
srv, win = c.procs
time.sleep(0.2)
t("install stopped (input closed at the model menu): FAIL line, re-run hint, Log, rc 1",
  c.rc == 1 and "FAIL" in c.out and "input closed (Ctrl-D?): run the same command again" in c.out and "Log: " in c.out, c.show())
t("install stopped: the Alta window says the install stopped, its worker stopped, the keepalive stopped",
  dj.get("stopped") is True and dj.get("ok") is False and win.poll() is not None and not c.keepalive_alive, json.dumps(dj))
for p in (srv, win):
    if p.poll() is None:
        p.kill()
    p.wait()

# ====================================================================== H1-H6 the machine itself (were install.sh's steps 1-9)
H_BREW = r"""
echo "brew $*" >> "$HOME/brew.calls"
case "$1 $2" in
  "list --formula") [ "$3" = jq ] && [ ! -f "$HOME/jq.done" ] && exit 1; exit 0 ;;
  "list --cask") [ -f "$HOME/cask.$3" ] && exit 0; exit 1 ;;
  "install --quiet") [ "$3" = jq ] && touch "$HOME/jq.done"; exit 0 ;;
  "install --cask") touch "$HOME/cask.$4"; exit 0 ;;
esac
exit 1
"""
H_RUN = """
M.PATH_REPAIRABLE = (os.environ["LOCKED"],)
m = M.Machine(os.environ["MODE"], M.Out("install"))
for _, fn in M.MACHINE_BASE:
    fn(m)
print("WARNS=%d" % len(m.out.warnings))
"""


def h_case(name):
    c = Case(name)
    c.fake("brew", H_BREW)
    c.locked = os.path.join(c.dir, "usr-local")
    os.makedirs(c.locked)
    os.chmod(c.locked, 0)
    write(os.path.join(c.home, "pmset.ac"), " sleep 1\n disksleep 10\n autorestart 0\n womp 1\n")
    return c


def h_run(c, mode, env=None):
    e = {"MODE": mode, "LOCKED": c.locked, "ALTA_COMPUTER_NAME": "Marie Mac"}
    e.update(env or {})
    c.run(H_RUN, env=e)
    return c.out


c = h_case("hplan")
h_run(c, "plan")
h_home = lambda c, *p: os.path.join(c.home, *p)
t("H1-H6 plan: says what it would do (rename, power, brew install jq, the casks, the 755 repair, the folders)",
  "rename this computer to Marie Mac (marie-mac.local)" in c.out and "never sleep on AC power" in c.out
  and "  brew install jq" in c.out and "brew install --cask obsidian" in c.out
  and f"{c.locked} is not searchable: set it to 755" in c.out and "create ~/alta_system, ~/.local/bin" in c.out, c.show())
t("H1-H6 plan: reads only (no sudo, no brew install, no rename, no folder)",
  not os.path.exists(h_home(c, "sudo.calls")) and " install" not in read(h_home(c, "brew.calls"))
  and not os.path.exists(h_home(c, "scutil.ComputerName")) and not os.path.isdir(h_home(c, "alta_system"))
  and "sleep 1" in read(h_home(c, "pmset.ac")), read(h_home(c, "brew.calls")) + read(h_home(c, "sudo.calls")))
h_run(c, "apply")
t("H1 apply: renamed through sudo -n scutil (ComputerName, HostName, LocalHostName = marie-mac)",
  read(h_home(c, "scutil.ComputerName")) == "Marie Mac\n" and read(h_home(c, "scutil.HostName")) == "marie-mac\n"
  and read(h_home(c, "scutil.LocalHostName")) == "marie-mac\n" and "ok\033[0m Marie Mac (marie-mac.local)" in c.out, c.show())
t("H2 apply: pmset -c sleep 0 disksleep 0 autorestart 1 womp 1 through sudo -n, read back",
  read(h_home(c, "pmset.ac")) == " sleep 0\n disksleep 0\n autorestart 1\n womp 1\n" and "the system does not (sleep 0" in c.out,
  c.show() + read(h_home(c, "sudo.calls")))
t("H3/H4 apply: only the missing formula and the casks are installed",
  "brew install --quiet jq" in read(h_home(c, "brew.calls")) and read(h_home(c, "brew.calls")).count("install --quiet") == 1
  and all(f"install --cask --quiet {k}" in read(h_home(c, "brew.calls")) for k in ("tailscale-app", "google-chrome", "obsidian"))
  and "jq (installed)" in c.out, read(h_home(c, "brew.calls")))
t("H5 apply: the unsearchable repairable directory set to 755 with sudo -n chmod; H6 folders created; no warning",
  stat.S_IMODE(os.stat(c.locked).st_mode) == 0o755 and f"sudo /bin/chmod 755 {c.locked}" in read(h_home(c, "sudo.calls"))
  and os.path.isdir(h_home(c, "alta_system")) and os.path.isdir(h_home(c, ".local", "bin")) and "WARNS=0" in c.out,
  c.show() + read(h_home(c, "sudo.calls")))
t("H1-H6: sudo never asked without -n", "without -n" not in read(h_home(c, "sudo.calls")), read(h_home(c, "sudo.calls")))
n_sudo, n_brew = read(h_home(c, "sudo.calls")).count("\n"), read(h_home(c, "brew.calls")).count("install")
h_run(c, "apply")
t("H1-H6 apply again: nothing to do (no sudo, no install), no warning",
  read(h_home(c, "sudo.calls")).count("\n") == n_sudo and read(h_home(c, "brew.calls")).count("install") == n_brew
  and "WARNS=0" in c.out, c.show())
h_run(c, "check")
t("H1-H6 check after apply: all ok, no change line", "WARNS=0" in c.out and "rename" not in c.out and "create" not in c.out, c.show())

c = h_case("hdeny")
h_run(c, "apply", {"FAKE_SUDO_DENY": "1"})
os.chmod(c.locked, 0o755)
t("H1/H2/H5 without admin rights (sudo -n refused): warnings with the fix, never a prompt, the run goes on",
  c.rc == 0 and "WARNS=3" in c.out and c.out.count("admin rights needed") == 2 and f"run 'sudo chmod 755 {c.locked}'" in c.out
  and os.path.isdir(h_home(c, "alta_system")), c.show())
c = Case("hkeep")
c.fake("brew", "exit 0\n")
c.run('m = M.Machine("apply", M.Out("install")); M.h1_machine_name(m); M.h4_apps(m)', env={"SKIP_GUI_APPS": "1"})
t("H1 without ALTA_COMPUTER_NAME keeps the name; H4 skipped with SKIP_GUI_APPS=1",
  "kept: Test Mac (set ALTA_COMPUTER_NAME to rename)" in c.out and "Apps" not in c.out
  and not os.path.exists(os.path.join(c.home, "sudo.calls")), c.show())
c.run('print("SLUG=" + M.host_slug("Marie\'s Mac 2"))')
t("host name slug: lower case, spaces to dashes, nothing else kept (as install.sh's tr did)", "SLUG=maries-mac-2\n" in c.out, c.show())

# ====================================================================== H1-H6 and R5 on Linux (ALTA_PLATFORM_OS=linux, apt)
L_LOG = 'echo "$(basename "$0") $*" >> "$HOME/linux.calls"\n'
c = Case("hlinux")
c.fake("hostnamectl", L_LOG + '[ "$1 $2" = "hostname --pretty" ] && { cat "$HOME/pretty" 2>/dev/null || echo box; }\n'
                      '[ "$1 $2" = "set-hostname --pretty" ] && echo "$3" > "$HOME/pretty"\n'
                      '[ "$1" = set-hostname ] && [ "$2" != --pretty ] && echo "$2" > "$HOME/host"; exit 0\n')
c.fake("hostname", 'cat "$HOME/host" 2>/dev/null || echo box\n')
c.fake("systemctl", L_LOG + 'case "$1" in is-enabled) [ -f "$HOME/masked" ] && echo masked || echo enabled ;; '
                    'mask) touch "$HOME/masked" ;; esac\n')
c.fake("dpkg-query", L_LOG + 'f="${!#}"; [ "$f" = jq ] && [ ! -f "$HOME/jq.done" ] && exit 1; printf "install ok installed"\n')
c.fake("apt-get", L_LOG + '[ "$1" = install ] && [ "${!#}" = jq ] && touch "$HOME/jq.done"; exit 0\n')
for cmd in ("uv", "ollama", "whisper-cli"):
    c.fake(cmd, "exit 0\n")
LX = {"ALTA_PLATFORM_OS": "linux", "ALTA_PLATFORM_PKG": "apt", "LOCKED": "/nonexistent", "ALTA_COMPUTER_NAME": "Marie Box",
      "ALTA_PLATFORM_WSL": "0"}
c.run(H_RUN, env=dict(LX, MODE="plan"))
plan_out = c.out
c.run(H_RUN, env=dict(LX, MODE="apply"))
lc, sc = read(os.path.join(c.home, "linux.calls")), read(os.path.join(c.home, "sudo.calls"))
t("Linux H1-H6 plan: hostnamectl rename, masked sleep targets, sudo apt-get install jq, desktop apps listed, no writes",
  "rename this computer to Marie Box (marie-box.local)" in plan_out and "  sudo apt-get install jq" in plan_out
  and "desktop apps are not installed on Linux" in plan_out and "obsidian.md" in plan_out
  and "never sleep on AC power" in plan_out, plan_out)
t("Linux H1-H6 apply: renamed with sudo -n hostnamectl, sleep targets masked, jq through sudo -n apt-get, no warning",
  read(os.path.join(c.home, "pretty")) == "Marie Box\n" and read(os.path.join(c.home, "host")) == "marie-box\n"
  and os.path.exists(os.path.join(c.home, "masked")) and "sleep.target suspend.target" in sc
  and "apt-get install -y -q jq" in sc and sc.count("apt-get update") == 1 and "WARNS=0" in c.out
  and os.path.isdir(os.path.join(c.home, "alta_system")), c.show() + sc + lc)
t("Linux H1-H6: no brew, scutil, pmset or Keychain call",
  not os.path.exists(os.path.join(c.home, "brew.calls")) and not os.path.exists(os.path.join(c.home, "scutil.ComputerName"))
  and "pmset" not in sc and "scutil" not in sc, sc)
c.run('m = M.Machine("apply", M.Out("install")); M.r5_openclaw_app(m); print("WARNS=%d" % len(m.out.warnings))', env=LX)
t("Linux R5: no OpenClaw app, the CLI and its systemd --user Gateway do the work; nothing downloaded",
  "no OpenClaw app on Linux" in c.out and "WARNS=0" in c.out, c.show())
c.run('print("APT=" + " ".join(M.verify_tools("local")))', env=LX)
apt_tools = c.out
c.run('print("BREW=" + " ".join(M.verify_tools("claude")))', env={**LX, "ALTA_PLATFORM_PKG": "brew"})
t("Linux verification: python3 (not python3.13), brew only when Homebrew is the package manager",
  "APT=git gh uv node python3 jq" in apt_tools and "brew" not in apt_tools
  and "BREW=brew git gh uv node python3 jq" in c.out and c.out.strip().endswith("claude"), apt_tools + c.out)

# WSL2 on Windows: the name and sleep are Windows' (install.ps1 sets powercfg), never hostnamectl or systemctl mask
for f in ("pretty", "host", "masked", "linux.calls", "sudo.calls"):
    if os.path.exists(os.path.join(c.home, f)):
        os.remove(os.path.join(c.home, f))
c.run(H_RUN, env=dict(LX, MODE="apply", ALTA_PLATFORM_WSL="1"))
lc, sc = read(os.path.join(c.home, "linux.calls")), read(os.path.join(c.home, "sudo.calls"))
t("WSL H1/H2: the Windows computer's name kept, sleep left to Windows, no set-hostname, no mask, no warning",
  "the Windows computer's name" in c.out and "set on the Windows side by install.ps1" in c.out and "WARNS=0" in c.out
  and "set-hostname" not in lc + sc and "mask" not in lc + sc and not os.path.exists(os.path.join(c.home, "masked")),
  c.show() + sc + lc)

# ====================================================================== the step titles install.sh counts (STEP_TOTAL)
src = read(os.path.join(LIB, "alta_machine.py"))
rids = re.findall(r'\.step\("([HR]\d+)"', src)
want = [f"H{i}" for i in range(1, 7)] + [f"R{i}" for i in range(1, 16)]
t("step titles: one o.step() per step, H1..H6 and R1..R15 (install.sh's STEP_TOTAL adds them)",
  sorted(set(rids), key=lambda r: (r[0] != "H", int(r[1:]))) == want and len(rids) == 21
  and re.search(r"^INSTALL_STEP_TITLES = 21$", src, re.M), rids)
t("no macOS-only call outside alta_platform in the machine phase",
  not re.search(r"\[\s*['\"](brew|launchctl|hdiutil|codesign|spctl|pmset|scutil|ditto|security|open)['\"]|/usr/bin/open|/bin/launchctl",
                src), "")

shutil.rmtree(TMP, ignore_errors=True)
print(f"machine: {len(passed)} passed, {len(failed)} failed")
print(f"MACHINE_TESTS_RC={0 if not failed else 1}")
sys.exit(0 if not failed else 1)
