"""alta_machine: alta-bootstrap's machine phase (H- and R-steps) and the `alta-bootstrap install` run.

These are the install steps that used to live in install.sh (its steps 1 to 14, except Homebrew and the Engine).
install.sh is now a thin bootstrapper: preflight, sudo, Homebrew with Python 3.13 and git, the early welcome window and
the pinned Engine; then it execs `alta-bootstrap install`, which runs these steps with the same messages, the same step
numbers and the same log.

  H1  machine name (ALTA_COMPUTER_NAME)    H4  apps (Tailscale, Chrome, Obsidian; SKIP_GUI_APPS=1 skips)
  H2  power: never sleep on AC              H5  PATH directories searchable (/usr/local(/bin) repaired)
  H3  CLI packages (Homebrew formulae)      H6  folders (~/alta_system, ~/.local/bin)
  R1  Bun (user) and gbrain               R9   OpenClaw Gateway service
  R2  your Daemon's model (local/claude/codex; Ollama sized to memory)
  R3  Claude Code (only when Claude is the model)
  R4  Claude Code sign-in                  R10  OpenClaw inference check (one live agent turn)
  R5  OpenClaw app (signed DMG)            R11  Telegram (the Alta window's handoff, later, or ALTA_TELEGRAM=ask)
  R6  OpenClaw CLI                         R12  your setup: the Alta window's answers, memory key, then plan   (install)
  R7  OpenClaw model provider              R13  1Password (optional, on a yes)
  R8  OpenClaw main agent id               R14  memory and core agents: apply, gbrain in the Gateway, rhythm (install)
                                           R15  verification                                                   (install)

Every step has plan / apply / check semantics. plan and check only read and never make a paid call (the inference check
and Claude's answer check run at apply only). H1-H6, R1-R11 and R13 also run inside `alta-bootstrap plan|apply|check
--machine` (report lines, like the system phase); R12, R14 and R15 drive alta-bootstrap itself and belong to `install`.
A question that cannot be asked (no terminal, --non-interactive, --json) becomes a need. `install` keeps install.sh's
behaviour there (the same warning and default), and records the need without printing it.

Operating-system calls go through alta_platform only. Secrets (the Telegram bot token, the memory key, the gbrain
token) are never in an argv, a log or the output: they travel on a child's stdin or in one child's environment.
"""
import base64
import json
import os
import re
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata

import alta_platform as P

HOME = os.path.expanduser("~")
ANSWERS_FILE = os.path.join(HOME, ".config", "alta", "onboarding.json")
C_BLUE, C_GREEN, C_YELLOW, C_RED, C_OFF = "\033[1;34m", "\033[1;32m", "\033[1;33m", "\033[1;31m", "\033[0m"
RERUN = "run the same command again"
EOF_MSG = f"input closed (Ctrl-D?): {RERUN}"
STEPS = {"H1": "Machine name", "H2": "Power: never sleep on AC, restart after power cut", "H3": "CLI packages",
         "H4": "Apps", "H5": "PATH directories", "H6": "Folders",
         "R1": "Bun (user) and gbrain", "R2": "Your Daemon's model", "R3": "Claude Code",
         "R4": "Claude Code sign-in (before the OpenClaw model provider)", "R5": "OpenClaw app", "R6": "OpenClaw CLI",
         "R7": "OpenClaw model provider (you choose it and sign in)", "R8": "OpenClaw main agent id",
         "R9": "OpenClaw Gateway service", "R10": "OpenClaw inference check (one live agent turn)",
         "R11": "Telegram (your agents' chat)", "R12": "Your setup: who you are, and where your memory lives",
         "R13": "1Password (optional: you chose it)", "R14": "Your setup: memory and core agents", "R15": "Verification"}
# install.sh runs 3 numbered steps before it hands over (Preflight, Homebrew, Alta System OS); these are the other
# step titles (STEP_TOTAL counts both)
INSTALL_STEP_TITLES = 21


def env(name, default=""):
    return os.environ.get(name, default)


def flag(name):
    return env(name, "0") == "1"


class Stop(Exception):
    """die(): the install stops here with a FAIL line and the re-run hint."""


# ------------------------------------------------------------------ the terminal (/dev/tty), or a scripted stand-in
class Tty:
    """The owner's terminal. Reads never fall back to stdin (under curl | bash it is the script). ALTA_MACHINE_FAKE_TTY
    (tests): a JSON list of inputs, a string per line typed, null for a timeout, "<EOF>" for end of input (Ctrl-D);
    once the list is used up every timed read times out and an untimed one ends. What would be written to the terminal
    goes to ALTA_MACHINE_FAKE_TTY_OUT."""

    def __init__(self):
        fake = env("ALTA_MACHINE_FAKE_TTY")
        self.fake = None
        if fake:
            with open(fake, encoding="utf-8") as f:
                self.fake = list(json.load(f))
            self.fake_out = env("ALTA_MACHINE_FAKE_TTY_OUT", os.devnull)
            self.ok = True
        else:
            self.ok = self._probe()

    @staticmethod
    def _probe():
        try:
            fd = os.open("/dev/tty", os.O_RDWR | os.O_NOCTTY)
            os.close(fd)
            return True
        except OSError:
            return False

    def write(self, text):
        if self.fake is not None:
            with open(self.fake_out, "a", encoding="utf-8") as f:
                f.write(text)
            return
        try:
            fd = os.open("/dev/tty", os.O_WRONLY | os.O_NOCTTY)
        except OSError:
            return
        try:
            os.write(fd, text.encode("utf-8", "replace"))
        finally:
            os.close(fd)

    def say(self, text=""):
        self.write(text + "\n")

    def read(self, timeout=None, hidden=False):
        """("line", text) | ("timeout", "") | ("eof", "")."""
        if self.fake is not None:
            if not self.fake:
                return ("timeout", "") if timeout else ("eof", "")
            v = self.fake.pop(0)
            if v is None:
                return ("timeout", "") if timeout else ("eof", "")
            if v == "<EOF>":
                return "eof", ""
            return "line", str(v)
        try:
            fd = os.open("/dev/tty", os.O_RDWR | os.O_NOCTTY)
        except OSError:
            return "eof", ""
        old = None
        try:
            if hidden:
                import termios
                old = termios.tcgetattr(fd)
                new = termios.tcgetattr(fd)
                new[3] &= ~termios.ECHO
                termios.tcsetattr(fd, termios.TCSANOW, new)
            buf, end = b"", (time.monotonic() + timeout) if timeout else None
            while True:
                left = None if end is None else max(0.0, end - time.monotonic())
                r, _, _ = select.select([fd], [], [], left)
                if not r:
                    return "timeout", ""
                ch = os.read(fd, 1)
                if not ch:
                    return ("line", buf.decode("utf-8", "replace")) if buf else ("eof", "")
                if ch == b"\n":
                    return "line", buf.decode("utf-8", "replace")
                buf += ch
        except OSError:
            return "eof", ""
        finally:
            if old is not None:
                import termios
                termios.tcsetattr(fd, termios.TCSANOW, old)
            os.close(fd)

    def stdin(self):
        """A file to give a child as its stdin when it must talk to the owner (the real terminal; /dev/null in tests)."""
        if self.fake is not None or not self.ok:
            return open(os.devnull, "rb")
        return open("/dev/tty", "rb")


# ------------------------------------------------------------------ output: install.sh's lines, or report lines
class Out:
    """style "install": install.sh's numbered steps ("==> [NN] title  (XmYYs)"), "  ok", "  !!" and the FAIL line;
    the welcome window's status and progress files follow every step. style "report": alta-bootstrap's report lines
    (OK, DIFF, WARN, FAIL) under "== machine", for plan / apply / check --machine."""

    def __init__(self, style="install", report=None, need_fn=None, stream=None):
        self.style, self.report, self.need_fn = style, report, need_fn
        self.stream = stream or sys.stdout
        self.n = int(env("ALTA_INSTALL_STEP", "0") or 0)
        self.total = int(env("ALTA_INSTALL_STEP_TOTAL", "0") or 0)
        t0 = env("ALTA_INSTALL_T0")
        self.t0 = float(t0) if re.fullmatch(r"\d+(\.\d+)?", t0) else time.time()
        raw = env("ALTA_INSTALL_WARNINGS")
        self.warnings = [w for w in raw.split("\\n  - ") if w] if raw else []
        self.needs = []
        self.where = ""
        self.welcome_tmp = env("ALTA_WELCOME_TMP")
        self.log = env("ALTA_INSTALL_LOG")

    def p(self, text=""):
        print(text, file=self.stream, flush=True)

    def elapsed(self):
        s = int(time.time() - self.t0)
        return f"{s // 60}m{s % 60:02d}s"

    def step(self, rid, title=None):
        title = title or STEPS[rid]
        self.where = f"{rid} " + re.sub(r"[^a-z0-9]+", "-", title.split(" (")[0].lower()).strip("-")[:11]
        if self.style == "report":
            return
        self.n += 1
        w = self.welcome_tmp
        if w and os.path.isdir(w):
            try:
                open(os.path.join(w, "status"), "w").write(title + "\n")
                open(os.path.join(w, "progress"), "w").write(f"{self.n} {self.total}\n")
            except OSError:
                pass
        self.p(f"\n{C_BLUE}==> [{self.n:02d}] {title}{C_OFF}  ({self.elapsed()})")

    def ok(self, text):
        if self.style == "report":
            self.report.line("OK", self.where, text)
        else:
            self.p(f"{C_GREEN}  ok{C_OFF} {text}")

    def warn(self, text):
        self.warnings.append(text)
        if self.style == "report":
            self.report.line("WARN", self.where, text)
        else:
            self.p(f"{C_YELLOW}  !!{C_OFF} {text}")

    def diff(self, text):
        if self.style == "report":
            self.report.line("DIFF", self.where, text)
        else:
            self.p(f"  {text}")

    def fail(self, text):
        if self.style == "report":
            self.report.line("FAIL", self.where, text)
        else:
            self.p(f"{C_RED}  FAIL{C_OFF} {text}")

    def say(self, text):
        self.p(f"  {text}")

    def need(self, key, question, **how):
        """A question this run cannot ask. Report style: alta-bootstrap's NEED line (and --json "need"). Install style:
        recorded only; the caller keeps install.sh's warning and default."""
        self.needs.append(dict(key=key, question=question, **how))
        if self.style == "report" and self.need_fn:
            self.need_fn(key, question, **how)

    def die(self, text):
        raise Stop(text)

    def to_log(self, text):
        if self.log:
            try:
                with open(self.log, "a", encoding="utf-8") as f:
                    f.write(text + "\n")
            except OSError:
                pass


# ------------------------------------------------------------------ small helpers
def run(argv, timeout=120, input_text=None, env_=None, cwd=None):
    return P.run(argv, timeout=timeout, input_text=input_text, env=env_, cwd=cwd)


def which(name):
    return shutil.which(name)


def path_prepend(*dirs):
    parts = os.environ.get("PATH", "").split(":")
    os.environ["PATH"] = ":".join([d for d in dirs if d not in parts] + parts)


def shell(script, out_stream, timeout=None, stdin=None):
    """A short shell pipeline (curl ... | bash installers), output to the given stream. rc."""
    try:
        p = subprocess.run(["/bin/bash", "-c", script], stdin=stdin or subprocess.DEVNULL, stdout=out_stream,
                           stderr=subprocess.STDOUT, timeout=timeout)
        return p.returncode
    except (OSError, subprocess.TimeoutExpired):
        return 1


def append_log_run(argv, log, stdin=None, env_=None, timeout=None):
    """Run argv with stdout and stderr appended to the install log (>>"$LOG")."""
    try:
        with open(log or os.devnull, "a") as f:
            return subprocess.run(argv, stdin=stdin or subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT,
                                  env=env_, timeout=timeout).returncode
    except (OSError, subprocess.TimeoutExpired):
        return 1


def tty_run(argv, tty):
    """A command that talks to the owner's terminal directly (OpenClaw's sign-in screens): nothing reaches the log."""
    if tty.fake is not None:
        return 1
    rc, _, _ = P.run(argv, timeout=None, tty=True)
    return rc


# ------------------------------------------------------------------ onboarding answers (~/.config/alta/onboarding.json)
CHOICES = {"telegram": ("yes", "later"), "briefing": ("yes", "no"), "tablet": ("remarkable", "ipad", "none"),
           "import_ai": ("yes", "no"), "model": ("local", "claude", "codex"), "updates": ("ask", "auto"),
           "backup": ("drive", "cloud", "later"), "embeddings": ("local", "cloud"), "onepassword": ("yes", "no"),
           "setup": ("done",)}
TEXT = {"daemon_name": 24, "briefing_time": 5, "briefing_topics": 1000, "first_priority": 140, "owner_name": 60,
        "language": 40, "timezone": 64}


def answers_check(data):
    """The same rules as install.sh's ANSWERS_PYCODE and install/onboarding/server.py validate(). dict or ValueError."""
    if not isinstance(data, dict) or not data:
        raise ValueError("not a set of answers")
    if set(data) - set(CHOICES) - set(TEXT):
        raise ValueError("unknown field (only onboarding answers are accepted)")
    for k, v in data.items():
        if not isinstance(v, str) or not v.strip() or any(ord(c) < 32 and c != "\n" for c in v):
            raise ValueError("empty or invalid answer: " + k)
        if k in CHOICES and v not in CHOICES[k]:
            raise ValueError("not one of the offered options: " + k)
        if k in TEXT and len(v) > TEXT[k]:
            raise ValueError("answer too long: " + k)
        if k == "briefing_time" and not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", v):
            raise ValueError("briefing_time: use HH:MM")
        if k == "timezone" and not re.fullmatch(r"UTC|[A-Za-z_]+(?:/[A-Za-z0-9_+\-]+)+", v.strip()):
            raise ValueError("timezone: use a name such as Europe/Paris")
    return {k: v.strip() for k, v in data.items()}


