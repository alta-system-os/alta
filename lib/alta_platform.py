"""alta_platform: the operating-system calls of the installer, behind one small interface.

alta-bootstrap's machine phase (the install steps that used to live in install.sh) calls the OS only through this
module: package manager, user services, opening apps and files, the login keychain, disk images and signatures,
hardware facts. Two implementations with the same function names: macOS (Homebrew, launchd, the login keychain,
scutil, pmset, open) and, at the end of this file, Linux (apt/dnf or Homebrew on Linux, systemd --user units generated
from the same LaunchAgent plists, secret-tool, hostnamectl, xdg-open, masked sleep targets). No OS-specific call may
appear outside this file in that code. ALTA_PLATFORM_OS=macos|linux forces one (tests). Windows runs the Linux
implementation inside WSL2 (install.ps1 sets it up): is_wsl() then opens links in the Windows browser and leaves the
computer name and sleep to Windows.

Every function is synchronous, bounded, never raises for an ordinary failure (it returns False / None / an error
string instead) and never prints. Paths and binaries can be redirected for tests through the ALTA_PLATFORM_* variables
documented next to each function.
Python 3.9 compatible (the engine self-test imports it with /usr/bin/python3).
"""
import hashlib
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile

def _detect():
    forced = os.environ.get("ALTA_PLATFORM_OS", "")
    if forced in ("macos", "linux"):
        return forced
    if sys.platform == "darwin":
        return "macos"
    return "linux" if sys.platform.startswith("linux") else sys.platform


NAME = _detect()
DESKTOP_APPS = NAME == "macos"   # .app bundles (the OpenClaw app, casks): none on Linux


def is_wsl():
    """Linux inside WSL2 on Windows: WSL_DISTRO_NAME, else "microsoft" in the kernel release. ALTA_PLATFORM_WSL=1|0
    forces it (tests)."""
    forced = os.environ.get("ALTA_PLATFORM_WSL")
    if forced in ("0", "1"):
        return forced == "1"
    if NAME != "linux":
        return False
    if os.environ.get("WSL_DISTRO_NAME"):
        return True
    for f in ("/proc/sys/kernel/osrelease", "/proc/version"):
        try:
            with open(f, encoding="utf-8", errors="replace") as fh:
                if "microsoft" in fh.read().lower():
                    return True
        except OSError:
            pass
    return False


def systemd_running():
    """systemd is PID 1 (/run/systemd/system exists; ALTA_PLATFORM_SYSTEMD_DIR redirects it for tests)."""
    return os.path.isdir(os.environ.get("ALTA_PLATFORM_SYSTEMD_DIR", "/run/systemd/system"))


WSL_NO_SYSTEMD = ("systemd is not running in this WSL distribution: Alta System runs its services as systemd --user "
                  "units. Run install.ps1 from Windows PowerShell (it turns systemd on), or add [boot] systemd=true to "
                  "/etc/wsl.conf, run `wsl --shutdown` in PowerShell and open the distribution again.")
HERE = "this Mac" if NAME == "macos" else "this computer"   # on-screen copy: "on this Mac" / "on this computer"
# packages H3 adds to its list on this OS: what macOS ships and the Engine expects there (none on macOS)
EXTRA_FORMULAE = ()


def run(argv, timeout=120, input_text=None, env=None, cwd=None, tty=False):
    """(rc, stdout, stderr). rc 127: not found, 124: timed out (the whole process group is killed). With tty=True the
    command talks to the terminal (/dev/tty) directly and nothing is captured."""
    try:
        if tty:
            with open("/dev/tty", "rb") as tin, open("/dev/tty", "wb") as tout:
                p = subprocess.run(argv, stdin=tin, stdout=tout, stderr=tout, env=env, cwd=cwd, timeout=timeout)
            return p.returncode, "", ""
        p = subprocess.Popen(argv, stdin=subprocess.PIPE if input_text is not None else subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env, cwd=cwd,
                             start_new_session=False)
    except FileNotFoundError:
        return 127, "", f"{argv[0]}: not found"
    except OSError as e:
        return 126, "", f"{argv[0]}: {e}"
    except subprocess.TimeoutExpired:
        return 124, "", f"{argv[0]}: timed out after {timeout}s"
    try:
        out, err = p.communicate(input_text, timeout=timeout)
    except subprocess.TimeoutExpired:
        kill_tree(p.pid)
        try:
            out, err = p.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            out, err = "", ""
        return 124, out or "", f"{argv[0]}: timed out after {timeout}s"
    return p.returncode, out or "", err or ""


def kill_tree(pid):
    """Kill pid and every descendant (pgrep -P walk, like install.sh's cask bound): sudo inside brew stays in our
    process group, so no setpgrp and no killpg."""
    kids = []
    try:
        out = subprocess.run(["pgrep", "-P", str(pid)], capture_output=True, text=True, timeout=10).stdout
        kids = [int(x) for x in out.split() if x.isdigit()]
    except (OSError, subprocess.SubprocessError):
        pass
    for k in kids:
        kill_tree(k)
    try:
        os.kill(pid, 9)
    except OSError:
        pass


# ------------------------------------------------------------------ host facts
def supported():
    """None when this host can run the machine phase, else the reason."""
    if NAME not in ("macos", "linux"):
        return f"{sys.platform}: only macOS and Linux are supported (Windows: WSL2, set up by install.ps1)"
    if is_wsl() and not systemd_running():
        return WSL_NO_SYSTEMD
    return None


def memory_bytes():
    """Physical memory in bytes (0 when unknown). ALTA_PLATFORM_MEMSIZE overrides (tests)."""
    v = os.environ.get("ALTA_PLATFORM_MEMSIZE")
    if v:
        return int(v) if v.isdigit() else 0
    rc, out, _ = run(["sysctl", "-n", "hw.memsize"], timeout=10)
    return int(out.strip()) if rc == 0 and out.strip().isdigit() else 0


def machine_arch():
    return platform.machine()


