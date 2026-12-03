"""alta_platform: the operating-system calls of the installer, behind one small interface.

alta-bootstrap's machine phase (the install steps that used to live in install.sh) calls the OS only through this
module: package manager, user services, opening apps and files, the login keychain, disk images and signatures,
hardware facts. macOS is the only implementation today; a Linux one goes next to it later (same function names), so
no new macOS-only call may appear outside this file in that code.

Every function is synchronous, bounded, never raises for an ordinary failure (it returns False / None / an error
string instead) and never prints. Paths and binaries can be redirected for tests through the ALTA_PLATFORM_* variables
documented next to each function.
Python 3.9 compatible (the engine self-test imports it with /usr/bin/python3).
"""
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tempfile

NAME = "macos" if sys.platform == "darwin" else sys.platform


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
    if sys.platform != "darwin":
        return f"{sys.platform}: only macOS is supported for now"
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


def service_load(plist_path):
    rc, _, err = run([launchctl_bin(), "bootstrap", f"gui/{os.getuid()}", plist_path], timeout=60)
    return rc == 0


def service_unload(label):
    rc, _, _ = run([launchctl_bin(), "bootout", f"gui/{os.getuid()}/{label}"], timeout=60)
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