def answers_get(key, path=None):
    try:
        with open(path or ANSWERS_FILE, encoding="utf-8") as f:
            v = json.load(f).get(key, "")
    except (OSError, ValueError, AttributeError):
        return ""
    return v if isinstance(v, str) else ""


def answers_save(new, path=None):
    """Merge new answers over the saved ones (0600, atomic). False when refused."""
    path = path or ANSWERS_FILE
    try:
        new = answers_check(new)
    except ValueError:
        return False
    try:
        with open(path, encoding="utf-8") as f:
            saved = answers_check(json.load(f))
    except (OSError, ValueError):
        saved = {}
    saved.update(new)
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".onboarding-", dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(saved, f, ensure_ascii=False)
            f.write("\n")
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return True


def cfg_path():
    return env("ALTA_SYSTEM_TOML") or os.path.join(HOME, ".config", "alta", "system.toml")


def cfg_get(key):
    """A top-level `key = "value"` of system.toml (the same first-match reading as install.sh's sed)."""
    try:
        for line in open(cfg_path(), encoding="utf-8"):
            m = re.fullmatch(rf'{re.escape(key)} = "(.*)"', line.rstrip("\n"))
            if m:
                return m.group(1)
    except OSError:
        pass
    return ""


# ------------------------------------------------------------------ the run's state
class Machine:
    def __init__(self, mode="apply", out=None, tty=None, non_interactive=False):
        self.mode = mode                      # plan | apply | check
        self.out = out or Out()
        self.tty = tty or Tty()
        if non_interactive:
            self.tty.ok = False
        self.install = self.out.style == "install"
        self.log = self.out.log
        self.model = env("ALTA_MODEL")
        self.local_model = ""
        self.ollama_pull = None
        self.claude = ""
        self.claude_ok = False
        self.oc_live = False
        self.openclaw_ok = False
        self.prefetch = None
        self.tg = {"token": "", "group": "", "owner_id": "", "bot": "", "bot_id": "", "skip": False, "pending": False}
        self.handoff = ""
        self.setup_here = False
        self.welcome_tmp = env("ALTA_WELCOME_TMP")
        self.welcome_started = env("ALTA_WELCOME_STARTED") == "1"
        self.onepass = ""
        self.boot_rc = None
        self.needed = set()   # steps that stopped on a need (report apply): later steps that depend on them skip

    @property
    def writes(self):
        return self.mode == "apply"


# ------------------------------------------------------------------ H1-H6 the machine itself (were install.sh's steps 1-9)
# Packages (source: knowledge_base/06-deployment/modules). dev-tooling: gh (Alta System OS and open-source deps live on
# GitHub; glab comes later with GitLab hosting) uv gitleaks | openclaw-core: node sqlite (M4) | os-core-repo:
# python@3.13 (tomllib) | gbrain-local: ollama | backup: restic | voice/media: ffmpeg whisper.cpp | helpers: git jq
# ripgrep coreutils. install.sh already installed git and python@3.13 (alta-bootstrap runs on it).
FORMULAE = ("git", "gh", "uv", "gitleaks", "node", "python@3.13", "sqlite", "jq", "ripgrep", "coreutils", "ollama",
            "restic", "ffmpeg", "whisper.cpp")
# tailscale | chrome-real-browser (OpenClaw real browser) | obsidian. 1Password is optional: asked in the Alta window
# (or here), installed at R13 only on a yes.
CASKS_GUI = ("tailscale-app", "google-chrome", "obsidian")
# Repaired to the standard 755 when not searchable (owner unchanged); any other PATH directory is only reported.
PATH_REPAIRABLE = ("/usr/local", "/usr/local/bin")


def host_slug(name):
    return re.sub(r"[^a-z0-9-]", "", name.lower().replace(" ", "-"))


def h1_machine_name(m):
    o = m.out
    o.step("H1")
    name = env("ALTA_COMPUTER_NAME")
    if P.is_wsl():   # WSL takes the Windows computer's name
        o.ok(f"{P.computer_name() or '?'} (WSL: the Windows computer's name; rename it in Windows Settings)")
        return
    if not name:
        o.ok(f"kept: {P.computer_name() or '?'} (set ALTA_COMPUTER_NAME to rename)")
        return
    host = env("ALTA_HOST_NAME") or host_slug(name)
    if P.computer_name() == name and P.local_host_name() == host:
        o.ok(f"{name} ({host}.local)")
    elif not m.writes:
        o.diff(f"rename this computer to {name} ({host}.local)")
    elif P.set_computer_name(name, host):
        o.ok(f"{name} ({host}.local)")
    else:
        o.warn(f"could not rename this computer to {name} (admin rights needed): run the install command again")


def h2_power(m):
    o = m.out
    o.step("H2")
    if P.power_server_ok():
        o.ok(f"display still sleeps; the system does not ({P.power_describe()})")
    elif not m.writes:
        o.diff("never sleep on AC power, restart after a power cut (the display still sleeps)")
    elif P.power_set_server() and P.power_server_ok():
        o.ok(f"display still sleeps; the system does not ({P.power_describe()})")
    else:
        o.warn("could not set the power settings (admin rights needed): this computer may sleep and stop your agents")


def h3_packages(m):
    o = m.out
    o.step("H3")
    for f in FORMULAE + P.EXTRA_FORMULAE:
        if P.pkg_installed(f):
            o.ok(f)
        elif not m.writes:
            o.diff(P.pkg_hint(f))
        else:
            done, rc = P.pkg_install(f)
            if done:
                o.ok(f"{f} (installed)")
            elif rc == 2:   # Linux: not packaged by the distribution
                o.warn(f"{f} is not packaged here: {P.pkg_hint(f)}")
            else:
                o.warn(f"{P.pkg_hint(f)} failed")


def h4_apps(m):
    if flag("SKIP_GUI_APPS"):
        return
    m.out.step("H4")
    if not P.DESKTOP_APPS:
        m.out.ok("desktop apps are not installed on Linux; if you want them: "
                 + "; ".join(f"{c}: {P.pkg_hint(c, cask=True)}" for c in CASKS_GUI))
        return
    for c in CASKS_GUI:
        install_cask(m, c)


def h5_path_dirs(m):
    """Card 06b6a2a6: a root-owned 0700 /usr/local/bin (seen on the M4 Pro after 1Password's MCP link created it) makes
    every PATH lookup through it fail with EACCES instead of "not found": OpenClaw's onboarding stopped on "Codex
    detection failed". /usr/local(/bin) are repaired; any other unsearchable PATH directory is reported with its fix."""
    o = m.out
    o.step("H5")
    bad = path_dirs_unsearchable()
    if not bad:
        o.ok("every PATH directory is searchable")
    for d in bad:
        if d not in PATH_REPAIRABLE:
            o.warn(f"{d} (in PATH) is not searchable: run 'sudo chmod 755 {d}' or remove it from PATH")
        elif not m.writes:
            o.diff(f"{d} is not searchable: set it to 755 (owner unchanged)")
        elif P.as_admin(["/bin/chmod", "755", d]) and os.access(d, os.X_OK):
            o.ok(f"{d} was not searchable: set to 755 (owner unchanged)")
        else:
            o.warn(f"{d} is not searchable: run 'sudo chmod 755 {d}'")


def h6_folders(m):
    o = m.out
    o.step("H6")
    dirs = [os.path.join(HOME, "alta_system"), os.path.join(HOME, ".local", "bin")]
    missing = [d for d in dirs if not os.path.isdir(d)]
    if missing and not m.writes:
        o.diff("create " + ", ".join("~" + d[len(HOME):] for d in missing))
        return
    for d in missing:
        os.makedirs(d, exist_ok=True)
    o.ok("~/alta_system, ~/.local/bin")


MACHINE_BASE = (("H1", h1_machine_name), ("H2", h2_power), ("H3", h3_packages), ("H4", h4_apps),
                ("H5", h5_path_dirs), ("H6", h6_folders))


# ------------------------------------------------------------------ R1 Bun (user) and gbrain
def r1_bun_gbrain(m):
    o = m.out
    o.step("R1")
    bun = os.path.join(HOME, ".bun", "bin", "bun")
    if os.access(bun, os.X_OK):
        o.ok("bun " + run([bun, "--version"], timeout=30)[1].strip())
    elif not m.writes:
        o.diff("install bun for this user (bun.sh)")
    elif shell("curl -fsSL https://bun.sh/install | bash >/dev/null", o.stream) == 0:
        o.ok("bun installed")
    else:
        o.warn("bun install failed")
    path_prepend(os.path.join(HOME, ".local", "bin"), os.path.join(HOME, ".bun", "bin"))
    # G3: the gbrain install step, pinned to the stable branch. alta-bootstrap S3 then runs one shared
    # `gbrain serve --http` (G1); model names come from the gbrain config, not from script defaults (G2).
    if which("gbrain"):
        o.ok("gbrain present")
    elif not m.writes:
        o.diff("install gbrain (bun add -g github:garrytan/gbrain#stable)")
    else:
        try:
            rc = subprocess.run([which("bun") or bun, "add", "-g", "github:garrytan/gbrain#stable"],
                                stdin=subprocess.DEVNULL, stdout=o.stream, stderr=subprocess.STDOUT).returncode
        except OSError:
            rc = 1
        o.ok("gbrain installed") if rc == 0 else o.warn("gbrain install failed")


# ------------------------------------------------------------------ R2 your Daemon's model
MODELS = ("local", "claude", "codex")


def model_label(m):
    return {"local": "a local model (Ollama, on this computer)", "claude": "Claude", "codex": "Codex (ChatGPT)"}.get(m, m)


def local_model_for_ram():
    gb = P.memory_bytes() // 1073741824
    return "qwen3:14b" if gb >= 32 else "qwen3:8b" if gb >= 16 else "qwen3:4b"


def pull_log():
    p = os.path.join(P.logs_dir(), "alta-ollama-pull.log")
    return "~" + p[len(HOME):] if p.startswith(HOME + os.sep) else p


def local_model_start(m):
    """Ollama runs as your login service (it is the model now), and the model downloads while the rest installs."""
    if m.model != "local" or not m.writes:
        return
    m.local_model = env("ALTA_LOCAL_MODEL") or local_model_for_ram()
    P.pkg_service_start("ollama")
    log = os.path.join(P.logs_dir(), "alta-ollama-pull.log")   # pull_log(), shown with ~
    os.makedirs(os.path.dirname(log), exist_ok=True)
    script = 'for _ in $(seq 1 30); do ollama list >/dev/null 2>&1 && break; sleep 2; done; ollama pull "$1"'
    try:
        with open(log, "w") as f:
            m.ollama_pull = subprocess.Popen(["/bin/bash", "-c", script, "_", m.local_model], stdin=subprocess.DEVNULL,
                                             stdout=f, stderr=subprocess.STDOUT)
    except OSError:
        m.ollama_pull = None
    m.out.ok(f"downloading {m.local_model} in the background (log: {pull_log()})")


def r2_model(m):
    """local: an Ollama model on this Mac, nothing leaves it. claude / codex: your Claude or ChatGPT subscription.
    Order: ALTA_MODEL, the journey's answer, then a menu on this terminal (the Alta window can still answer it while
    the menu waits). Saved with the other answers; `openclaw configure` changes it later."""
    o = m.out
    o.step("R2")
    if m.model not in MODELS:
        m.model = answers_get("model")
    if m.model not in MODELS and not m.writes:
        o.diff("where your Daemon thinks: not chosen yet (asked at apply: local, Claude or Codex; default local)")
        return
    if m.model not in MODELS and m.tty.ok:
        t = m.tty
        t.write("  Where should your Daemon think? (change it any time later: openclaw configure)\n"
                "    1) On this Mac: a local model (Ollama). Nothing leaves your Mac. Free; slower; 16 GB of memory or more is best.\n"
                "    2) Claude: your Claude subscription. Smarter and faster; what you ask is sent to Anthropic.\n"
                "    3) Codex: your ChatGPT subscription. What you ask is sent to OpenAI.\n"
                "       Soon: large models in sealed, encrypted hardware (TEE), private like 1 and strong like 2.\n"
                + ("  You can also choose in the Alta window.\n" if m.welcome_started else "")
                + "  Type 1, 2 or 3 and press Enter: ")
        waited, bound = 0, int(env("ALTA_MODEL_WAIT", "3600"))
        while True:
            kind, ans = t.read(5)
            if kind == "eof":
                o.die(EOF_MSG)
            if kind == "line":
                m.model = {"1": "local", "2": "claude", "3": "codex"}.get(ans.strip(), "")
                if not m.model:
                    t.write("  Type 1, 2 or 3: ")
            if m.model in MODELS:
                t.write("\n")
                break
            m.model = answers_get("model")   # chosen in the Alta window
            if m.model in MODELS:
                t.write("\n")
                break
            waited += 5
            if waited >= bound:
                break
    if m.model not in MODELS:
        o.need("model", "where your Daemon thinks: local, claude or codex",
               answer="ALTA_MODEL=local|claude|codex, or the journey's model answer")
        if not m.install:
            o.fail("no model chosen and no terminal to ask: set ALTA_MODEL (local, claude or codex)")
            m.needed.add("R2")
            return "fail"
        m.model = "local"
        o.warn("no model chosen: a local model (change it later: openclaw configure)")
    if m.writes:
        answers_save({"model": m.model})
    o.ok(model_label(m.model))
    local_model_start(m)