def logs_dir():
    """Per-user log folder: ~/Library/Logs."""
    return os.path.join(os.path.expanduser("~"), "Library", "Logs")


def apps_dir():
    """Where GUI apps live (/Applications). ALTA_PLATFORM_APPS overrides (tests)."""
    return os.environ.get("ALTA_PLATFORM_APPS", "/Applications")


def app_installed(name):
    """True when <apps_dir>/<name>.app exists."""
    return os.path.isdir(os.path.join(apps_dir(), name if name.endswith(".app") else name + ".app"))


# ------------------------------------------------------------------ admin commands (never prompt)
def sudo_bin():
    return os.environ.get("ALTA_PLATFORM_SUDO", "/usr/bin/sudo")


def as_admin(argv, timeout=60):
    """Run argv as root without ever asking (sudo -n): install.sh asked the password once and keeps it valid for the
    whole run. Elsewhere (alta-bootstrap apply --machine) it fails instead of prompting. True on success."""
    rc, _, _ = run([sudo_bin(), "-n"] + list(argv), timeout=timeout)
    return rc == 0


# ------------------------------------------------------------------ machine name
def _scutil():
    return _bin("scutil", "/usr/sbin/scutil")


def computer_name():
    rc, out, _ = run([_scutil(), "--get", "ComputerName"], timeout=10)
    return out.strip() if rc == 0 else ""


def local_host_name():
    rc, out, _ = run([_scutil(), "--get", "LocalHostName"], timeout=10)
    return out.strip() if rc == 0 else ""


def set_computer_name(name, host):
    """The name shown to people (ComputerName) and the network names (HostName, LocalHostName -> host.local)."""
    s = _scutil()
    return all([as_admin([s, "--set", k, v]) for k, v in
                (("ComputerName", name), ("HostName", host), ("LocalHostName", host))])


# ------------------------------------------------------------------ power (a server: never sleeps on AC)
SERVER_POWER = (("sleep", "0"), ("disksleep", "0"), ("autorestart", "1"), ("womp", "1"))


def _pmset():
    return _bin("pmset", "/usr/bin/pmset")


def power_settings():
    """The AC power settings as {name: value} (pmset -g custom, "AC Power:" section); {} when unknown."""
    rc, out, _ = run([_pmset(), "-g", "custom"], timeout=20)
    if rc != 0:
        return {}
    got, ac = {}, False
    for line in out.splitlines():
        if line and not line[0].isspace():
            ac = line.strip().rstrip(":") == "AC Power"
        elif ac and line.split():
            parts = line.split()
            if len(parts) >= 2:
                got[parts[0]] = parts[1]
    return got


def power_server_ok():
    """True when the system never sleeps on AC and restarts after a power cut (the display may still sleep). A key this
    hardware does not report (womp on some models) is not required."""
    s = power_settings()
    if not s:
        return False
    return all(s.get(k, v) == v for k, v in SERVER_POWER if k in s or k in ("sleep", "autorestart"))


def power_set_server():
    argv = [_pmset(), "-c"]
    for k, v in SERVER_POWER:
        argv += [k, v]
    return as_admin(argv)


def power_describe():
    s = power_settings()
    return ", ".join(f"{k} {s[k]}" for k, _ in SERVER_POWER if k in s)


# ------------------------------------------------------------------ packages (Homebrew)
def brew_bin():
    b = os.environ.get("ALTA_BOOTSTRAP_BREW") or shutil.which("brew")
    return b or "/opt/homebrew/bin/brew"


def pkg_installed(name, cask=False):
    rc, _, _ = run([brew_bin(), "list", "--cask" if cask else "--formula", name], timeout=60)
    return rc == 0


def pkg_prefix(name):
    """Install prefix of a formula, or None."""
    rc, out, _ = run([brew_bin(), "--prefix", name], timeout=60)
    return out.strip() if rc == 0 and out.strip() else None


def pkg_install(name, cask=False, timeout=None, quiet=True):
    """(ok, rc). A cask post-install step can hang with nobody at the screen (1password-cli's `op completion` sat in
    dyld for 10+ min on a clean macOS 27.2 VM): with timeout, brew and all its children are killed after that many
    seconds (rc 124). Same process group as the caller: sudo inside brew keeps reading the password from the terminal.
    brew's output goes to ours (the install log), as before."""
    argv = [brew_bin(), "install"] + (["--cask"] if cask else []) + (["--quiet"] if quiet else []) + [name]
    try:
        p = subprocess.Popen(argv, stdin=subprocess.DEVNULL)
    except OSError:
        return False, 127
    try:
        rc = p.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        kill_tree(p.pid)
        p.wait()
        return False, 124
    return rc == 0, rc


def pkg_hint(name, cask=False):
    """The command the owner runs to install a package by hand."""
    return f"brew install {'--cask ' if cask else ''}{name}"


def pkg_service_start(name):
    """Start a package's own login service (brew services start NAME). True on success."""
    rc, _, _ = run([brew_bin(), "services", "start", name], timeout=120)
    return rc == 0


# ------------------------------------------------------------------ user services (launchd)
def launchctl_bin():
    return os.environ.get("ALTA_BOOTSTRAP_LAUNCHCTL", "/bin/launchctl")


def service_status(label):
    """True when the user service LABEL is loaded (launchctl print gui/<uid>/<label>)."""
    rc, _, _ = run([launchctl_bin(), "print", f"gui/{os.getuid()}/{label}"], timeout=30)
    return rc == 0


def user_services_dir():
    """Where the user's service definitions (LaunchAgent plists) are written: ~/Library/LaunchAgents."""
    return os.path.join(os.path.expanduser("~"), "Library", "LaunchAgents")


def user_services_ready():
    """The user service directory is safe for a service manager to write to. Nothing to do on macOS."""
    return True


def service_bootstrap(plist_path):
    """Load the service a plist describes: (rc, stdout, stderr)."""
    return run([launchctl_bin(), "bootstrap", f"gui/{os.getuid()}", plist_path], timeout=60)