def model_switched(m):
    """Claude chosen, then another mind picked in the Alta window (Claude would not connect): follow it."""
    if (m.model or "claude") != "claude":
        return False
    a = answers_get("model")
    if a not in MODELS or a == "claude":
        return False
    m.model = a
    m.out.ok(f"you chose {model_label(a)} in the Alta window instead of Claude")
    local_model_start(m)
    return True


# ------------------------------------------------------------------ R3 / R4 Claude Code, signed in BEFORE OpenClaw
# The OpenClaw model provider (R7) may be your Claude subscription through this CLI: it must be installed, signed in and
# past its first interactive run first, or the provider setup loops on "Claude not connected". This run never opens
# Claude Code itself (card 6ab98a8a): it detects an existing sign-in, otherwise it opens a second Terminal window with
# Claude Code in it and checks every few seconds, continuing on its own as soon as Claude Code answers (or on "skip").
# Every check is bounded and captured, never read through a pipe a leftover child process could hold open.
def r3_claude_code(m):
    if (m.model or "claude") != "claude":
        return
    o = m.out
    o.step("R3")
    local = os.path.join(HOME, ".local", "bin", "claude")
    if os.access(local, os.X_OK):
        o.ok(run([local, "--version"], timeout=30)[1].strip())
    elif not m.writes:
        o.diff("install Claude Code (claude.ai/install.sh)")
    elif shell("curl -fsSL https://claude.ai/install.sh | bash", o.stream) == 0:
        o.ok("claude installed")
    else:
        o.warn("Claude Code install failed")
    m.claude = local if os.access(local, os.X_OK) else (which("claude") or "")


def bounded(secs, argv, cwd=None):
    rc, out, _ = run(argv, timeout=secs, cwd=cwd)
    return rc, out


def claude_signed_in(m):
    rc, out = bounded(30, [m.claude, "auth", "status", "--json"])
    try:
        return json.loads(out).get("loggedIn") is True
    except (ValueError, AttributeError):
        return False


def claude_json():
    try:
        with open(os.path.join(HOME, ".claude.json"), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def claude_first_run_done():
    return claude_json().get("hasCompletedOnboarding") is True


def claude_answers(m):
    """One real answer, 120 s at most, run from $HOME. A whole word OK: an error such as "OAuth token has expired"
    holds the letters "ok" and must not count as an answer."""
    _, out = bounded(120, [m.claude, "-p", "--no-session-persistence", "Reply with the single word OK"], cwd=HOME)
    return re.search(r"(?<![A-Za-z0-9_])ok(?![A-Za-z0-9_])", out, re.I) is not None


def claude_ready(m):
    return claude_signed_in(m) and claude_first_run_done() and claude_answers(m)


def claude_stale(m):
    """An older sign-in kept in the Keychain with no Claude Code account on record (a reinstall after uninstall.sh)
    answers with that old token while the owner is still on the sign-in screen: only a sign-in made in the window
    counts then (cedric-mac-mini, 2026-12-02)."""
    if not claude_signed_in(m):
        return False
    acct = claude_json().get("oauthAccount")
    return acct is None or acct is False


def claude_auth_mark(m):
    return P.claude_credentials_mark() + "\n" + bounded(30, [m.claude, "auth", "status", "--json"])[1]


SIGNIN_STEPS = """  Connect Claude: 5 steps, about 2 minutes

  1. Pick a look for Claude Code (any theme) and press Enter.
  2. Choose "Claude account with subscription" (Pro or Max).
  3. Your browser opens: sign in to Claude, then click Authorize.
  4. Back here: press Enter through the notes, and answer Yes to trust the folder.
  5. When the > prompt appears, you're signed in: type /exit, then close this window.

  The install continues on its own once Claude answers."""


def signin_steps(t, poll):
    t.say("")
    t.say("  1. Pick a look for Claude Code (any theme) and press Enter.")
    t.say("  2. Choose \"Claude account with subscription\" (Pro or Max).")
    t.say("  3. Your browser opens: sign in to Claude, then click Authorize.")
    t.say("  4. In that window: press Enter through the notes, and answer Yes to trust the folder.")
    t.say("  5. When the > prompt appears, you're signed in: type /exit, then close that window.")
    t.say("")
    t.say(f"  This window checks every {poll} s and continues by itself.")
    t.say("  To continue without Claude Code, type skip and press Enter here.")


def r4_claude_signin(m):
    if not m.claude or not os.access(m.claude, os.X_OK):
        return
    o, t = m.out, m.tty
    o.step("R4")
    if not m.writes:
        if claude_signed_in(m) and claude_first_run_done():
            o.ok("signed in, first run done (the answer is checked at apply)")
        else:
            o.diff("sign in to Claude Code (apply opens it in a second Terminal window)")
        return
    if claude_signed_in(m):
        o.say("signed in: checking that Claude Code answers (up to 2 min)")
    if claude_ready(m):
        o.ok("signed in, and it answers")
        m.claude_ok = True
        return
    if not t.ok:
        o.need("claude_signin", "sign in to Claude Code: run 'claude' once in Terminal",
               answer="run 'claude' in Terminal, sign in, type /exit; then re-run")
        o.warn("no terminal to wait for the Claude Code sign-in: run 'claude' once in Terminal, then re-run this script")
        return
    os.makedirs(os.path.join(HOME, "alta_system"), exist_ok=True)
    poll, bound = int(env("ALTA_CLAUDE_POLL", "10")), int(env("ALTA_CLAUDE_WAIT", "1800"))
    signin = os.path.join(HOME, ".config", "alta", "claude-signin.command")
    P.terminal_command_file(signin, SIGNIN_STEPS, [m.claude])
    if m.welcome_started:
        # The Alta window signs in from the app (claude auth login, the browser opens on claude.ai); a second Terminal
        # window on top of it only confused people. It keeps a "Use Terminal instead" button for when that fails.
        t.say("  Claude Code is not signed in yet. In the Alta window, click \"Sign in to Claude\":")
        t.say("  your browser opens on claude.ai; sign in, click Authorize, and come back.")
        t.say("  (No Alta window? Open a SECOND Terminal window with Cmd+N and run:  cd ~/alta_system && claude)")
        t.say("")
        t.say(f"  This window checks every {poll} s and continues by itself.")
        t.say("  To continue without Claude Code, type skip and press Enter here.")
    elif P.open_in_terminal(signin):
        t.say("  Claude Code is not signed in yet. A SECOND Terminal window just opened with Claude Code in it.")
        t.say("  (If you don't see it, open one yourself with Cmd+N and run:  cd ~/alta_system && claude)")
    else:
        t.say("  Claude Code is not signed in yet. Leave this window open, open a SECOND Terminal window (Cmd+N) and run:")
        t.say("")
        t.say("      cd ~/alta_system && claude")
    if not m.welcome_started:
        signin_steps(t, poll)
    o.to_log("  waiting for the Claude Code sign-in (Alta window, or cd ~/alta_system && claude)")
    waited, noted = 0, False
    mark0 = claude_auth_mark(m) if claude_stale(m) else ""
    while True:
        kind, ans = t.read(poll)
        if kind == "eof":
            o.die(EOF_MSG)
        if kind == "line" and ans.strip() in ("skip", "SKIP"):
            o.warn("Claude Code not signed in: run 'claude' once, then re-run this script")
            break
        if model_switched(m):
            m.claude = ""
            break
        waited += poll
        if claude_signed_in(m) and (not mark0 or claude_auth_mark(m) != mark0):
            if claude_first_run_done() and claude_answers(m):
                o.ok("signed in, and it answers")
                m.claude_ok = True
                break
            if not noted and not claude_first_run_done():
                t.say("  signed in; waiting for Claude Code's first run to finish (type /exit at its prompt)")
                noted = True
        if waited >= bound:
            o.warn(f"Claude Code still not answering after {bound // 60} min: run 'claude' once, then re-run this script")
            break


# ------------------------------------------------------------------ R5 / R6 OpenClaw app and CLI (prefetched)
# Card 10ddaac5: nothing waits for the user. The app DMG and the CLI download while the user signs in to Claude in a
# second window; their own steps then only report (or redo in the foreground if needed).
OC_RELEASES = "https://api.github.com/repos/openclaw/openclaw/releases?per_page=30"
OC_RELEASES_PAGE = "https://github.com/openclaw/openclaw/releases"


def oc_app_asset():
    """(name, url, sha256) of the newest stable release's arm64 DMG, or None."""
    rc, out, _ = run(["curl", "-fsSL", "--retry", "3", OC_RELEASES], timeout=120)
    try:
        rels = json.loads(out) if rc == 0 else []
    except ValueError:
        rels = []
    for rel in rels if isinstance(rels, list) else []:
        if rel.get("draft") or rel.get("prerelease"):
            continue
        for a in rel.get("assets") or []:
            if re.fullmatch(r"OpenClaw-[0-9.]+-arm64\.dmg", a.get("name", "")):
                return a["name"], a.get("browser_download_url", ""), (a.get("digest") or "").replace("sha256:", "", 1)
    return None


def oc_app_install(o):
    if P.app_installed("OpenClaw"):
        o.ok(f"already in {P.apps_dir()}")
        return
    asset = oc_app_asset()
    if not asset or not asset[1]:
        o.warn(f"No arm64 DMG found (GitHub API unreachable or rate-limited?): download it from {OC_RELEASES_PAGE}")
        return
    name, url, digest = asset
    tmp = tempfile.mkdtemp()
    dmg = os.path.join(tmp, name)
    try:
        o.say(f"downloading {name}")
        # each stage reports its own failure (the old single "download or mount failed" hid which one)
        try:
            dl_rc = subprocess.run(["curl", "-fL", "--retry", "3", "--retry-delay", "3", "--retry-all-errors",
                                    "--progress-bar", "-o", dmg, url], stdin=subprocess.DEVNULL, stdout=o.stream,
                                   stderr=o.stream).returncode
        except OSError:
            dl_rc = 127
        if dl_rc != 0:
            o.warn(f"OpenClaw app: download of {name} failed (curl exit {dl_rc}): download it from {OC_RELEASES_PAGE}")
        elif digest and P.sha256_file(dmg) != digest:
            o.warn(f"OpenClaw app: {name} does not match GitHub's sha256 (incomplete download?): not installed, re-run this script")
        else:
            ok, stage, info = P.install_app_image(dmg)
            if ok:
                o.ok(f"{info} installed (signed, notarized)")
            elif stage == "mount":
                o.warn(f"OpenClaw app: hdiutil could not mount {name}: {info}")
            elif stage == "noapp":
                o.warn(f"OpenClaw app: no .app inside {name}")
            elif stage == "signature":
                o.warn("OpenClaw app failed the signature/Gatekeeper check: not installed")
            else:
                o.warn(f"OpenClaw app: copy to {P.apps_dir()} failed")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


OC_CLI_INSTALL = "curl -fsSL --proto '=https' --tlsv1.2 https://openclaw.ai/install.sh | bash -s -- --no-onboard --no-prompt"


def oc_find():
    if which("openclaw"):
        return True
    rc, out, _ = run(["npm", "prefix", "-g"], timeout=60)
    p = os.path.join(out.strip(), "bin")
    if rc == 0 and os.access(os.path.join(p, "openclaw"), os.X_OK):
        path_prepend(p)
    return bool(which("openclaw"))


def oc_version():
    return (run(["openclaw", "--version"], timeout=30)[1].strip().splitlines() or ["openclaw"])[0]


def prefetch_openclaw(m):
    if not m.writes or flag("ALTA_NO_PREFETCH"):
        return
    if (P.app_installed("OpenClaw") or not P.DESKTOP_APPS) and which("openclaw"):
        return
    os.makedirs(os.path.join(HOME, "alta_system"), exist_ok=True)
    log = os.path.join(HOME, "alta_system", ".install-openclaw-prefetch.log")

    def work():
        with open(log, "w") as f:
            po = Out("install", stream=f)
            try:
                if not flag("SKIP_OPENCLAW_APP") and P.DESKTOP_APPS:
                    oc_app_install(po)
                if not oc_find():
                    shell(OC_CLI_INSTALL, f)
            except Exception as e:  # a background download never stops the install; its own steps redo it
                f.write(f"prefetch: {e}\n")

    m.prefetch = threading.Thread(target=work, daemon=True)
    m.prefetch.start()
    m.out.ok(f"OpenClaw app and CLI downloading in the background (log: {log.replace(HOME, '~', 1)})")


def prefetch_join(m):
    if not m.prefetch:
        return
    if m.prefetch.is_alive():
        m.out.say("waiting for the background OpenClaw download to finish")
    m.prefetch.join()
    m.prefetch = None


def r5_openclaw_app(m):
    if flag("SKIP_OPENCLAW_APP"):
        return
    o = m.out
    o.step("R5")
    prefetch_join(m)
    if not P.DESKTOP_APPS:
        o.ok("no OpenClaw app on Linux: the CLI and its Gateway service (systemd --user) do the work")
    elif P.app_installed("OpenClaw"):
        o.ok(f"in {P.apps_dir()}")
    elif not m.writes:
        o.diff(f"install the OpenClaw app (newest signed arm64 DMG) in {P.apps_dir()}")
    else:
        oc_app_install(o)


def r6_openclaw_cli(m):
    if flag("SKIP_OPENCLAW_SETUP"):
        return
    o = m.out
    o.step("R6")
    prefetch_join(m)
    if oc_find():
        o.ok(oc_version())
        return
    if not m.writes:
        o.diff("install the OpenClaw CLI (openclaw.ai/install.sh --no-onboard)")
        return
    if shell(OC_CLI_INSTALL, o.stream) != 0:
        o.warn("OpenClaw CLI install failed (see log)")
    if oc_find():
        o.ok("installed: " + oc_version())
    else:
        o.warn("openclaw not on PATH after install")


# ------------------------------------------------------------------ R7 - R10 OpenClaw provider, agent, Gateway, check
# Docs: docs.openclaw.ai install/index, cli/onboard, cli/gateway. Every step checks first, so a re-run skips what is
# done. The model chosen in R2 is set up with no question at all (Codex: only OpenAI's browser sign-in): defaults are
# chosen for the user (quickstart, Gateway service, agent id main), every choice is editable later (openclaw configure).
# The interactive wizard stays as the fallback, or on demand with ALTA_OPENCLAW_WIZARD=1.
OC_SKIPS = ["--install-daemon", "--agent-name", "main", "--skip-channels", "--skip-skills", "--skip-search", "--skip-hooks",
            "--skip-ui"]
OC_WIZARD = ["openclaw", "onboard", "--classic", "--flow", "quickstart", "--install-daemon", "--agent-name", "main",
             "--skip-channels", "--skip-skills", "--skip-search", "--skip-hooks", "--skip-ui"]


def gateway_up():
    return run(["openclaw", "gateway", "status", "--require-rpc"], timeout=60)[0] == 0


def oc_quick_onboard(m):
    o = m.out
    base = ["openclaw", "onboard", "--non-interactive", "--accept-risk", "--flow", "quickstart"]
    if m.model == "claude":
        if not m.claude_ok:
            return False
        o.say("Setting up OpenClaw with your Claude subscription (no questions).")
        return append_log_run(base + ["--auth-choice", "anthropic-cli"] + OC_SKIPS + ["--suppress-gateway-token-output"],
                              m.log) == 0
    if m.model == "local":
        m.local_model = m.local_model or env("ALTA_LOCAL_MODEL") or local_model_for_ram()
        if m.ollama_pull:
            o.say(f"waiting for {m.local_model} to finish downloading (log: {pull_log()})")
            m.ollama_pull.wait()
            m.ollama_pull = None
        if run(["ollama", "show", m.local_model], timeout=60)[0] != 0 and \
                append_log_run(["ollama", "pull", m.local_model], m.log) != 0:
            return False
        o.say(f"Setting up OpenClaw with {m.local_model} on {P.HERE} (no questions).")
        return append_log_run(base + ["--auth-choice", "ollama", "--custom-model-id", m.local_model] + OC_SKIPS
                              + ["--suppress-gateway-token-output"], m.log) == 0
    if m.model == "codex":
        # OpenAI's sign-in is interactive only (browser): it talks to the terminal directly, never to the log
        if not m.tty.ok:
            return False
        o.say("Setting up OpenClaw with your ChatGPT subscription: your browser opens to sign in to OpenAI.")
        return tty_run(["openclaw", "onboard", "--accept-risk", "--flow", "quickstart", "--auth-choice", "openai"]
                       + OC_SKIPS, m.tty) == 0
    return False


def verify_tools(model):
    """The commands the final check looks for. Linux: the distribution's python3 (3.9+), and Homebrew only where it
    is the package manager (the Ubuntu VM run, 2026-12-03, reported 'missing: brew python3.13')."""
    tools = "brew git gh uv node python3.13 jq ollama ffmpeg bun gbrain openclaw".split()
    if P.NAME == "linux":
        tools = ["python3" if c == "python3.13" else c for c in tools if c != "brew" or P.pkg_manager() == "brew"]
    return tools + (["claude"] if model == "claude" else [])


def oc_answers(m):
    """Live check: one embedded agent turn (openclaw agent exec: temporary state dir, your ordinary config, the
    configured runtime, Claude CLI included). `models status --probe` needs the Gateway stopped and `models status
    --check` exits 1 for Claude CLI sign-in ("indeterminate"), so neither tells whether the model answers. One short
    paid call (~0.1 USD). Card 3be798e3: no tools and no workspace: the turn runs in an empty temp dir (--cwd, removed
    after) with every tool denied, bounded to 300 s; the JSON is captured, never read through a held-open pipe.
    A Gateway that just (re)started runs a short offline maintenance of its state database; a turn in that window
    fails with "undergoing offline maintenance ... retry when it finishes" (M4 Pro clean run, 2026-12-02), which is no
    answer about the model: wait and retry (up to ~2 min) instead of reopening the OpenClaw setup."""
    if m.oc_live:
        return True
    d = tempfile.mkdtemp()
    try:
        for _ in range(8):
            _, out, _ = run(["openclaw", "agent", "exec", "--json", "--cwd", d, "--timeout", "240", "--config-override",
                             '{"tools":{"deny":["*"]}}', "Reply with exactly: smoke-ok"], timeout=300, cwd=d)
            try:
                final = json.loads(out).get("final") or ""
            except (ValueError, AttributeError):
                final = ""
            # a small local model paraphrases: "Smoke OK." (qwen3:0.6b, Ubuntu VM, 2026-12-03) is an answer too
            if isinstance(final, str) and "smokeok" in re.sub(r"[^a-z]", "", final.lower()):
                m.oc_live = True
                break
            if not re.search(r"offline maintenance|retry when it finishes", out, re.I):
                break
            time.sleep(int(env("ALTA_OC_RETRY_SLEEP", "15")))
    finally:
        shutil.rmtree(d, ignore_errors=True)
    return m.oc_live


def alta_first_conversation(m):
    """Alta's BOOTSTRAP.md in the main workspace: the agent asks its last questions in chat (card 10ddaac5). Also run
    right after OpenClaw creates the main agent: the Alta window's chat opens as soon as OpenClaw answers, and
    OpenClaw's own first-run BOOTSTRAP.md then asked "What would you like to call me?" although the Daemon's name was
    already given (clean M4 Pro run, 2026-12-02). Never overwrites an existing Alta file."""
    if not m.writes:
        return
    ws = os.path.join(HOME, ".openclaw", "workspace")
    if not os.path.isdir(ws) or os.path.exists(os.path.join(ws, ".alta-onboarding-done")):
        return
    try:
        if "Alta: first conversation" in open(os.path.join(ws, "BOOTSTRAP.md"), encoding="utf-8").read():
            return
    except OSError:
        pass
    engine = env("ALTA_ENGINE_DIR") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    src = os.path.join(engine, "install", "onboarding", "BOOTSTRAP.md")
    if m.welcome_tmp and os.path.isfile(os.path.join(m.welcome_tmp, "install", "onboarding", "BOOTSTRAP.md")):
        src = os.path.join(m.welcome_tmp, "install", "onboarding", "BOOTSTRAP.md")
    tmp = os.path.join(ws, "BOOTSTRAP.md.tmp")
    try:
        shutil.copyfile(src, tmp)
        os.replace(tmp, os.path.join(ws, "BOOTSTRAP.md"))
        open(os.path.join(ws, ".alta-onboarding-done"), "a").close()
        m.out.ok("your agent will ask its last questions in the chat (BOOTSTRAP.md)")
    except OSError:
        if os.path.exists(tmp):
            os.unlink(tmp)
        m.out.warn(f"onboarding questions missing from {engine}/install/onboarding: run this script again")


def r7_provider(m):
    if flag("SKIP_OPENCLAW_SETUP") or not which("openclaw"):
        return
    o = m.out
    o.step("R7")
    if not m.writes:
        rc, out, _ = run(["openclaw", "config", "get", "agents.defaults.model.primary"], timeout=60)
        if rc == 0 and out.strip():
            o.ok(f"model provider configured: {out.strip()} (the live answer is checked at apply)")
        else:
            o.diff(f"set up OpenClaw with {model_label(m.model or 'local')} (openclaw onboard, no questions)")
        return
    # Only a live turn says the model answers: `models status --check` passed on a clean run (2026-12-02) while the
    # Claude CLI route was "indeterminate", so no setup ran and the inference check reopened the OpenClaw setup.
    if not P.user_services_ready():
        o.warn("the user service folder is writable by others: OpenClaw will not install its Gateway there")
    if oc_answers(m):
        o.ok("a model provider is already configured, and it answers")
    elif not flag("ALTA_OPENCLAW_WIZARD") and oc_quick_onboard(m):
        o.ok(f"OpenClaw set up with {model_label(m.model)} (change it later with 'openclaw configure')")
    elif m.tty.ok:
        o.say("The OpenClaw setup opens on this terminal: pick your AI provider and sign in (browser or key, masked).")
        if m.claude_ok:
            o.say(f"Claude Code is already signed in on {P.HERE} (step above), if you use your Claude subscription.")
        o.say("It also installs the Gateway as a background service. Channels come next, in this script.")
        if tty_run(OC_WIZARD, m.tty) != 0:
            o.warn("OpenClaw setup did not finish: re-run this script (it starts again here)")
    else:
        o.need("openclaw_onboard", "set up OpenClaw's model provider (sign-in on the terminal)",
               answer="run 'openclaw onboard --install-daemon', then re-run")
        o.warn("no terminal for the OpenClaw setup: run 'openclaw onboard --install-daemon', then re-run this script")


def r8_main_agent(m):
    """The engine (alta-bootstrap S1, skills mirror, automations) targets the agent id "main". --agent-name main keeps
    it; an older run where the owner typed a display name (e.g. "Altaïs" became id "alta-s") is reported here."""
    if flag("SKIP_OPENCLAW_SETUP") or not which("openclaw"):
        return
    o = m.out
    o.step("R8")
    rc, out, _ = run(["openclaw", "agents", "list", "--json"], timeout=60)
    try:
        ids = [a.get("id") for a in json.loads(out)] if rc == 0 else []
    except (ValueError, AttributeError, TypeError):
        ids = []
    if "main" in ids:
        o.ok("agent main present")
    elif not m.writes:
        o.diff("no agent with id 'main' yet (the OpenClaw setup creates it)")
    else:
        o.warn("no agent with id 'main' (openclaw agents list): the engine installs into 'main'. Run 'openclaw agents add "
               "main --workspace ~/.openclaw/workspace' and move the channel bindings, or re-run the onboarding with "
               "--agent-name main")
    alta_first_conversation(m)   # before the Alta window's chat can reach the Daemon


def r9_gateway(m):
    if flag("SKIP_OPENCLAW_SETUP") or not which("openclaw"):
        return
    o = m.out
    o.step("R9")
    if gateway_up():
        o.ok("running")
        return
    if not m.writes:
        o.diff("install and start the OpenClaw Gateway service (openclaw gateway install)")
        return
    run(["openclaw", "gateway", "install"], timeout=300)   # installs and starts; an existing service stays as it is
    if not gateway_up():
        run(["openclaw", "gateway", "start"], timeout=120)
    for _ in range(30):
        if gateway_up():
            break
        time.sleep(int(env("ALTA_GATEWAY_POLL", "2")))
    if gateway_up():
        o.ok("installed and running")
    else:
        o.warn("Gateway not reachable: run 'openclaw gateway status' (and 'openclaw doctor')")


def r10_inference(m):
    if flag("SKIP_OPENCLAW_SETUP") or not which("openclaw"):
        return
    o = m.out
    o.step("R10")
    if not m.writes:
        o.ok("not run in plan or check (one paid agent turn): apply runs it")
        return
    for attempt in (1, 2):
        if oc_answers(m):
            o.ok("the model answers")
            m.openclaw_ok = True
            break
        # First the same no-questions setup as R7 (your choice from the Alta window); the OpenClaw setup in this
        # Terminal only if that does not answer either.
        if attempt == 1 and not flag("ALTA_OPENCLAW_WIZARD") and oc_quick_onboard(m) and oc_answers(m):
            o.ok(f"the model answers (set up again with {model_label(m.model)})")
            m.openclaw_ok = True
            break
        if attempt == 1 and m.tty.ok:
            o.say("The model did not answer. The OpenClaw setup opens again: choose or re-sign the provider.")
            tty_run(OC_WIZARD, m.tty)
    if not m.openclaw_ok:
        o.warn("inference check failed: run 'openclaw agent exec \"Reply with exactly: smoke-ok\"' to see why, then re-run this script")


# ------------------------------------------------------------------ R11 Telegram
# O2 (known issues): the owner types the token here; no agent-driven setup tool is involved. The bot token is read
# hidden from the terminal, kept in memory (never in this process's environment, echoed, logged or written), stored in
# OpenClaw's secret store through stdin, and referenced from the config as a store SecretRef. Bot API calls pass the
# URL to curl on stdin (--config -), so the token never appears in a process list. The token is in the environment of
# exactly two commands, each for its own run: `openclaw channels add --use-env` (which validates it there) and
# `alta-bootstrap apply` (which pops it at start).
def tg_call(m, method, *kv):
    api = env("ALTA_TELEGRAM_API", "https://api.telegram.org")
    argv = ["curl", "-sS", "--max-time", "20", "--config", "-"]
    for x in kv:
        argv += ["--data-urlencode", x]
    _, out, _ = run(argv, timeout=30, input_text=f'url = "{api}/bot{m.tg["token"]}/{method}"\n')
    try:
        return json.loads(out)
    except ValueError:
        return {}


def setup_wait(m):
    """True once the Alta window has the setup answers (setup = done); False to answer in this Terminal instead (no
    window, Enter pressed, input closed, or ALTA_SETUP_WAIT seconds without an answer)."""
    if not m.welcome_started or m.setup_here:
        return False
    if answers_get("setup") == "done":
        return True
    t, poll, bound, waited = m.tty, int(env("ALTA_SETUP_POLL", "5")), int(env("ALTA_SETUP_WAIT", "3600")), 0
    if t.ok:
        t.write("  Your Daemon is asking a few setup questions in the Alta window (your name, memory, Telegram).\n"
                "  Answer there, or press Enter to answer here instead: ")
    while waited < bound:
        if t.ok:
            kind, _ = t.read(poll)
            if kind in ("line", "eof"):   # Enter, or input closed
                t.write("\n")
                m.setup_here = True
                return False
        else:
            time.sleep(poll)
        if answers_get("setup") == "done":
            if t.ok:
                t.write("\n")
            return True
        waited += poll
    if t.ok:
        t.write("\n")
    return False


def oc(argv, timeout=60, input_text=None, env_=None):
    return run(["openclaw"] + argv, timeout=timeout, input_text=input_text, env_=env_)


def tg_into_openclaw(m):
    """Into OpenClaw: secret store (stdin) -> store SecretRef in the config -> channel enabled (--use-env validates),
    the group allowed, the owner allowed in it."""
    o, tg = m.out, m.tg
    if oc(["secrets", "store", "set", "TELEGRAM_BOT_TOKEN", "--kind", "secret", "--value-file", "-"],
          input_text=tg["token"])[0] == 0:
        o.ok("token saved in OpenClaw's secret store (TELEGRAM_BOT_TOKEN)")
    else:
        o.warn("could not save the token in OpenClaw's secret store")
    rc, cur, _ = oc(["config", "get", "channels.telegram.botToken", "--json"])
    cur = cur.strip() if rc == 0 else ""
    if not cur:
        if oc(["config", "set", "channels.telegram.botToken", "--ref-provider", "default", "--ref-source", "store",
               "--ref-id", "TELEGRAM_BOT_TOKEN"])[0] == 0:
            o.ok("config: channels.telegram.botToken -> store SecretRef")
        else:
            o.warn("could not set the botToken SecretRef")
    else:
        try:
            ref = json.loads(cur)
            same = isinstance(ref, dict) and ref.get("source") == "store" and ref.get("id") == "TELEGRAM_BOT_TOKEN"
        except ValueError:
            same = False
        if same:
            o.ok("botToken SecretRef already set")
        else:
            o.warn("channels.telegram.botToken already holds another value: left as it is (check it with openclaw config get)")
    child_env = dict(os.environ, TELEGRAM_BOT_TOKEN=tg["token"])
    if oc(["channels", "add", "--channel", "telegram", "--use-env"], env_=child_env)[0] == 0:
        o.ok("Telegram channel enabled")
    else:
        o.warn("openclaw channels add --channel telegram failed")
    g = tg["group"]
    if oc(["config", "get", f"channels.telegram.groups.{g}"])[0] != 0 and \
            oc(["config", "set", f"channels.telegram.groups.{g}", '{"requireMention": false}', "--strict-json"])[0] == 0:
        o.ok(f"group {g} allowed (no @mention needed in your topics)")
    if tg["owner_id"] and oc(["config", "get", "channels.telegram.groupAllowFrom"])[0] != 0 and \
            oc(["config", "set", "channels.telegram.groupAllowFrom", json.dumps([tg["owner_id"]]), "--strict-json"])[0] == 0:
        o.ok(f"you (Telegram user {tg['owner_id']}) may talk to your agents in the group")
    time.sleep(int(env("ALTA_TG_RELOAD_SLEEP", "3")))   # config hot reload starts the channel
    for line in oc(["channels", "status", "--channel", "telegram", "--probe"])[1].splitlines()[:6]:
        o.p("   " + line)


def tg_from_window(m):
    """Set up in the Alta window (bot checked, group with Topics, bot admin, you confirmed): read once, then deleted."""
    o, tg = m.out, m.tg
    try:
        with open(m.handoff, encoding="utf-8") as f:
            d = json.load(f)
        d = d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        d = {}
    try:
        os.unlink(m.handoff)
    except OSError:
        pass
    tg["token"], tg["group"] = str(d.get("token") or ""), str(d.get("group") or "")
    owner = str(d.get("owner_id") or "")
    tg["owner_id"] = owner if owner.isdigit() else ""
    me = tg_call(m, "getMe") if tg["token"] and re.match(r"-100[0-9]", tg["group"]) else {}
    if me.get("ok") is True:
        tg["bot_id"], tg["bot"] = str(me["result"].get("id", "")), str(me["result"].get("username", ""))
        tg["skip"] = False
        o.ok(f"bot @{tg['bot']} and group {tg['group']}, set up in the Alta window")
        tg_into_openclaw(m)
    else:
        tg.update(token="", group="", skip=True)
        o.warn("the Telegram setup from the Alta window did not check out: your agent sets Telegram up with you later")


def tg_ask(m):
    """ALTA_TELEGRAM=ask: the old in-script setup (bot token hidden, group with Topics, bot admin, the owner)."""
    o, t, tg = m.out, m.tty, m.tg
    t.say("  Create a bot with @BotFather in Telegram (/newbot) and paste its token here (hidden), or type skip.")
    while True:
        t.write("  Bot token (or skip): ")
        kind, tok = t.read(hidden=True)
        if kind == "eof":
            o.die(EOF_MSG)
        t.write("\n")
        if tok in ("skip", "SKIP"):
            tg.update(token="", skip=True)
            break
        if not tok:
            continue
        tg["token"] = tok
        me = tg_call(m, "getMe")
        if me.get("ok") is True:
            tg["bot_id"], tg["bot"] = str(me["result"].get("id", "")), str(me["result"].get("username", ""))
            o.ok(f"bot @{tg['bot']}")
            break
        t.say("  Telegram refused that token. Paste it again, or type skip.")
    if tg["skip"]:
        o.ok("Telegram skipped: your agents run without topics")
        return
    t.say("")
    t.say("  Now, in Telegram:")
    t.say("    1. Create a group. In its settings, turn on Topics.")
    t.say(f"    2. Add @{tg['bot']} to the group and make it an admin with 'Manage topics'.")
    t.say("    3. Send any message in the group (e.g. hello).")
    title = ""

    def line():
        kind, ans = t.read()
        if kind == "eof":
            o.die(EOF_MSG)
        return ans.strip()

    while not tg["group"]:
        t.write("  Press Enter when done (or paste the group chat id, -100...): ")
        ans = line()
        if ans:
            cand = ans
        else:   # getUpdates: forum supergroups the bot has seen (messages or its own admin change)
            upd = tg_call(m, "getUpdates", 'allowed_updates=["message","my_chat_member"]')
            if upd.get("ok") is not True:
                t.say("  Cannot read the bot's updates (already used by a running Gateway?): paste the group chat id instead.")
                continue
            seen = []
            for u in upd.get("result") or []:
                c = (u.get("message") or {}).get("chat") or (u.get("my_chat_member") or {}).get("chat") or {}
                if c.get("type") == "supergroup":
                    row = (str(c.get("id")), c.get("title") or "")
                    if row not in seen:
                        seen.append(row)
            seen.sort()
            if not seen:
                t.say("  No group seen yet: check steps 1-3 (send a message after adding the bot), then Enter.")
                continue
            if len(seen) == 1:
                cand = seen[0][0]
            else:
                t.say("  Groups seen by the bot:")
                for i, (cid, ttl) in enumerate(seen, 1):
                    t.say(f"    {i}. {ttl} ({cid})")
                t.write("  Number: ")
                k = line()
                cand = seen[int(k) - 1][0] if k.isdigit() and 0 < int(k) <= len(seen) else ""
        if not re.match(r"-100[0-9]", cand):
            t.say(f"  '{cand}' is not a supergroup id (-100...).")
            continue
        chat = tg_call(m, "getChat", f"chat_id={cand}")
        if (chat.get("result") or {}).get("is_forum") is not True:
            t.say(f"  Group {cand}: Topics are off (or the bot is not in it). Turn on Topics, then Enter.")
            continue
        mem = (tg_call(m, "getChatMember", f"chat_id={cand}", f"user_id={tg['bot_id']}").get("result") or {})
        if not (mem.get("status") == "creator" or (mem.get("status") == "administrator" and mem.get("can_manage_topics"))):
            t.say(f"  @{tg['bot']} is not an admin with 'Manage topics' in that group. Fix it, then Enter.")
            continue
        tg["group"] = cand
        title = re.sub(r"[\x00-\x1f\x7f]", "", (chat.get("result") or {}).get("title") or "")
    o.ok(f"group '{title}' ({tg['group']}): topics on, @{tg['bot']} admin with Manage topics")
    # Who may talk to the agents (groupAllowFrom): the last human sender in the group, confirmed by the user. Done before
    # the channel is enabled: once the Gateway polls the bot, getUpdates is no longer ours to read.
    while not tg["owner_id"]:
        snd = None
        for u in tg_call(m, "getUpdates").get("result") or []:
            msg = u.get("message") or {}
            if str((msg.get("chat") or {}).get("id")) == tg["group"] and not (msg.get("from") or {}).get("is_bot"):
                snd = msg.get("from") or {}
        if snd:
            name = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "",
                          " ".join(x for x in (snd.get("first_name"), snd.get("last_name")) if x))
            user = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", snd.get("username") or "")
            t.write(f"  Last message in the group from: {name or '?'}{' @' + user if user else ''} "
                    f"(Telegram id {snd.get('id')}). Is this you? [Y/n] ")
            if line() not in ("n", "N", "no", "No", "non", "Non"):
                tg["owner_id"] = str(snd.get("id"))
                break
        t.write("  Send a message in the group yourself, then press Enter (or paste your Telegram user id, or type skip): ")
        ans = line()
        if ans in ("skip", "SKIP"):
            o.warn("no Telegram user allowed in the group yet: set channels.telegram.groupAllowFrom to your id")
            break
        if ans and not ans.isdigit():
            t.say(f"  '{ans}' is not a Telegram user id (digits only).")
        elif ans:
            tg["owner_id"] = ans
    if tg["owner_id"]:
        o.ok(f"you: Telegram user {tg['owner_id']}")
    tg_into_openclaw(m)