def service_load(plist_path):
    return service_bootstrap(plist_path)[0] == 0


def service_unload(label):
    rc, _, _ = run([launchctl_bin(), "bootout", f"gui/{os.getuid()}/{label}"], timeout=60)
    return rc == 0


def service_paused(label):
    """The owner paused LABEL (launchctl disable): never undone by an install."""
    _, out, _ = run([launchctl_bin(), "print-disabled", f"gui/{os.getuid()}"], timeout=30)
    return bool(re.search(r'"' + re.escape(label) + r'" => (disabled|true)', out or ""))


def service_pause_words(label):
    """(how a pause is made, the command that undoes it), for the owner."""
    return "launchctl disable", f"launchctl enable gui/{os.getuid()}/{label}"


def service_restart(label):
    rc, _, _ = run([launchctl_bin(), "kickstart", "-k", f"gui/{os.getuid()}/{label}"], timeout=60)
    return rc == 0


# ------------------------------------------------------------------ opening things for the owner
def open_bin():
    return os.environ.get("ALTA_OPEN_CMD") or os.environ.get("ALTA_BOOTSTRAP_OPEN") or "/usr/bin/open"


def open_in_terminal(command_file):
    """Run an executable script in a new Terminal window (a .command file: no automation permission). True when the
    window was asked for."""
    rc, _, _ = run([open_bin(), "-a", "Terminal", command_file], timeout=60)
    return rc == 0


def open_app(app, background=False):
    rc, _, _ = run([open_bin()] + (["-g"] if background else []) + ["-a", app], timeout=60)
    return rc == 0


def open_url(url):
    rc, _, _ = run([open_bin(), url], timeout=60)
    return rc == 0


def terminal_command_file(path, intro, command):
    """Write a script that a new Terminal window runs: clear, show INTRO, then exec COMMAND (argv list)."""
    import shlex
    body = ("#!/bin/bash\ncd \"$HOME/alta_system\" || exit 1\nclear\ncat <<'STEPS'\n" + intro.rstrip("\n") + "\nSTEPS\n"
            + "exec " + " ".join(shlex.quote(c) for c in command) + "\n")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(body)
    os.chmod(path, 0o700)


# ------------------------------------------------------------------ login keychain (attributes only, never a secret)
def security_bin():
    return os.environ.get("ALTA_PLATFORM_SECURITY", "/usr/bin/security")


def secret_exists(service):
    rc, _, _ = run([security_bin(), "find-generic-password", "-s", service], timeout=30)
    return rc == 0


def secret_mark(service):
    """A string that changes when the keychain item SERVICE is written again (its modification date attribute), or
    "" when absent. Reads attributes only: `security find-generic-password` without -w/-g never prints the secret."""
    rc, out, _ = run([security_bin(), "find-generic-password", "-s", service], timeout=30)
    if rc != 0:
        return ""
    return "\n".join(l for l in out.splitlines() if '"mdat"' in l)


def claude_credentials_mark():
    """Changes when Claude Code signs in again: its keychain item's modification date ("" when signed out)."""
    return secret_mark("Claude Code-credentials")


# ------------------------------------------------------------------ signed apps from disk images
def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _bin(name, default):
    return os.environ.get(f"ALTA_PLATFORM_{name.upper()}", shutil.which(name) or default)


def install_app_image(image, dest_dir=None):
    """Install the one app inside a disk image after its signature and Gatekeeper check. (ok, message); each failing
    stage names itself (mount, no app, signature, copy)."""
    dest_dir = dest_dir or apps_dir()
    mnt = tempfile.mkdtemp(prefix="alta-mnt-")
    hdiutil = _bin("hdiutil", "/usr/bin/hdiutil")
    rc, out, err = run([hdiutil, "attach", "-nobrowse", "-readonly", "-noautoopen", "-mountpoint", mnt, image],
                        timeout=300)
    if rc != 0:
        last = ((out + err).strip().splitlines() or [""])[-1]
        shutil.rmtree(mnt, ignore_errors=True)
        return False, "mount", last
    try:
        apps = sorted(n for n in os.listdir(mnt) if n.endswith(".app"))
        if not apps:
            return False, "noapp", ""
        app = os.path.join(mnt, apps[0])
        if not (run([_bin("codesign", "/usr/bin/codesign"), "--verify", "--deep", "--strict", app], timeout=300)[0] == 0
                and run([_bin("spctl", "/usr/sbin/spctl"), "--assess", "--type", "execute", app], timeout=300)[0] == 0):
            return False, "signature", apps[0]
        rc, _, _ = run([_bin("ditto", "/usr/bin/ditto"), app, os.path.join(dest_dir, apps[0])], timeout=900)
        if rc != 0:
            return False, "copy", apps[0]
        return True, "installed", apps[0]
    finally:
        if run([hdiutil, "detach", "-quiet", mnt], timeout=120)[0] != 0:
            run([hdiutil, "detach", "-force", "-quiet", mnt], timeout=120)
        shutil.rmtree(mnt, ignore_errors=True)