def tg_pending(m):
    """After the Alta window's setup answers (R12), before alta-bootstrap creates the topics: the bot and group finished
    in the window after R11 are picked up now; then what alta-bootstrap reads (ALTA_TELEGRAM=skip, or the group)."""
    tg = m.tg
    if tg["pending"]:
        if m.handoff and os.path.isfile(m.handoff) and os.path.getsize(m.handoff) > 0:
            tg_from_window(m)
        else:
            m.out.ok("Telegram not finished in the Alta window: your agent sets it up with you after the install")
    if tg["skip"]:
        os.environ["ALTA_TELEGRAM"] = "skip"
    elif tg["group"]:
        os.environ["ALTA_TELEGRAM_GROUP"] = tg["group"]


def r11_telegram(m):
    if flag("SKIP_OPENCLAW_SETUP") or not which("openclaw"):
        return
    o, tg = m.out, m.tg
    o.step("R11")
    if not m.writes:
        if cfg_get("telegram") == "skip":
            o.ok("skipped earlier (telegram = \"skip\" in system.toml)")
        elif oc(["config", "get", "channels.telegram.botToken"])[0] == 0:
            o.ok("bot configured" + (f", group {cfg_get('telegram_group')}" if cfg_get("telegram_group") else ""))
        else:
            o.ok("later: your agent sets Telegram up with you after the install (ALTA_TELEGRAM=ask: asked at apply)")
        return
    # The Alta window asks Telegram among the setup questions: wait for them (or Enter here), so its answer counts
    if m.welcome_started and not answers_get("telegram") and cfg_get("telegram") != "skip":
        setup_wait(m)
    m.handoff = os.path.join(m.welcome_tmp, "telegram.json") if m.welcome_tmp else ""
    if cfg_get("telegram") == "skip":
        tg["skip"] = True
        o.ok(f"skipped earlier (to add it: remove telegram = \"skip\" from {cfg_path()} and re-run)")
    elif cfg_get("telegram_group") and oc(["config", "get", "channels.telegram.botToken"])[0] == 0:
        tg["group"] = cfg_get("telegram_group")
        o.ok(f"bot configured, group {tg['group']} (topics: alta-bootstrap)")
    elif m.handoff and os.path.isfile(m.handoff) and os.path.getsize(m.handoff) > 0:
        tg_from_window(m)
    elif m.welcome_started and answers_get("telegram") == "yes":
        # Said yes in the Alta window, the bot and group not finished there yet: read after the window's setup questions
        # (R12), before alta-bootstrap creates the topics. Clean M4 run on cedric-mac-mini, 2026-12-02: the window's
        # handoff landed a few seconds after this step had already settled on "later", and was never read.
        tg.update(skip=True, pending=True)
        o.ok("you're setting Telegram up in the Alta window: picked up after your setup answers")
    elif answers_get("telegram") == "later":
        tg["skip"] = True
        o.ok("later (your answer in the journey): your agent sets Telegram up with you when you ask")
    elif env("ALTA_TELEGRAM", "later") != "ask":
        # Card 10ddaac5: not during the install; your agent sets Telegram up with you afterwards (it can drive the
        # browser). ALTA_TELEGRAM=ask keeps the old in-script setup.
        tg["skip"] = True
        o.ok("later: your agent sets Telegram up with you after the install")
    elif not m.tty.ok:
        o.need("telegram", "the Telegram bot token and group (ALTA_TELEGRAM=ask)",
               answer="re-run in Terminal, or answer skip there")
        o.warn("no terminal for the Telegram setup: re-run this script in Terminal (or answer skip there)")
    else:
        tg_ask(m)


# ------------------------------------------------------------------ R13 1Password (optional)
def install_cask(m, cask):
    o = m.out
    if P.pkg_installed(cask, cask=True):
        o.ok(cask)
        return
    if not m.writes:
        o.diff(P.pkg_hint(cask, cask=True))
        return
    secs = int(env("CASK_TIMEOUT", "900"))
    ok, rc = P.pkg_install(cask, cask=True, timeout=secs)
    if ok:
        o.ok(f"{cask} (installed)")
    elif rc == 2:
        o.warn(f"{cask} is not installed by this installer here: {P.pkg_hint(cask, cask=True)}")
    elif P.pkg_installed(cask, cask=True):
        o.warn(f"{cask} installed, but its setup step did not finish (stopped after {secs} s)")
    else:
        o.warn(f"brew install --cask {cask} failed or timed out: install it later with 'brew install --cask {cask}'")


def r13_onepassword(m):
    if m.onepass != "yes" or flag("SKIP_GUI_APPS"):
        return
    m.out.step("R13")
    install_cask(m, "1password")
    install_cask(m, "1password-cli")


# ------------------------------------------------------------------ the machine phase inside plan / apply / check
def machine_phase(opts, report, need_fn):
    """alta-bootstrap plan|apply|check --machine: H1-H6, R1-R11 (+ R13 on a saved 1Password yes) as report lines.
    True when apply may go on to the system phase."""
    print("== machine")
    why = P.supported()
    if why:
        report.line("FAIL", "machine", why)
        return False
    m = Machine(opts["mode"], Out("report", report=report, need_fn=need_fn), non_interactive=bool(opts.get("non_interactive")))
    only = set(opts.get("machine_steps") or [])
    steps = list(MACHINE_BASE) + [("R1", r1_bun_gbrain), ("R2", r2_model), ("R3", r3_claude_code), ("R4", r4_claude_signin),
             ("R5", r5_openclaw_app), ("R6", r6_openclaw_cli), ("R7", r7_provider), ("R8", r8_main_agent),
             ("R9", r9_gateway), ("R10", r10_inference), ("R11", r11_telegram), ("R13", r13_onepassword)]
    m.onepass = answers_get("onepassword")
    try:
        for rid, fn in steps:
            if only and rid not in only:
                continue
            if rid == "R4":
                prefetch_openclaw(m)
            if rid in ("R3", "R4", "R7") and "R2" in m.needed:
                continue
            if fn(m) == "fail" and m.writes:
                return False
    except Stop as e:
        report.line("FAIL", m.out.where or "machine", str(e))
        return False
    finally:
        prefetch_join(m)
    return True


# ------------------------------------------------------------------ install: R12 your setup, R14 apply, R15 check
def setup_answers_from_window(path, macos_user):
    """The Alta window's setup answers -> alta-bootstrap --answers: the owner slug from your own name (not the Daemon's),
    ASCII, first word, never a reserved one (else the macOS account name, else "owner"); hosting later."""
    with open(path, encoding="utf-8") as f:
        a = json.load(f)

    def slug(s):
        w = re.findall(r"[a-z][a-z0-9]*", unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower())
        return w[0][:32] if w and w[0] not in ("alta", "altasystem") else ""

    name = (a.get("owner_name") or "").strip()
    out = {"slug": slug(name) or slug(macos_user) or "owner", "hosting": "later"}
    if name:
        out["display_name"] = name
    for k in ("language", "timezone"):
        if a.get(k):
            out[k] = a[k].strip()
    emb = {"local": "ollama", "cloud": "cloud"}.get(a.get("embeddings"))
    if emb:
        out["embeddings"] = emb
    return out


EMB_SHAPE = {"openai": r"sk-[A-Za-z0-9_-]{20,200}", "voyage": r"pa-[A-Za-z0-9_-]{20,200}"}


def embeddings_key_from_window(path):
    """(provider, key) from the Alta window's handoff (cloud embeddings), or None. The file is deleted either way."""
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        d = {}
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass
    p, k = (d.get("provider"), d.get("key")) if isinstance(d, dict) else (None, None)
    if p not in EMB_SHAPE or not isinstance(k, str) or not re.fullmatch(EMB_SHAPE[p], k):
        return None
    return p, k


def gbrain_key_save(path, name, key):
    """The memory key into gbrain's own config file (where gbrain reads its keys): merged, written 0600, atomic. Only
    once gbrain init has written that file (alta-bootstrap S3): it is never created here."""
    try:
        with open(path, encoding="utf-8") as f:
            cfg = json.load(f)
    except (OSError, ValueError):
        return False
    if not isinstance(cfg, dict) or not key:
        return False
    cfg[name] = key
    fd, tmp = tempfile.mkstemp(prefix=".config-", dir=os.path.dirname(path))
    with os.fdopen(fd, "w") as f:
        json.dump(cfg, f, indent=2)
        f.write("\n")
    os.replace(tmp, path)
    return True


GBRAIN_MCP_ENTRY = ('{"url":"http://127.0.0.1:3131/mcp","transport":"streamable-http",'
                    '"headers":{"Authorization":"Bearer ${GBRAIN_MCP_BEARER}"}}')


def gbrain_into_gateway(m):
    """Your Daemon's memory, in the Gateway: alta-bootstrap loads the one shared `gbrain serve --http` (127.0.0.1:3131)
    but never mints or stores a token, so a fresh install had a brain no agent could reach ("gbrain not connected",
    clean run on a Mac mini, 2026-12-02). A token scoped read,write, kept only in ~/.openclaw/.env (0600) as
    GBRAIN_MCP_BEARER; openclaw.json holds the ${} reference only; the Gateway reads .env when it starts, so it is
    restarted once. The token stays in this process's memory: never in an argv, a log or the output."""
    o = m.out
    if not which("openclaw"):
        return
    gb = which("gbrain")
    if not gb:
        o.warn("your memory (gbrain) is not installed yet: run this command again")
        return
    if oc(["config", "get", "mcp.servers.gbrain"])[0] == 0:
        return   # connected already, any form: kept
    if not P.service_status("ai.altasystem.gbrain-mcp"):
        o.warn("your memory's server is not running yet: run this command again")
        return
    envf = os.path.join(HOME, ".openclaw", ".env")
    try:
        old = open(envf, encoding="utf-8").read().splitlines()
    except OSError:
        old = []
    if not any(l.startswith("GBRAIN_MCP_BEARER=gbrain_") for l in old):
        _, out, _ = run([gb, "auth", "create", "openclaw-gateway", "--scopes", "read,write"], timeout=60)
        tok = next((l.strip() for l in out.splitlines() if re.fullmatch(r"\s*gbrain_[A-Za-z0-9_-]+\s*", l)), "")
        if not re.fullmatch(r"gbrain_[A-Za-z0-9_-]{16,}", tok):
            o.warn("could not give your agents access to your memory: ask your Daemon (gbrain-local, shared serve)")
            return
        new = [l for l in old if not l.startswith("GBRAIN_MCP_BEARER=")] + ["GBRAIN_MCP_BEARER=" + tok]
        os.makedirs(os.path.dirname(envf), exist_ok=True)
        tmp = envf + ".alta-tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write("\n".join(new) + "\n")
        os.chmod(tmp, 0o600)
        os.replace(tmp, envf)
        tok = ""
    if oc(["config", "set", "mcp.servers.gbrain", GBRAIN_MCP_ENTRY, "--strict-json"])[0] != 0:
        o.warn("could not connect your memory to OpenClaw: ask your Daemon (gbrain-local, shared serve)")
        return
    oc(["gateway", "restart"], timeout=120)
    o.ok(f"your agents reach your memory (gbrain, on {P.HERE} only)")


# ------------------------------------------------------------------ voice: talk to your Daemon right after onboarding
# whisper.cpp ships in H3 since the first installer, but no model did: OpenClaw found whisper-cli, reported "model file
# not found" and fell back to any cloud key it had (or to nothing). The old private voice-transcription module was not
# carried over in the migration to this repo. One multilingual model, pinned by its sha256, kept under
# ~/.local/share/alta/models/whisper (same path on macOS and Linux), and named explicitly in OpenClaw's media models so a
# configured cloud key never wins over the local transcription.
WHISPER_MODEL = "ggml-large-v3-turbo-q5_0.bin"
WHISPER_MODEL_SHA = "394221709cd5ad1f40c46e6031ca61bce88931e6e088c188294c6d5a55ffa7e2"
WHISPER_MODEL_REV = "5359861c739e955e79d9a303bcbc70fb988958b1"   # ggerganov/whisper.cpp on Hugging Face, 2024-10-29
WHISPER_MODEL_URL = f"https://huggingface.co/ggerganov/whisper.cpp/resolve/{WHISPER_MODEL_REV}/{WHISPER_MODEL}"
WHISPER_MODEL_DATE = "2024-10-29"   # date of WHISPER_MODEL_REV upstream


def whisper_source(url, downloaded):
    """SOURCE.md next to the model (ARCHITECT.md "Downloaded assets": URL, version, date, licence)."""
    return (f"""# Source of the voice model

| what | version | date | source | licence | how it is used |
|---|---|---|---|---|---|
| whisper large-v3-turbo, ggml q5_0 (`{WHISPER_MODEL}`) | Hugging Face commit `{WHISPER_MODEL_REV}` | """
            f"""published {WHISPER_MODEL_DATE}, downloaded {downloaded} | {url} | MIT (whisper.cpp model repo; OpenAI Whisper weights, MIT) | downloaded by the Alta installer (step "memory and core agents"), run by whisper-cli for local transcription |

sha256: `{WHISPER_MODEL_SHA}` (checked before use).
""")
SPEECH_LOCALES = {"english": "en-US", "french": "fr-FR", "francais": "fr-FR", "français": "fr-FR",
                  "spanish": "es-ES", "german": "de-DE", "italian": "it-IT", "portuguese": "pt-PT",
                  "dutch": "nl-NL", "thai": "th-TH", "japanese": "ja-JP", "chinese": "zh-CN"}


def whisper_model_path():
    return os.path.join(HOME, ".local", "share", "alta", "models", "whisper", WHISPER_MODEL)


def whisper_cli():
    local = os.path.join(HOME, ".local", "bin", "whisper-cli")
    return which("whisper-cli") or (local if os.access(local, os.X_OK) else "")


def whisper_model_ready():
    p = whisper_model_path()
    return os.path.isfile(p) and P.sha256_file(p) == env("ALTA_WHISPER_SHA", WHISPER_MODEL_SHA)


def oc_json(path):
    """The value at a config path, or None when unset (an unset path exits non-zero and may print an error on stdout)."""
    rc, out, _ = oc(["config", "get", path])
    if rc != 0 or not out.strip():
        return None
    try:
        return json.loads(out)
    except ValueError:
        return out.strip()


def audio_models_set(models):
    return isinstance(models, list) and any("audio" in (e.get("capabilities") or []) for e in models if isinstance(e, dict))


def voice_into_gateway(m):
    """So the owner can talk to the Daemon right after onboarding: voice notes (Telegram, the app) transcribed on this
    machine by whisper.cpp, and on macOS Talk mode answering with the Mac's own voice in the owner's language. Nothing
    already set is changed: an owner's own audio model or Talk voice is kept. Re-runnable; a failed download is retried
    from where it stopped on the next run."""
    o = m.out
    if not which("openclaw"):
        return
    wc = whisper_cli()
    if not wc:
        return   # H3 installs whisper.cpp and the verification already names it when it is missing
    model = whisper_model_path()
    if not whisper_model_ready():
        o.say(f"Downloading the voice model (about 550 MB, once), so your voice stays on {P.HERE}.")
        os.makedirs(os.path.dirname(model), exist_ok=True)
        part = model + ".part"
        rc, _, _ = run(["curl", "-fsSL", "--retry", "3", "-C", "-", "-o", part,
                        env("ALTA_WHISPER_URL", WHISPER_MODEL_URL)], timeout=3600)
        if rc == 0 and os.path.isfile(part) and P.sha256_file(part) == env("ALTA_WHISPER_SHA", WHISPER_MODEL_SHA):
            os.replace(part, model)
        else:
            if rc == 0 and os.path.isfile(part):
                os.replace(part, part + ".bad")   # wrong content: never resumed, kept for a look, replaced next run
            o.warn("voice: the voice model did not download completely: run this command again (it resumes)")
            return
    src = os.path.join(os.path.dirname(model), "SOURCE.md")
    if not os.path.isfile(src):   # also a model already there before this step existed
        when = time.strftime("%Y-%m-%d", time.localtime(os.path.getmtime(model)))
        with open(src, "w", encoding="utf-8") as f:
            f.write(whisper_source(env("ALTA_WHISPER_URL", WHISPER_MODEL_URL), when))
    if not audio_models_set(oc_json("tools.media.models")):
        current = oc_json("tools.media.models")
        entry = {"type": "cli", "command": wc, "capabilities": ["audio"], "timeoutSeconds": 180,
                 "args": ["-m", model, "-otxt", "-of", "{{OutputBase}}", "-nt", "-l", "auto", "{{AttachmentPath}}"]}
        models = (current if isinstance(current, list) else []) + [entry]
        if oc(["config", "set", "tools.media.models", json.dumps(models), "--strict-json"])[0] != 0:
            o.warn("voice: could not turn on local transcription in OpenClaw: ask your Daemon (voice)")
            return
    if oc_json("tools.media.audio.enabled") is None:
        oc(["config", "set", "tools.media.audio.enabled", "true", "--strict-json"])
    talk = ""
    if P.NAME == "macos":
        if oc_json("talk.provider") is None:
            oc(["config", "set", "talk.providers.system", "{}", "--strict-json"])
            oc(["config", "set", "talk.provider", "system"])
        loc = SPEECH_LOCALES.get((answers_get("language") or "").strip().lower())
        if loc and oc_json("talk.speechLocale") is None:
            oc(["config", "set", "talk.speechLocale", loc])
        talk = "; Talk mode answers aloud with the Mac's voice"
    o.ok(f"you can talk to your Daemon: voice notes are transcribed on {P.HERE} (whisper){talk}")