# ====================================================================== Linux
# Same names, same contracts. Packages: Homebrew on Linux when present, else apt-get or dnf (as root through sudo -n).
# User services: the same LaunchAgent plists alta-bootstrap renders are kept in ~/.config/alta/launchagents and
# translated into systemd --user units (a .timer for StartInterval / StartCalendarInterval), with linger so they run
# without a login session. Secrets: secret-tool (Secret Service). Opening: xdg-open. Power: sleep targets masked.
if NAME == "linux":
    import plistlib

    # Homebrew formula -> distribution package; None: not packaged by the distribution (installed by hand, see HINTS)
    # the Engine reads YAML with /usr/bin/ruby (macOS ships it): the distribution's ruby puts it there
    EXTRA_FORMULAE = ("ruby",)
    LINUX_PKGS = {"git": "git", "gh": "gh", "jq": "jq", "ripgrep": "ripgrep", "coreutils": "coreutils",
                  "ffmpeg": "ffmpeg", "restic": "restic", "gitleaks": "gitleaks",
                  "node": "nodejs", "python@3.13": "python3", "sqlite": {"apt": "sqlite3", "dnf": "sqlite"},
                  "uv": None, "ollama": None, "whisper.cpp": None}
    # what proves a package without a distribution package (or a desktop app) is there
    LINUX_CMDS = {"uv": "uv", "ollama": "ollama", "whisper.cpp": "whisper-cli", "tailscale-app": "tailscale",
                  "google-chrome": "google-chrome", "obsidian": "obsidian", "1password": "1password", "1password-cli": "op"}
    LINUX_HINTS = {"uv": "curl -LsSf https://astral.sh/uv/install.sh | sh",
                   "ollama": "curl -fsSL https://ollama.com/install.sh | sh",
                   "whisper.cpp": "build whisper.cpp v1.9.6 from source (cmake) into ~/.local/bin/whisper-cli",
                   "tailscale-app": "curl -fsSL https://tailscale.com/install.sh | sh",
                   "google-chrome": "https://www.google.com/chrome/", "obsidian": "https://obsidian.md/download",
                   "1password": "https://1password.com/downloads/linux", "1password-cli": "https://developer.1password.com/docs/cli/get-started/"}
    # not packaged by the distributions, installed with their publisher's own script (the documented Linux install)
    LINUX_SCRIPTS = {"uv": "https://astral.sh/uv/install.sh", "ollama": "https://ollama.com/install.sh"}
    # not packaged either, and no publisher script: built from its pinned release (the one Homebrew ships)
    WHISPER_URL = "https://github.com/ggml-org/whisper.cpp"
    WHISPER_TAG, WHISPER_SHA = "v1.9.6", "96ec4d9823e9d0211944172da35f9f29134af990"
    BUILD_DEPS = {"apt": ("build-essential", "cmake", "git"), "dnf": ("gcc-c++", "make", "cmake", "git")}
    # what a publisher script needs and a minimal image lacks: Ollama's install.sh stops on "This version requires zstd"
    # (WSL's Ubuntu-24.04 has no zstd; GitHub windows-latest run, 2026-12-03)
    SCRIPT_DEPS = {"ollama": ("zstd",)}
    SLEEP_TARGETS = ("sleep.target", "suspend.target", "hibernate.target", "hybrid-sleep.target")
    _apt_updated = []

    def memory_bytes():
        v = os.environ.get("ALTA_PLATFORM_MEMSIZE")
        if v:
            return int(v) if v.isdigit() else 0
        try:
            with open(os.environ.get("ALTA_PLATFORM_MEMINFO", "/proc/meminfo")) as f:
                for line in f:
                    if line.startswith("MemTotal:"):
                        return int(line.split()[1]) * 1024
        except (OSError, ValueError, IndexError):
            pass
        return 0

    def logs_dir():
        base = os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state")
        return os.path.join(base, "alta", "logs")

    def apps_dir():
        return os.environ.get("ALTA_PLATFORM_APPS", os.path.join(os.path.expanduser("~"), ".local", "share", "applications"))

    def app_installed(name):
        base = name[:-4] if name.endswith(".app") else name
        cmd = LINUX_CMDS.get({"Tailscale": "tailscale-app", "OpenClaw": ""}.get(base, base.lower()), "")
        return bool(cmd and shutil.which(cmd))

    # ---------------------------------------------------------- packages
    def pkg_manager():
        """brew (Homebrew on Linux), apt or dnf; "" when none. ALTA_PLATFORM_PKG forces one."""
        forced = os.environ.get("ALTA_PLATFORM_PKG")
        if forced:
            return forced
        if os.environ.get("ALTA_BOOTSTRAP_BREW") or shutil.which("brew") or os.access("/home/linuxbrew/.linuxbrew/bin/brew", os.X_OK):
            return "brew"
        if shutil.which("apt-get"):
            return "apt"
        if shutil.which("dnf"):
            return "dnf"
        return ""

    def brew_bin():
        b = os.environ.get("ALTA_BOOTSTRAP_BREW") or shutil.which("brew")
        return b or "/home/linuxbrew/.linuxbrew/bin/brew"

    def _distro_name(name, pm):
        v = LINUX_PKGS.get(name, name)
        return v.get(pm) if isinstance(v, dict) else v

    def pkg_installed(name, cask=False):
        pm = pkg_manager()
        if cask:
            cmd = LINUX_CMDS.get(name)
            return bool(cmd and shutil.which(cmd))
        if pm == "brew":
            return run([brew_bin(), "list", "--formula", name], timeout=60)[0] == 0
        dn = _distro_name(name, pm)
        if dn is None:   # uv and whisper-cli land in ~/.local/bin, which may not be on this process's PATH yet
            cmd = LINUX_CMDS.get(name, name)
            return bool(shutil.which(cmd) or os.access(os.path.join(_local_bin(), cmd), os.X_OK))
        if pm == "apt":
            rc, out, _ = run([_bin("dpkg-query", "/usr/bin/dpkg-query"), "-W", "-f=${Status}", dn], timeout=30)
            return rc == 0 and "install ok installed" in out
        if pm == "dnf":
            return run([_bin("rpm", "/usr/bin/rpm"), "-q", dn], timeout=30)[0] == 0
        return False

    def pkg_prefix(name):
        if pkg_manager() == "brew":
            rc, out, _ = run([brew_bin(), "--prefix", name], timeout=60)
            return out.strip() if rc == 0 and out.strip() else None
        return "/usr" if pkg_installed(name) else None

    def pkg_install(name, cask=False, timeout=None, quiet=True):
        """(ok, rc). rc 2: not something this platform installs (a desktop app, or not packaged): see pkg_hint."""
        pm = pkg_manager()
        if cask:
            return False, 2
        if pm == "brew":
            argv = [brew_bin(), "install"] + (["--quiet"] if quiet else []) + [name]
            rc = run(argv, timeout=timeout or 3600)[0]
            return rc == 0, rc
        dn = _distro_name(name, pm)
        if dn is None and name in LINUX_SCRIPTS:
            for d in SCRIPT_DEPS.get(name, ()):
                if pm in ("apt", "dnf") and not pkg_installed(d):
                    ok, rc = pkg_install(d, timeout=timeout)
                    if not ok:
                        return False, rc
            # curl | sh, as their docs say; uv goes to ~/.local/bin, Ollama uses sudo (still valid from install.sh)
            env = dict(os.environ, UV_NO_MODIFY_PATH="1")
            rc = run(["/bin/sh", "-c", 'curl -fsSL "$1" | sh', "_", LINUX_SCRIPTS[name]], timeout=timeout or 1800, env=env)[0]
            return rc == 0, rc
        if name == "whisper.cpp" and pm in ("apt", "dnf"):
            return build_whisper(timeout)
        if dn is None or pm not in ("apt", "dnf"):
            return False, 2
        if pm == "apt":
            apt = _bin("apt-get", "/usr/bin/apt-get")
            if not _apt_updated:
                _apt_updated.append(run([sudo_bin(), "-n", apt, "update", "-q"], timeout=600)[0])
            argv = [sudo_bin(), "-n", "env", "DEBIAN_FRONTEND=noninteractive", apt, "install", "-y", "-q", dn]
        else:
            argv = [sudo_bin(), "-n", _bin("dnf", "/usr/bin/dnf"), "install", "-y", "-q", dn]
        rc = run(argv, timeout=timeout or 1800)[0]
        return rc == 0, rc

    def _local_bin():
        return os.path.join(os.path.expanduser("~"), ".local", "bin")

    def build_whisper(timeout=None):
        """(ok, rc). whisper.cpp at WHISPER_TAG (checked against WHISPER_SHA) built with cmake in
        ~/.local/share/alta/src/whisper.cpp, static (no shared library to find later), and whisper-cli copied to
        ~/.local/bin. Its build tools come from the distribution first. rc 3: the checkout is not the pinned commit."""
        for d in BUILD_DEPS.get(pkg_manager(), ()):
            if not pkg_installed(d):
                ok, rc = pkg_install(d, timeout=timeout)
                if not ok:
                    return False, rc
        base = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
        src = os.path.join(base, "alta", "src", "whisper.cpp")
        git, cmake = _bin("git", "/usr/bin/git"), _bin("cmake", "/usr/bin/cmake")
        if os.path.isdir(os.path.join(src, ".git")):
            steps = [[git, "-C", src, "fetch", "--quiet", "--depth", "1", "origin", "tag", WHISPER_TAG],
                     [git, "-C", src, "checkout", "--quiet", "--detach", WHISPER_TAG]]
        else:
            os.makedirs(os.path.dirname(src), exist_ok=True)
            steps = [[git, "clone", "--quiet", "--depth", "1", "--branch", WHISPER_TAG, WHISPER_URL, src]]
        for argv in steps:
            rc = run(argv, timeout=900)[0]
            if rc != 0:
                return False, rc
        rc, out, _ = run([git, "-C", src, "rev-parse", "HEAD"], timeout=30)
        if rc != 0 or out.strip() != WHISPER_SHA:
            return False, 3
        build = os.path.join(src, "build")
        for argv in ([cmake, "-S", src, "-B", build, "-DCMAKE_BUILD_TYPE=Release", "-DBUILD_SHARED_LIBS=OFF",
                      "-DWHISPER_BUILD_TESTS=OFF"],
                     [cmake, "--build", build, "--config", "Release", "--target", "whisper-cli", "-j",
                      str(os.cpu_count() or 2)]):
            rc = run(argv, timeout=timeout or 3600)[0]
            if rc != 0:
                return False, rc
        built = os.path.join(build, "bin", "whisper-cli")
        if not os.access(built, os.X_OK):
            return False, 1
        os.makedirs(_local_bin(), exist_ok=True)
        dst = os.path.join(_local_bin(), "whisper-cli")
        shutil.copyfile(built, dst + ".new")
        os.chmod(dst + ".new", 0o755)
        os.replace(dst + ".new", dst)
        return True, 0

    def pkg_hint(name, cask=False):
        pm = pkg_manager()
        if cask or name in LINUX_HINTS and (pm != "brew" or cask):
            return LINUX_HINTS.get(name, f"install {name} by hand")
        if pm == "brew":
            return f"brew install {name}"
        if pm == "dnf":
            return f"sudo dnf install {_distro_name(name, pm)}"
        return f"sudo apt-get install {_distro_name(name, 'apt')}"

    def pkg_service_start(name):
        if pkg_manager() == "brew":
            return run([brew_bin(), "services", "start", name], timeout=120)[0] == 0
        return as_admin([_systemctl(), "enable", "--now", name], timeout=120)

    # ---------------------------------------------------------- user services (systemd --user)
    def _systemctl():
        return _bin("systemctl", "/usr/bin/systemctl")

    def _units_dir():
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
        return os.path.join(base, "systemd", "user")

    def user_services_dir():
        """The rendered LaunchAgent plists are kept here; their systemd units go to ~/.config/systemd/user."""
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
        return os.path.join(base, "alta", "launchagents")

    def _q(arg):
        """systemd quoting for one ExecStart argument."""
        if arg and all(c.isalnum() or c in "/._-:=@+,%" for c in arg):
            return arg
        return '"' + arg.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%") + '"'

    def _calendar(d):
        days = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        wd = d.get("Weekday")
        date = f"*-{int(d['Month']):02d}-" if "Month" in d else "*-*-"
        date += f"{int(d['Day']):02d}" if "Day" in d else "*"
        hm = f"{int(d['Hour']):02d}" if "Hour" in d else "*"
        hm += f":{int(d['Minute']):02d}" if "Minute" in d else ":00"
        return (days[int(wd)] + " " if wd is not None else "") + f"{date} {hm}:00"

    def systemd_units(plist):
        """{filename: text}: the systemd --user unit(s) for one LaunchAgent (a parsed plist dict)."""
        label = plist["Label"]
        argv = plist.get("ProgramArguments") or [plist["Program"]]
        svc = ["[Unit]", f"Description={label} (Alta System, from {label}.plist)", "", "[Service]"]
        timer = "StartInterval" in plist or "StartCalendarInterval" in plist
        keep = plist.get("KeepAlive")
        svc.append("Type=oneshot" if timer and not keep else "Type=simple")
        svc.append("ExecStart=" + " ".join(_q(a) for a in argv))
        if plist.get("WorkingDirectory"):
            svc.append("WorkingDirectory=" + plist["WorkingDirectory"])
        for k, v in sorted((plist.get("EnvironmentVariables") or {}).items()):
            svc.append("Environment=" + _q(f"{k}={v}"))
        for key, name in (("StandardOutPath", "StandardOutput"), ("StandardErrorPath", "StandardError")):
            if plist.get(key):
                os.makedirs(os.path.dirname(plist[key]), exist_ok=True)
                svc.append(f"{name}=append:{plist[key]}")
        if keep:
            svc.append("Restart=" + ("on-failure" if isinstance(keep, dict) and keep.get("SuccessfulExit") is False else "always"))
            svc.append(f"RestartSec={int(plist.get('ThrottleInterval', 10))}")
        units = {}
        if timer:
            t = ["[Unit]", f"Description={label} timer (Alta System)", "", "[Timer]"]
            if "StartInterval" in plist:
                t += [f"OnUnitActiveSec={int(plist['StartInterval'])}s", "OnBootSec=60s" if not plist.get("RunAtLoad") else "OnActiveSec=1s"]
            cal = plist.get("StartCalendarInterval")
            for d in (cal if isinstance(cal, list) else [cal] if cal else []):
                t.append("OnCalendar=" + _calendar(d))
            if cal:
                t.append("Persistent=true")
            t += ["", "[Install]", "WantedBy=timers.target", ""]
            units[label + ".timer"] = "\n".join(t)
            svc.append("")
        else:
            svc += ["", "[Install]", "WantedBy=default.target", ""]
        units[label + ".service"] = "\n".join(svc)
        return units

    def _unit(label):
        return label + (".timer" if os.path.exists(os.path.join(_units_dir(), label + ".timer")) else ".service")

    def linger_on():
        """User services keep running without a login session (loginctl enable-linger, as the user, else sudo -n)."""
        lc = _bin("loginctl", "/usr/bin/loginctl")
        user = os.environ.get("USER") or os.path.basename(os.path.expanduser("~"))
        rc, out, _ = run([lc, "show-user", user, "--property=Linger"], timeout=20)
        if rc == 0 and out.strip() == "Linger=yes":
            return True
        return run([lc, "enable-linger", user], timeout=30)[0] == 0 or as_admin([lc, "enable-linger", user], timeout=30)

    def user_services_ready():
        """~/.config/systemd/user exists and is not group/world-writable. A umask of 002 (Ubuntu's default for users
        with their own group) leaves it 0775, and OpenClaw then refuses to install its Gateway service there
        ("unsafe-permissions", Ubuntu 24.04 VM, 2026-12-03). Only directories we own, never recursive."""
        d = _units_dir()
        try:
            os.makedirs(d, mode=0o700, exist_ok=True)
            for p in (d, os.path.dirname(d)):
                st = os.stat(p)
                if st.st_uid == os.getuid() and st.st_mode & 0o022:
                    os.chmod(p, st.st_mode & ~0o022 & 0o7777)
            return not os.stat(d).st_mode & 0o022
        except OSError:
            return False

    def service_status(label):
        return run([_systemctl(), "--user", "is-active", "--quiet", _unit(label)], timeout=30)[0] == 0

    def service_bootstrap(plist_path):
        try:
            with open(plist_path, "rb") as f:
                units = systemd_units(plistlib.load(f))
        except (OSError, ValueError, KeyError, plistlib.InvalidFileException) as e:
            return 1, "", f"{plist_path}: {e}"
        user_services_ready()
        for name, text in units.items():
            with open(os.path.join(_units_dir(), name), "w", encoding="utf-8") as f:
                f.write(text)
        linger_on()
        rc, out, err = run([_systemctl(), "--user", "daemon-reload"], timeout=60)
        if rc != 0:
            return rc, out, err
        main = next((n for n in units if n.endswith(".timer")), next(iter(units)))
        return run([_systemctl(), "--user", "enable", "--now", main], timeout=60)

    def service_unload(label):
        return run([_systemctl(), "--user", "disable", "--now", _unit(label)], timeout=60)[0] == 0

    def service_paused(label):
        """The owner paused LABEL (systemctl --user mask): never undone by an install."""
        return run([_systemctl(), "--user", "is-enabled", _unit(label)], timeout=30)[1].strip() == "masked"

    def service_pause_words(label):
        return "systemctl --user mask", f"systemctl --user unmask {_unit(label)}"

    def service_restart(label):
        return run([_systemctl(), "--user", "restart", label + ".service"], timeout=60)[0] == 0

    def units_dir():
        """Where systemd --user units live (~/.config/systemd/user): gbrain writes its own there."""
        return _units_dir()

    def service_enable(label):
        """Start a unit that is already written (one another tool installed, gbrain's autopilot) and keep it on."""
        return run([_systemctl(), "--user", "enable", "--now", _unit(label)], timeout=60)[0] == 0

    def system_service(name):
        """(present, active) of a system unit NAME.service (Ollama's installer sets up ollama.service)."""
        rc, out, _ = run([_systemctl(), "show", "-p", "LoadState", "-p", "ActiveState", name + ".service"], timeout=30)
        kv = dict(l.split("=", 1) for l in out.splitlines() if "=" in l) if rc == 0 else {}
        return kv.get("LoadState") == "loaded", kv.get("ActiveState") == "active"

    def system_service_restart(name):
        return as_admin([_systemctl(), "restart", name + ".service"], timeout=120)

    # ---------------------------------------------------------- Postgres (the brain's store: one cluster of the owner's)
    # The distribution's binaries (apt postgresql-N + postgresql-N-pgvector, dnf postgresql-server + pgvector), never
    # its system cluster: apt's default main cluster is turned off before the first install, the owner's cluster lives
    # in ~/.local/share/alta/postgres and runs as a systemd --user service on 127.0.0.1 (see alta-bootstrap S3).
    def _pg_root():
        return os.environ.get("ALTA_PLATFORM_PG_ROOT", "/usr/lib/postgresql")

    def _pg_createcluster_d():
        return os.environ.get("ALTA_PLATFORM_PG_CREATECLUSTER_D", "/etc/postgresql-common/createcluster.d")

    def pg_bindir():
        """The folder holding postgres/initdb/psql: /usr/lib/postgresql/N/bin (Debian, Ubuntu; the highest N
        installed) or /usr/bin (Fedora). None when no server is installed. ALTA_PLATFORM_PG_BIN (tests)."""
        forced = os.environ.get("ALTA_PLATFORM_PG_BIN")
        if forced:
            return forced if os.access(os.path.join(forced, "postgres"), os.X_OK) else None
        try:
            majors = sorted(int(d) for d in os.listdir(_pg_root()) if d.isdigit()
                            and os.access(os.path.join(_pg_root(), d, "bin", "postgres"), os.X_OK))
        except OSError:
            majors = []
        if majors:
            return os.path.join(_pg_root(), str(majors[-1]), "bin")
        return "/usr/bin" if os.access("/usr/bin/postgres", os.X_OK) and os.access("/usr/bin/initdb", os.X_OK) else None

    def pg_major():
        """The server's major version: the installed one (postgres --version), else the one the distribution would
        install (apt: what the postgresql metapackage depends on). None when unknown."""
        b = pg_bindir()
        if b:
            rc, out, _ = run([os.path.join(b, "postgres"), "--version"], timeout=30)
            m = re.search(r"\b(\d+)(?:\.\d+)*\s*$", out.strip()) if rc == 0 else None
            if m:
                return int(m.group(1))
        if pkg_manager() == "apt":
            rc, out, _ = run([_bin("apt-cache", "/usr/bin/apt-cache"), "depends", "postgresql"], timeout=60)
            m = re.search(r"Depends:\s*postgresql-(\d+)\b", out) if rc == 0 else None
            if m:
                return int(m.group(1))
        return None

    def pg_packages():
        """The distribution packages of the server and pgvector, [] when the major cannot be known (apt)."""
        pm = pkg_manager()
        if pm == "dnf":
            return ["postgresql-server", "pgvector"]
        n = pg_major()
        return [f"postgresql-{n}", f"postgresql-{n}-pgvector"] if pm == "apt" and n else []

    def pg_missing():
        return [p for p in pg_packages() if not pkg_installed(p)]

    def pg_install(packages):
        """(ok, detail). apt: first turns off the main cluster Debian creates on install (a postgresql-common
        createcluster.d drop-in, written only when absent), so nothing but the owner's cluster ever listens."""
        if pkg_manager() == "apt":
            d = _pg_createcluster_d()
            conf = os.path.join(d, "alta-no-main-cluster.conf")
            if not os.path.exists(conf):
                text = ("# Alta System: the brain runs its own cluster as the owner (systemd --user); no system main\n"
                        "# cluster on 5432. Remove this file to get Debian's default back.\ncreate_main_cluster = false\n")
                if not as_admin(["mkdir", "-p", d], timeout=30) or \
                        run([sudo_bin(), "-n", "tee", conf], input_text=text, timeout=30)[0] != 0:
                    return False, f"cannot write {conf} (sudo)"
        for p in packages:
            ok, rc = pkg_install(p)
            if not ok:
                return False, f"{pkg_hint(p)} failed (exit {rc})"
        return True, ""

    def pg_data_dir():
        base = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
        return os.path.join(base, "alta", "postgres")

    def pg_initdb(data, user):
        """initdb an EMPTY cluster as the owner: UTF8, trust on loopback for the owner (as Homebrew's), peer on the
        socket. (rc, out, err)."""
        os.makedirs(os.path.dirname(data), exist_ok=True)
        return run([os.path.join(pg_bindir() or "/usr/bin", "initdb"), "-D", data, "-U", user, "-E", "UTF8",
                    "--locale=C", "--auth-local=peer", "--auth-host=trust"], timeout=300)

    def pg_service_plist(label, data, host, port):
        """The LaunchAgent-shaped description of the cluster's service (written next to the others and turned into a
        systemd --user unit by service_bootstrap). -k: its socket in the data folder (/var/run/postgresql is root's)."""
        b = pg_bindir() or "/usr/bin"
        logs = os.path.join(logs_dir(), "postgres")
        return {"Label": label, "ProgramArguments": [os.path.join(b, "postgres"), "-D", data, "-h", host, "-p",
                                                       str(port), "-k", data],
                "RunAtLoad": True, "KeepAlive": True, "ThrottleInterval": 5,
                "StandardOutPath": os.path.join(logs, "stdout.log"), "StandardErrorPath": os.path.join(logs, "stderr.log")}

    def tcp_listen_addrs(port):
        """The local addresses something listens on for TCP port (ss -Hltn): 127.0.0.1, [::1], 0.0.0.0, [::] ..."""
        rc, out, _ = run([_bin("ss", "/usr/bin/ss"), "-Hltn", f"sport = :{port}"], timeout=30)
        addrs = []
        for ln in out.splitlines() if rc == 0 else []:
            f = ln.split()
            if len(f) >= 4:
                a = f[3].rsplit(":", 1)[0]
                a = a.split("%", 1)[0] + ("]" if a.startswith("[") and "%" in a else "")
                if a not in addrs:
                    addrs.append(a)
        return addrs

    # ---------------------------------------------------------- opening things
    def open_bin():
        return os.environ.get("ALTA_OPEN_CMD") or os.environ.get("ALTA_BOOTSTRAP_OPEN") or "xdg-open"

    def _graphical():
        return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))

    def _windows_open_argvs(target):
        """WSL: the commands that open TARGET in Windows (its default browser for a URL), first available first.
        wslview (wslu) when installed, else explorer.exe, else PowerShell's Start-Process (no cmd.exe: & in a URL)."""
        out = []
        if shutil.which("wslview"):
            out.append(["wslview", target])
        if shutil.which("explorer.exe"):
            out.append(["explorer.exe", target])
        ps = shutil.which("powershell.exe")
        if ps:
            out.append([ps, "-NoProfile", "-NonInteractive", "-Command",
                        "Start-Process -FilePath $env:ALTA_OPEN_TARGET"])
        return out

    def _windows_open(target):
        for argv in _windows_open_argvs(target):
            env = None
            if argv[0].endswith("powershell.exe"):   # the target travels in the environment, not in a command string
                env = dict(os.environ, ALTA_OPEN_TARGET=target)
                env["WSLENV"] = ":".join(x for x in (env.get("WSLENV", ""), "ALTA_OPEN_TARGET") if x)
            rc = run(argv, timeout=60, env=env)[0]
            # explorer.exe exits 1 even when it opened the page: any start counts, only "not found" falls through
            if rc == 0 or (argv[0] == "explorer.exe" and rc == 1):
                return True
        return False

    def open_in_terminal(command_file):
        """A new terminal window running the script, when there is a desktop; False on a headless host (the caller
        then tells the owner to open a second terminal or SSH session). WSL: a new Windows console running it in
        this distribution."""
        if is_wsl() and os.environ.get("WSL_DISTRO_NAME"):
            ps = shutil.which("powershell.exe")
            if ps:
                env = dict(os.environ, ALTA_OPEN_TARGET=command_file)
                env["WSLENV"] = ":".join(x for x in (env.get("WSLENV", ""), "ALTA_OPEN_TARGET", "WSL_DISTRO_NAME") if x)
                return run([ps, "-NoProfile", "-NonInteractive", "-Command",
                            "Start-Process wsl.exe -ArgumentList @('-d', $env:WSL_DISTRO_NAME, '--', $env:ALTA_OPEN_TARGET)"],
                           timeout=60, env=env)[0] == 0
        if not _graphical():
            return False
        for argv in (["x-terminal-emulator", "-e", command_file], ["gnome-terminal", "--", command_file],
                     ["konsole", "-e", command_file], ["xterm", "-e", command_file]):
            if shutil.which(argv[0]):
                try:
                    subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL, start_new_session=True)
                    return True
                except OSError:
                    continue
        return False

    def open_app(app, background=False):
        return False

    def open_url(url):
        if os.environ.get("ALTA_OPEN_CMD") or os.environ.get("ALTA_BOOTSTRAP_OPEN"):
            return run([open_bin(), url], timeout=60)[0] == 0
        if is_wsl():   # the Windows browser: a 127.0.0.1 URL served in WSL is reachable from Windows
            return _windows_open(url)
        if not _graphical():
            return False
        return run([open_bin(), url], timeout=60)[0] == 0

    # ---------------------------------------------------------- secrets (Secret Service; attributes only)
    def security_bin():
        return os.environ.get("ALTA_PLATFORM_SECURITY", "secret-tool")

    def secret_exists(service):
        rc, _, _ = run([security_bin(), "lookup", "service", service], timeout=30)   # output discarded, never shown
        return rc == 0

    def secret_mark(service):
        rc, out, _ = run([security_bin(), "search", "--all", "service", service], timeout=30)
        if rc != 0:
            return ""
        return "\n".join(l for l in out.splitlines() if l.startswith("modified"))   # never the secret line

    def claude_credentials_mark():
        """Claude Code keeps its sign-in in ~/.claude/.credentials.json on Linux: its modification time."""
        base = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
        try:
            return str(os.stat(os.path.join(base, ".credentials.json")).st_mtime_ns)
        except OSError:
            return ""

    def install_app_image(image, dest_dir=None):
        return False, "unsupported", "disk images are a macOS format"

    # ---------------------------------------------------------- machine name, power
    def _hostnamectl():
        return _bin("hostnamectl", "/usr/bin/hostnamectl")

    def computer_name():
        rc, out, _ = run([_hostnamectl(), "hostname", "--pretty"], timeout=10)
        return (out.strip() if rc == 0 else "") or local_host_name()

    def local_host_name():
        rc, out, _ = run([_bin("hostname", "/bin/hostname")], timeout=10)
        return out.strip() if rc == 0 else ""

    def set_computer_name(name, host):
        if is_wsl():   # WSL takes its host name from Windows (and hostnamectl has nothing to set there)
            return False
        h = _hostnamectl()
        return all([as_admin([h, "set-hostname", host]), as_admin([h, "set-hostname", "--pretty", name])])

    def power_settings():
        if is_wsl():   # sleep is Windows' setting: install.ps1 sets powercfg (no standby on AC power)
            return {}
        got = {}
        for t in SLEEP_TARGETS:
            rc, out, _ = run([_systemctl(), "is-enabled", t], timeout=20)
            got[t] = out.strip() or "unknown"
        return got

    def power_server_ok():
        return is_wsl() or all(v == "masked" for v in power_settings().values())

    def power_set_server():
        return is_wsl() or as_admin([_systemctl(), "mask"] + list(SLEEP_TARGETS))

    def power_describe():
        if is_wsl():
            return "set on the Windows side by install.ps1: no standby on AC power, WSL kept running"
        s = power_settings()
        state = "sleep masked" if all(v == "masked" for v in s.values()) else \
            ", ".join(f"{k.split('.')[0]} {v}" for k, v in s.items())
        return state + "; restart after a power cut is a firmware (BIOS) setting"