def all_jobs():
    """Every OpenClaw automation, disabled ones too (every page of the list is read), or None when it cannot be read."""
    def call(argv):
        rc, out, _ = oc(argv)
        try:
            return json.loads(out) if rc == 0 and out.strip() else None
        except ValueError:
            return None
    page, jobs = call(["automations", "list", "--all", "--json"]), []
    while page:
        jobs += page.get("jobs") or []
        if not page.get("hasMore"):
            break
        page = call(["gateway", "call", "cron.list", "--params",
                     json.dumps({"includeDisabled": True, "offset": page.get("nextOffset", len(jobs)), "limit": 200})])
    return jobs if jobs or page is not None else None


def rhythm_job():
    """("on"|"off", id) of "Daemon · rhythm" (key alta:rhythms:ritual), or None."""
    for j in all_jobs() or []:
        if j.get("declarationKey") == "alta:rhythms:ritual" or j.get("name") == "Daemon · rhythm":
            return ("on" if j.get("enabled") else "off"), str(j.get("id"))
    return None


def rhythm_on(m):
    """"Daemon · rhythm" is created disabled by alta-bootstrap; a fresh install turns it on once (the owner chose Alta's
    rhythms by installing). The marker keeps a later run from turning it back on after the owner turned it off. The
    trigger needs no model: it fires an agent turn only on a checkpoint day."""
    o = m.out
    mark = os.path.join(HOME, ".config", "alta", "rhythm-enabled")
    if os.path.exists(mark) or not which("openclaw"):
        return
    job = rhythm_job()
    if not job:
        o.warn("\"Daemon · rhythm\" is not there yet: run this command again")
        return
    if job[0] == "off" and oc(["automations", "enable", job[1]])[0] != 0:
        o.warn("could not turn on \"Daemon · rhythm\": ask your Daemon to turn it on")
        return
    os.makedirs(os.path.dirname(mark), exist_ok=True)
    open(mark, "a").close()
    o.ok("\"Daemon · rhythm\" is on: your Daemon runs the checkpoints of the cycle (planning, check-in, scorecard, cleanup)")


INSTALL_MARKER = os.path.join(HOME, ".local", "state", "alta", "bootstrap", "installed")

# Automations that cannot run without a command the Engine does not ship: left off by the install's last step when the
# command is not on PATH. "Task board · dispatcher" needs alta-protocol (OS repo module) for its idle gate; without it
# task-dispatch.py answers FAIL on every 5-min run (fresh install, 2026-12-04). The owner turns it on once it is there.
AUTOMATION_NEEDS = {"alta:task-board:dispatcher": "alta-protocol"}


def automations_on(m):
    """The install's last step: alta-bootstrap creates every automation disabled; a fresh install turns them all on once
    (the owner's choice, 2026-12-03: everything on, each can be paused in the Alta app), then writes the install marker.
    With the marker there, nothing is turned back on: what the owner paused stays paused."""
    o = m.out
    if os.path.exists(INSTALL_MARKER) or not which("openclaw"):
        return
    jobs = all_jobs()
    if jobs is None:
        o.warn("could not read your automations: run this command again to turn them on")
        return
    off = [j for j in jobs if not j.get("enabled") and j.get("id")]
    held = [j for j in off if AUTOMATION_NEEDS.get(j.get("declarationKey")) and not which(AUTOMATION_NEEDS[j["declarationKey"]])]
    off = [j for j in off if j not in held]
    failed = [j.get("name") or str(j.get("id")) for j in off if oc(["automations", "enable", str(j["id"])])[0] != 0]
    if failed:
        o.warn(f"could not turn on {len(failed)} automation(s) ({', '.join(failed[:3])}): run this command again")
        return
    for j in held:
        o.ok(f"\"{j.get('name') or j['id']}\" stays off: it needs {AUTOMATION_NEEDS[j['declarationKey']]}, "
               "which is not installed; turn it on in the Alta app once it is")
    os.makedirs(os.path.dirname(INSTALL_MARKER), exist_ok=True)
    with open(INSTALL_MARKER, "w") as f:
        f.write(time.strftime("%Y-%m-%dT%H:%M:%S%z") + "\n")
    o.ok(f"your {len(jobs) - len(held)} automations are on ({len(off)} turned on now); pause any of them in the Alta app, Automations")


def welcome_selection(m, selection):
    """Snapshot once before plan, so apply and check cannot silently change the reviewed workflow selection."""
    selected = ""
    if m.welcome_started and not flag("ALTA_NO_WELCOME"):
        rc, out, _ = run([env("ALTA_WELCOME_PY") or sys.executable,
                          os.path.join(m.welcome_tmp, "install", "onboarding", "server.py"), "--workflows", ANSWERS_FILE],
                         timeout=60)
        if rc != 0:
            m.out.warn("Welcome answers could not be read; your agent will finish onboarding in chat")
            out = ""
        selected = out.strip()
    elif env("ALTA_ANSWERS_IMPORTED") == "1":
        selected = env("ALTA_ANSWERS_WORKFLOWS")   # answered on the website, no app
    else:
        return selection
    # Every onboarded install: native Gmail and Calendar tools for every agent (nothing connects until the owner signs in
    # to Google), and the rhythms (skills, the Rhythms and How it works pages, "Daemon · rhythm")
    picked = ["google", "rhythms"] + [x for x in selected.split(",") if x]
    out = [x for x in selection.split(",") if x]
    for i in ("google", "rhythms", "briefing", "remarkable", "ipad"):
        if i in picked and i not in out:
            out.append(i)
    return ",".join(out)


# ------------------------------------------------------------------ the pinned Engine, re-verified before each run
def engine_pin_verify(repo, sha, url):
    """install.sh's engine_pin_verify: a real, clean checkout of url at sha (no symlink, no caller GIT_* redirection)."""
    genv = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE",
            "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES")}
    genv["GIT_NO_REPLACE_OBJECTS"] = "1"
    if os.path.islink(repo) or not os.path.exists(os.path.join(repo, ".git")):
        return False

    def git(*a):
        rc, out, _ = run(["git", "-C", repo] + list(a), timeout=60, env_=genv)
        return out.strip() if rc == 0 else None

    top = git("rev-parse", "--show-toplevel")
    if top is None or top != os.path.realpath(repo):
        return False
    origin = git("config", "--local", "--get", "remote.origin.url")
    if origin not in (url, url[:-4] if url.endswith(".git") else url):
        return False
    if git("rev-parse", "--verify", "HEAD") != sha:
        return False
    return git("status", "--porcelain=v1", "--untracked-files=all") == ""


class Install:
    """`alta-bootstrap install`: what install.sh used to do after its Engine step, in the same order and words."""

    def __init__(self, bootstrap):
        self.bootstrap = bootstrap
        self.engine = env("ALTA_ENGINE_DIR") or os.path.dirname(os.path.dirname(os.path.dirname(bootstrap)))
        self.sha = env("ALTA_ENGINE_PIN")
        self.url = env("ALTA_ENGINE_URL", "https://github.com/alta-system-os/alta.git")
        self.selection = env("ALTA_WITH")
        self.m = Machine("apply", Out("install"))
        self.owner, self.group = env("ALTA_OWNER"), env("ALTA_GROUP")
        if self.owner and not self.group and self.owner == "alta" and flag("ALTA_BOOTSTRAP_COMPANY"):
            self.group = "alta-system-os"   # the company install's group (R-038 naming), not alta-os

    def self_cmd(self, *args):
        me = env("ALTA_BOOTSTRAP_SELF") or self.bootstrap
        pilot = ["--with", self.selection] if self.selection else []
        return [sys.executable, me] + list(args) + pilot

    def child(self, args, stdin, extra_env=None, tee=None):
        """Run alta-bootstrap again (plan / apply / check) after re-verifying the pinned Engine. rc; with tee, the output
        is shown and kept."""
        if self.sha and not engine_pin_verify(self.engine, self.sha, self.url):
            self.m.out.die(f"Pinned Engine changed since checkout; expected clean {self.sha}.")
        e = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", **(extra_env or {}))
        e.pop("TELEGRAM_BOT_TOKEN", None)
        if extra_env and "TELEGRAM_BOT_TOKEN" in extra_env:
            e["TELEGRAM_BOT_TOKEN"] = extra_env["TELEGRAM_BOT_TOKEN"]
        sys.stdout.flush()
        if tee is None:
            return subprocess.run(self.self_cmd(*args), stdin=stdin, env=e).returncode
        p = subprocess.Popen(self.self_cmd(*args), stdin=stdin, stdout=subprocess.PIPE, env=e, text=True, bufsize=1)
        for line in p.stdout:
            sys.stdout.write(line)
            sys.stdout.flush()
            tee.append(line)
        return p.wait()

    # -------------------------------------------------- R12 + R13 + R14
    def setup_and_apply(self):
        m, o, t = self.m, self.m.out, self.m.tty
        py = f"{sys.executable} {self.bootstrap}"
        if flag("SKIP_BOOTSTRAP"):
            o.p(f"\nSKIP_BOOTSTRAP=1: run {self.bootstrap} plan when ready.")
            return
        if not t.ok:
            if self.sha:
                o.die("Run the pinned install in a Terminal window.")
            o.warn(f"no terminal for alta-bootstrap: run '{py} plan' in a Terminal window")
            return
        # The setup questions (your name, language, time zone, memory, 1Password) are asked in the Alta window, by your
        # Daemon, before it asks what to build; they reach alta-bootstrap as an answers file (0600, removed after).
        # Without the window, or if you press Enter here, alta-bootstrap asks them in this Terminal as before.
        o.step("R12")
        boot_args = (["--slug", self.owner] if self.owner else []) + \
                    (["--group", self.group] if self.owner and self.group else [])
        answers = ""
        if setup_wait(m):
            try:
                data = setup_answers_from_window(ANSWERS_FILE, env("USER") or os.path.basename(HOME))
                fd, answers = tempfile.mkstemp(prefix="alta-setup.", dir=env("TMPDIR") or "/tmp")
                os.fchmod(fd, 0o600)
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False)
            except (OSError, ValueError):
                if answers and os.path.exists(answers):
                    os.unlink(answers)
                answers = ""
                o.warn("could not read your answers from the Alta window: answer here instead")
        try:
            self._setup_and_apply(boot_args, answers)
        finally:
            if answers and os.path.exists(answers):
                os.unlink(answers)
            m.tg["token"] = ""

    def _setup_and_apply(self, boot_args, answers):
        m, o, t, tg = self.m, self.m.out, self.m.tty, self.m.tg
        tg_pending(m)
        if answers:
            boot_args = boot_args + ["--answers", answers]
            o.ok(f"your answers from the Alta window ({answers_get('owner_name')}, {answers_get('language')}, "
                 f"{answers_get('timezone')}, memory {answers_get('embeddings')})")
        # The memory key pasted in the Alta window: read once and deleted, then in plan's and apply's environment only
        # (their S3 embeddings step sees the provider ready), then saved in gbrain's config.
        emb = None
        if m.welcome_tmp and os.path.isfile(os.path.join(m.welcome_tmp, "embeddings.json")):
            emb = embeddings_key_from_window(os.path.join(m.welcome_tmp, "embeddings.json"))
            if emb:
                o.ok(f"your {emb[0]} key from the Alta window, for your memory")
            else:
                o.warn("the memory key from the Alta window did not check out: your Daemon helps you add it")
        key_env = {("OPENAI_API_KEY" if emb[0] == "openai" else "VOYAGE_API_KEY"): emb[1]} if emb else {}
        plan_out = []
        if answers:
            plan_rc = self.child(["plan", "--non-interactive"] + boot_args, subprocess.DEVNULL, key_env, tee=plan_out)
        else:
            with t.stdin() as tin:
                plan_rc = self.child(["plan"] + boot_args, tin, key_env, tee=plan_out)
        if plan_rc != 0 and self.sha:
            o.die(f"Pinned alta-bootstrap plan failed (exit {plan_rc}); no apply attempted.")
        # The answers given to plan go to apply as --slug/--group, so apply does not ask them again
        if not self.owner or not self.group:
            for line in plan_out:
                mo = re.search(r"O1 owner *slug ([a-z][a-z0-9]*), group ([a-z0-9._-]*[a-z0-9])", line)
                if mo:
                    self.owner, self.group = mo.group(1), mo.group(2)
                    boot_args = ["--slug", self.owner, "--group", self.group] + (["--answers", answers] if answers else [])
                    if self.owner in ("alta", "altasystem"):
                        os.environ["ALTA_BOOTSTRAP_COMPANY"] = "1"   # confirmed in plan (O1 is OK)
                    break
        # 1Password: optional (asked in the Alta window, or here); nothing is installed on a no
        m.onepass = answers_get("onepassword")
        if not m.onepass and not answers and not flag("SKIP_GUI_APPS"):
            t.write("\nDo you use 1Password? Optional: your agents then reach only the secrets you allow. Install it? [y/N] ")
            kind, a = t.read()
            m.onepass = "yes" if kind == "line" and a.strip() in ("y", "Y", "yes", "oui", "o") else "no"
        r13_onepassword(m)
        # The Alta window's last setup answer is your go; in this Terminal, asked once
        a = "y"
        if not answers:
            t.write(f"\nSet up your system now? It writes your config on {P.HERE} and sets up your memory and core agents. "
                    "Nothing goes online. [Y/n] ")
            kind, a = t.read()
            a = a.strip() if kind == "line" else "n"
        if a in ("n", "N", "no", "non"):
            o.p("Not applied. Rerun the same pinned installer command when ready." if self.sha
                else f"Not applied. Run '{sys.executable} {self.bootstrap} apply' when ready.")
        else:
            o.step("R14")
            # The token is in apply's environment only. The terminal stays open: anything the answers do not cover is
            # still asked there.
            extra = dict(key_env, **({"TELEGRAM_BOT_TOKEN": tg["token"]} if tg["token"] else {}))
            with t.stdin() as tin:
                m.boot_rc = self.child(["apply", "--yes"] + boot_args, tin, extra)
            if m.boot_rc != 0:
                o.warn(f"alta-bootstrap apply stopped (exit {m.boot_rc}): read its FAIL line above, fix it, run this command again")
            else:
                gbrain_into_gateway(m)
                voice_into_gateway(m)
                if "rhythms" in self.selection.split(","):
                    rhythm_on(m)
                automations_on(m)
        if emb:
            if gbrain_key_save(os.path.join(HOME, ".gbrain", "config.json"), f"{emb[0]}_api_key", emb[1]):
                o.ok(f"your {emb[0]} key is saved for your memory (gbrain's config, on {P.HERE} only)")
            else:
                o.warn(f"your {emb[0]} key could not be saved for your memory yet: your Daemon helps you add it")
            emb = None
            key_env.clear()

    # -------------------------------------------------- R15
    def verify(self):
        m, o = self.m, self.m.out
        o.step("R15")
        fails = [0]

        def vline(label, state, fix=""):
            if state == "ok":
                o.p(f"  {C_GREEN}[ok]{C_OFF}   {label}")
            elif state == "skip":
                o.p(f"  [--]   {label}")
            else:
                o.p(f"  {C_RED}[FAIL]{C_OFF} {label}  -> {fix}")
                fails[0] += 1

        tools = verify_tools(m.model)
        missing = [c for c in tools if not which(c) and not os.access(os.path.join(HOME, ".local", "bin", c), os.X_OK)]
        vline("tools installed", "ok" if not missing else "fail", "missing: " + " ".join(missing) + " (see the warnings)")
        bad = path_dirs_unsearchable()
        vline("PATH directories searchable", "ok" if not bad else "fail", "sudo chmod 755 " + " ".join(bad) + " ")
        if flag("SKIP_BOOTSTRAP"):
            vline("Alta System OS", "skip")
        elif env("ALTA_INSTALL_ENGINE_OK", "1") == "1" and os.path.isfile(self.bootstrap):
            vline(f"Alta System OS at {self.engine}", "ok")
        else:
            vline("Alta System OS", "fail", "check your network, then run this command again")
        if flag("SKIP_OPENCLAW_SETUP"):
            vline("OpenClaw", "skip")
        else:
            vline("OpenClaw Gateway running", "ok" if which("openclaw") and gateway_up() else "fail",
                  "openclaw gateway status; openclaw doctor")
            vline("model provider answers", "ok" if m.openclaw_ok else "fail",
                  "openclaw agent exec \"Reply with exactly: smoke-ok\"")
            if m.tg["skip"]:
                vline("Telegram", "skip")
            elif which("openclaw") and oc(["config", "get", "channels.telegram.botToken"])[0] == 0:
                vline("Telegram bot configured", "ok")
            else:
                vline("Telegram bot configured", "fail", "run this command again (it asks for the bot token)")
            if not whisper_cli():
                vline("voice: local transcription", "skip")
            elif which("openclaw"):
                vline("voice: local transcription", "ok" if whisper_model_ready()
                      and audio_models_set(oc_json("tools.media.models")) else "fail",
                      "run this command again (it downloads the voice model and turns it on)")
        if m.boot_rc is None:
            if self.sha:
                vline("pinned alta-bootstrap apply", "fail", "not applied; rerun the same command")
            else:
                vline("alta-bootstrap apply", "skip")
        elif m.boot_rc == 0:
            if self.sha and not engine_pin_verify(self.engine, self.sha, self.url):
                o.die(f"Pinned Engine changed since checkout; expected clean {self.sha}.")
            e = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            e.pop("TELEGRAM_BOT_TOKEN", None)
            p = subprocess.run(self.self_cmd("check"), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, env=e, text=True)
            check_rc = p.returncode
            out = [l for l in p.stdout.splitlines() if l.startswith("== summary")]
            chk = out[-1] if out else ""
            if check_rc != 0 and self.sha:
                vline("pinned alta-bootstrap check", "fail", f"exit {check_rc}; rerun the same command for details")
            elif " 0 DIFF, 0 FAIL" in chk:
                vline("alta-bootstrap check: " + chk.replace("== summary: ", "", 1), "ok")
            else:
                vline("alta-bootstrap check: " + (chk or "no summary"), "fail",
                      f"{sys.executable} {self.bootstrap} plan (shows what is left)")
        else:
            vline("alta-bootstrap apply", "fail", f"exit {m.boot_rc}: fix its FAIL line, run this command again")
        return fails[0]

    def finish(self, fails):
        m, o = self.m, self.m.out
        welcome_done(fails)
        o.p("")
        if fails == 0:
            o.p(f"{C_GREEN}==> Done in {o.elapsed()}.{C_OFF}\n")
            o.p(f"  {'─' * 52}■\n  Alta System: this Mac is ready.\n")
        else:
            o.p(f"{C_YELLOW}==> Finished in {o.elapsed()} with {fails} check(s) to fix (above).{C_OFF} Run the same command "
                "again after fixing:")
            o.p("    finished steps are checked and skipped.\n")
        if o.warnings:
            o.p(f"{C_YELLOW}Warnings:{C_OFF}" + "".join(f"\n  - {w}" for w in o.warnings))
        o.p(f"\nLog: {o.log}")
        # What is left for the owner: Alta.app first (the dashboard checks its own next steps off), then only what needs
        # you outside it, and only what applies to this Mac (Tailscale if installed, 1Password if chosen, Telegram if
        # skipped).
        alta_app = next((a for a in (os.path.join(P.apps_dir(), "Alta.app"), os.path.join(HOME, "Applications", "Alta.app"))
                         if os.path.isdir(a)), "")
        n = [0]

        def next_line(a, b=""):
            n[0] += 1
            o.p(f"  {n[0]}. {a}")
            if b:
                o.p(f"     {b}")

        o.p("\nAfter the install:")
        if alta_app:
            where = "Applications" if alta_app.startswith(P.apps_dir() + "/") else "~/Applications"
            next_line("Alta: your team, your dashboard and its next steps (they check themselves off as you go).",
                      f"Open it any time from {where}, Spotlight (type Alta) or Launchpad.")
        else:
            next_line("Talk to your Daemon: openclaw dashboard (or Telegram, below).")
        if not m.tg["skip"] and m.tg["bot"]:
            next_line(f"Telegram: your Daemon is @{m.tg['bot']}, in your group.")
        else:
            next_line("Telegram (optional): ask your Daemon to set it up, in Alta or in chat.")
        if P.DESKTOP_APPS:
            next_line("Open OpenClaw (Applications) once and allow the macOS permissions it asks for.")
            next_line("System Settings > Privacy & Security > FileVault: on (keep the recovery key somewhere safe).")
        else:
            next_line("Disk encryption: if this disk is not encrypted (LUKS), keep this machine somewhere safe.")
        if P.app_installed("Tailscale"):
            next_line("Optional: open Tailscale and sign in, to reach this Mac from your phone or laptop.")
        if m.onepass == "yes":
            next_line("1Password: sign in, then Settings > Developer > \"Integrate with 1Password CLI\".")
        next_line("Your model: change it any time with  openclaw configure  (local, Claude or Codex).")
        o.p("\n  Run the same install command again any time: finished steps are checked and skipped.")
        o.p("  Advanced: ~/alta_system/alta-system/os/scripts/install/alta-bootstrap plan  (in a Terminal, one run at a time).")
        return 1 if self.sha and fails else 0

    def run(self):
        m, o = self.m, self.m.out
        # Card 10ddaac5: local-first. The owner's repos stay on this Mac; the Guardian offers the private GitLab hosting
        # later (ALTA_HOSTING=gitlab keeps the old behaviour: group and core created and pushed now).
        os.environ.setdefault("ALTA_HOSTING", "later")
        for _, fn in MACHINE_BASE:
            fn(m)
        self.selection = welcome_selection(m, self.selection)
        r1_bun_gbrain(m)
        r2_model(m)
        model_switched(m)
        r3_claude_code(m)
        prefetch_openclaw(m)
        r4_claude_signin(m)
        r5_openclaw_app(m)
        r6_openclaw_cli(m)
        r7_provider(m)
        r8_main_agent(m)
        r9_gateway(m)
        r10_inference(m)
        r11_telegram(m)
        self.setup_and_apply()
        alta_first_conversation(m)
        return self.finish(self.verify())


def path_dirs_unsearchable():
    seen, bad = set(), []
    for d in list(PATH_REPAIRABLE) + os.environ.get("PATH", "").split(":"):
        if not d or d in seen:
            continue
        seen.add(d)
        if os.path.isdir(d) and not os.access(d, os.X_OK):
            bad.append(d)
    return bad


# ------------------------------------------------------------------ the Alta window (started by install.sh)
def welcome_done(fails, stopped=False):
    """The installer's last word for the app's end screen: did it pass, and the Telegram bot to say hello to."""
    w = env("ALTA_WELCOME_TMP")
    if not w or not os.path.isdir(w):
        return
    bot = None
    try:
        out = subprocess.run(["openclaw", "channels", "status", "--probe", "--json"], capture_output=True, text=True,
                             timeout=25, stdin=subprocess.DEVNULL).stdout
        name = json.loads(out)["channels"]["telegram"]["probe"]["botInfo"]["username"]
        bot = name if re.fullmatch(r"[A-Za-z0-9_]{5,32}", name) else None
    except Exception:
        pass
    path = os.path.join(w, "done.json")
    try:
        with open(path + ".tmp", "w") as f:
            json.dump({"ok": fails == 0, "fails": int(fails), "telegram": bot, "stopped": stopped}, f)
        os.replace(path + ".tmp", path)
    except OSError:
        pass


def welcome_stop():
    w = env("ALTA_WELCOME_TMP")
    if not w or not os.path.isdir(w):
        return
    try:
        open(os.path.join(w, "status"), "w").write("Installer finished. Check Terminal for the result, then continue in OpenClaw.\n")
    except OSError:
        pass
    for pid in (env("ALTA_WELCOME_PID"),):
        if pid.isdigit():
            try:
                os.kill(int(pid), signal.SIGTERM)
            except OSError:
                pass
    spid = ""
    try:
        spid = open(os.path.join(w, "server.pid")).read().strip()
    except OSError:
        pass
    alive = False
    if spid.isdigit():
        try:
            os.kill(int(spid), 0)
            alive = True
        except OSError:
            pass
    if os.path.isfile(os.path.join(w, "done.json")) and alive:
        # Finished: the app keeps its end screen (the server exits by itself, 30 min later), then the files go.
        subprocess.Popen(["/usr/bin/nohup", "/bin/bash", "-c", 'while kill -0 "$1" 2>/dev/null; do sleep 5; done; rm -rf "$2"',
                          "_", spid, w], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    else:
        if spid.isdigit():
            try:
                os.kill(int(spid), signal.SIGTERM)
            except OSError:
                pass
        shutil.rmtree(w, ignore_errors=True)


def install_cleanup(rc):
    """install.sh's EXIT trap, carried across the exec: a step that stopped the install leaves the Alta window on "the
    install stopped"; the welcome files go; the sudo keepalive stops."""
    w = env("ALTA_WELCOME_TMP")
    if rc not in (0, 130) and w and not os.path.isfile(os.path.join(w, "done.json")):
        welcome_done(1, stopped=True)
    welcome_stop()
    k = env("ALTA_SUDO_KEEPALIVE")
    if k.isdigit():
        try:
            os.kill(int(k), signal.SIGTERM)
        except OSError:
            pass


def install_main(argv, bootstrap):
    """alta-bootstrap install: run by install.sh (exec), with its log on stdout and its state in ALTA_INSTALL_* /
    ALTA_WELCOME_* / ALTA_ENGINE_*. An inherited TELEGRAM_BOT_TOKEN was already popped by alta-bootstrap's main()."""
    if argv:
        print(f"usage: alta-bootstrap install   (run by install.sh; unknown argument {argv[0]})", file=sys.stderr)
        return 64
    try:
        sys.stdout.reconfigure(line_buffering=True)
    except (AttributeError, ValueError):
        pass
    why = P.supported()
    if why:
        print(f"{C_RED}  FAIL{C_OFF} {why}", flush=True)
        return 1

    def on_signal(signum, _frame):
        raise SystemExit(130 if signum == signal.SIGINT else 143)

    signal.signal(signal.SIGINT, on_signal)
    signal.signal(signal.SIGTERM, on_signal)
    inst = Install(bootstrap)
    rc = 1
    try:
        rc = inst.run()
    except Stop as e:
        o = inst.m.out
        o.p(f"{C_RED}  FAIL{C_OFF} {e}")
        o.p(f"  Fix the cause, then run the same command again: finished steps are checked and skipped.\n  Log: {o.log}")
        rc = 1
    except SystemExit as e:
        rc = e.code if isinstance(e.code, int) else 1
    finally:
        if inst.m.ollama_pull and inst.m.ollama_pull.poll() is None:
            pass   # the model download keeps going in the background (Ollama resumes it otherwise)
        install_cleanup(rc)
    return rc
