#!/usr/bin/env python3
"""lib/alta_platform.py, Linux implementation (ALTA_PLATFORM_OS=linux), against fakes on PATH in a temp HOME: systemd
--user units generated from the LaunchAgent plists (services and timers), linger, load/status/unload/restart, apt and
dnf packages through sudo -n (one apt-get update), packages without a distribution package, secret-tool (never the
secret), the Claude credentials file, hostnamectl, masked sleep targets, nothing opened on a headless host, and no
macOS command ever called. Runs on macOS and Linux; installs nothing, writes only in a temp dir."""
import os
import plistlib
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="alta-platform-linux.")
FAKES = os.path.join(TMP, "bin")
CALLS = os.path.join(TMP, "calls")
os.makedirs(FAKES)
os.environ.update({"ALTA_PLATFORM_OS": "linux", "HOME": os.path.join(TMP, "home"), "USER": "maria", "CALLS": CALLS,
                   "PATH": FAKES + os.pathsep + "/usr/bin:/bin"})
for k in ("XDG_CONFIG_HOME", "XDG_STATE_HOME", "CLAUDE_CONFIG_DIR", "DISPLAY", "WAYLAND_DISPLAY", "ALTA_OPEN_CMD",
          "ALTA_BOOTSTRAP_OPEN", "ALTA_BOOTSTRAP_BREW", "ALTA_PLATFORM_PKG", "ALTA_PLATFORM_SECURITY", "ALTA_PLATFORM_SUDO",
          "WSL_DISTRO_NAME", "WSLENV", "ALTA_PLATFORM_SYSTEMD_DIR"):
    os.environ.pop(k, None)
os.makedirs(os.environ["HOME"])
os.environ["ALTA_PLATFORM_SUDO"] = os.path.join(FAKES, "sudo")   # never the real sudo
os.environ["ALTA_PLATFORM_WSL"] = "0"   # plain Linux unless a test says WSL (even when this runs inside WSL)
sys.path.insert(0, os.path.join(ROOT, "lib"))
import alta_platform as P  # noqa: E402

LOG = 'echo "$(basename "$0") $*" >> "$CALLS"'
FAKE = {
    "sudo": LOG + '\nshift; exec "$@"',
    "systemctl": LOG + '\ncase "$*" in *is-active*) exit "${FAKE_ACTIVE:-0}";; *is-enabled*) echo "${FAKE_ENABLED:-enabled}";; '
                 '*show*) printf "%b" "${FAKE_SHOW:-LoadState=not-found\\nActiveState=inactive\\n}";; esac',
    "apt-cache": LOG + '\nprintf "postgresql\\n  Depends: postgresql-common\\n  Depends: postgresql-16\\n"',
    "ss": LOG + '\nprintf "%b" "${FAKE_SS:-}"',
    "git": LOG + '\ncase "$*" in *clone*) mkdir -p "${!#}/.git";; *rev-parse*) echo "${FAKE_SHA:-96ec4d9823e9d0211944172da35f9f29134af990}";; esac',
    "cmake": LOG + '\n[ "$1" = --build ] && mkdir -p "$2/bin" && printf "#!/bin/sh\\n" > "$2/bin/whisper-cli" && chmod +x "$2/bin/whisper-cli"; exit 0',
    "loginctl": LOG + '\n[ "$1" = show-user ] && echo "Linger=${FAKE_LINGER:-no}"; exit 0',
    "hostnamectl": LOG + '\n[ "$1 $2" = "hostname --pretty" ] && echo "Maria box"; exit 0',
    "hostname": 'echo maria-box',
    "apt-get": LOG,
    "dnf": LOG,
    "dpkg-query": LOG + '\ncase " ${FAKE_INSTALLED:-} " in *" ${!#} "*) printf "install ok installed";; *) exit 1;; esac',
    "rpm": LOG + '\ncase " ${FAKE_INSTALLED:-} " in *" ${!#} "*) exit 0;; *) exit 1;; esac',
    "curl": LOG,          # never the network: logs the URL, prints nothing
    "sh": LOG + "\ncat >/dev/null",
    "secret-tool": LOG + '\ncase "$1" in lookup) echo SECRET-VALUE;; search) printf "secret = SECRET-VALUE\\nmodified = 2026-12-03 01:00:00\\n";; esac',
}
for name, body in FAKE.items():
    with open(os.path.join(FAKES, name), "w") as f:
        f.write("#!/bin/bash\n" + body + "\n")
    os.chmod(os.path.join(FAKES, name), 0o755)
MACOS = ("launchctl", "pmset", "scutil", "security", "plutil", "brew", "open", "codesign", "spctl", "hdiutil", "sw_vers")
for name in MACOS:   # a macOS command reached through PATH leaves a trace
    with open(os.path.join(FAKES, name), "w") as f:
        f.write('#!/bin/bash\necho "$(basename "$0") $*" >> "$CALLS.macos"\nexit 1\n')
    os.chmod(os.path.join(FAKES, name), 0o755)

passed = failed = 0


def t(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print("PASS", name)
    else:
        failed += 1
        print("FAIL", name, "|", str(detail)[:600])


def calls():
    try:
        return open(CALLS).read().splitlines()
    except OSError:
        return []


def reset(**env):
    open(CALLS, "w").close()
    for k in ("FAKE_ACTIVE", "FAKE_ENABLED", "FAKE_LINGER", "FAKE_INSTALLED", "ALTA_PLATFORM_PKG", "DISPLAY", "FAKE_SHOW",
              "FAKE_SS", "FAKE_SHA", "WSL_DISTRO_NAME", "WSLENV", "ALTA_PLATFORM_SYSTEMD_DIR"):
        os.environ.pop(k, None)
    os.environ["ALTA_PLATFORM_WSL"] = "0"
    os.environ.update(env)
    P._apt_updated.clear()


HOME = os.environ["HOME"]
t("packages: H3 adds ruby on Linux (the Engine reads YAML with /usr/bin/ruby), the distribution's own package",
  P.EXTRA_FORMULAE == ("ruby",) and P._distro_name("ruby", "apt") == "ruby" and P._distro_name("ruby", "dnf") == "ruby",
  P.EXTRA_FORMULAE)
t("platform: ALTA_PLATFORM_OS=linux picks the Linux implementation, no desktop apps",
  P.NAME == "linux" and P.DESKTOP_APPS is False and P.supported() is None, (P.NAME, P.DESKTOP_APPS))
t("folders: logs in ~/.local/state/alta/logs, plists kept in ~/.config/alta/launchagents",
  P.logs_dir() == os.path.join(HOME, ".local/state/alta/logs")
  and P.user_services_dir() == os.path.join(HOME, ".config/alta/launchagents"), (P.logs_dir(), P.user_services_dir()))

# --- systemd units from LaunchAgent plists
daemon = {"Label": "ai.alta.gbrain-mcp", "ProgramArguments": ["/opt/x/bin/gbrain", "serve", "--name", "My brain"],
          "EnvironmentVariables": {"PATH": "/usr/bin:/bin", "NOTE": "a b"}, "WorkingDirectory": "/srv/x",
          "StandardOutPath": os.path.join(HOME, "Library/Logs/gbrain-mcp/out.log"), "KeepAlive": True, "RunAtLoad": True}
u = P.systemd_units(daemon)
svc = u.get("ai.alta.gbrain-mcp.service", "")
t("units: KeepAlive daemon -> one service, quoted argv, environment, working dir, log appended, Restart=always",
  list(u) == ["ai.alta.gbrain-mcp.service"] and 'ExecStart=/opt/x/bin/gbrain serve --name "My brain"' in svc
  and 'Environment="NOTE=a b"' in svc and "Environment=PATH=/usr/bin:/bin" in svc and "WorkingDirectory=/srv/x" in svc
  and f"StandardOutput=append:{HOME}/Library/Logs/gbrain-mcp/out.log" in svc and "Restart=always" in svc
  and "WantedBy=default.target" in svc and "Type=simple" in svc
  and os.path.isdir(os.path.join(HOME, "Library/Logs/gbrain-mcp")), svc)
cal = {"Label": "ai.alta.sunrise", "ProgramArguments": ["/bin/sh", "-c", "echo 100%"],
       "StartCalendarInterval": [{"Hour": 7, "Minute": 30}, {"Weekday": 1, "Hour": 9, "Minute": 0}]}
u = P.systemd_units(cal)
timer, svc = u.get("ai.alta.sunrise.timer", ""), u.get("ai.alta.sunrise.service", "")
t("units: StartCalendarInterval -> oneshot service + timer (OnCalendar per entry, Persistent), % escaped",
  "OnCalendar=*-*-* 07:30:00" in timer and "OnCalendar=Mon *-*-* 09:00:00" in timer and "Persistent=true" in timer
  and "WantedBy=timers.target" in timer and "Type=oneshot" in svc and '"echo 100%%"' in svc
  and "[Install]" not in svc, (timer, svc))
u = P.systemd_units({"Label": "ai.alta.poll", "Program": "/usr/local/bin/poll", "StartInterval": 300})
t("units: StartInterval -> OnUnitActiveSec timer", "OnUnitActiveSec=300s" in u.get("ai.alta.poll.timer", ""), u)

# --- load, status, restart, unload
reset()
la = P.user_services_dir()
os.makedirs(la, exist_ok=True)
pl = os.path.join(la, "ai.alta.sunrise.plist")
with open(pl, "wb") as f:
    plistlib.dump(cal, f)
rc, out, err = P.service_bootstrap(pl)
units = os.path.join(HOME, ".config/systemd/user")
c = calls()
t("load: units written to ~/.config/systemd/user, linger enabled, daemon-reload, enable --now the timer",
  rc == 0 and os.path.isfile(os.path.join(units, "ai.alta.sunrise.timer"))
  and os.path.isfile(os.path.join(units, "ai.alta.sunrise.service"))
  and "loginctl enable-linger maria" in c and "systemctl --user daemon-reload" in c
  and c[-1] == "systemctl --user enable --now ai.alta.sunrise.timer", (rc, err, c))
reset(FAKE_LINGER="yes")
P.service_bootstrap(pl)
t("load: linger already on -> not enabled again", "loginctl enable-linger maria" not in calls(), calls())
reset()
ok_active = P.service_status("ai.alta.sunrise")
os.environ["FAKE_ACTIVE"] = "3"
t("status: is-active on the timer when there is one; inactive -> False",
  ok_active and not P.service_status("ai.alta.sunrise")
  and calls()[0] == "systemctl --user is-active --quiet ai.alta.sunrise.timer", calls())
reset()
t("restart and unload: restart the service, disable --now the timer",
  P.service_restart("ai.alta.sunrise") and P.service_unload("ai.alta.sunrise")
  and calls() == ["systemctl --user restart ai.alta.sunrise.service",
                  "systemctl --user disable --now ai.alta.sunrise.timer"], calls())
os.chmod(units, 0o775)
os.chmod(os.path.dirname(units), 0o777)
ready = P.user_services_ready()
t("user services: a group/world-writable ~/.config/systemd{,/user} (umask 002) loses go-w, nothing else changes",
  ready and os.stat(units).st_mode & 0o777 == 0o755 and os.stat(os.path.dirname(units)).st_mode & 0o777 == 0o755
  and P.HERE == "this computer", oct(os.stat(units).st_mode))
bad = os.path.join(TMP, "broken.plist")
open(bad, "w").write("not a plist")
rc, _, err = P.service_bootstrap(bad)
t("load: a broken plist is an error, nothing run", rc == 1 and "broken.plist" in err, (rc, err))

# --- packages
reset(ALTA_PLATFORM_PKG="apt", FAKE_INSTALLED="git")
inst = (P.pkg_installed("git"), P.pkg_installed("node"))
r1, r2 = P.pkg_install("node"), P.pkg_install("sqlite")
c = calls()
t("apt: installed check by dpkg-query; installs through sudo -n apt-get -y with the distro names, one update",
  inst == (True, False) and r1 == (True, 0) and r2 == (True, 0)
  and sum("apt-get update" in x for x in c if x.startswith("sudo")) == 1
  and "sudo -n env DEBIAN_FRONTEND=noninteractive apt-get install -y -q nodejs" in " | ".join(c).replace(FAKES + "/", "")
  and any(x.endswith("install -y -q sqlite3") and x.startswith("sudo") for x in c), (inst, r1, r2, c))
reset(ALTA_PLATFORM_PKG="none")
t("no apt/dnf: not packaged and no publisher script (whisper.cpp) or a desktop app -> rc 2 and a hint, nothing run",
  P.pkg_install("whisper.cpp") == (False, 2) and P.pkg_install("obsidian", cask=True) == (False, 2) and calls() == []
  and "astral.sh/uv" in P.pkg_hint("uv") and P.pkg_hint("jq") == "sudo apt-get install jq"
  and "obsidian.md" in P.pkg_hint("obsidian", cask=True), calls())
reset(ALTA_PLATFORM_PKG="apt", FAKE_INSTALLED="zstd")
r_uv, r_ol = P.pkg_install("uv"), P.pkg_install("ollama")
t("apt: uv and Ollama from their publisher's install script (curl | sh), never through apt",
  r_uv == (True, 0) and r_ol == (True, 0)   # curl and sh run side by side in the pipe: their order is not fixed
  and sorted(x for x in calls() if not x.startswith("dpkg-query")) == [
      "curl -fsSL https://astral.sh/uv/install.sh", "curl -fsSL https://ollama.com/install.sh", "sh ", "sh "]
  and not any("apt-get" in x for x in calls())   # zstd already there
  and calls().index("curl -fsSL https://astral.sh/uv/install.sh") < calls().index("curl -fsSL https://ollama.com/install.sh"),
  calls())
reset(ALTA_PLATFORM_PKG="apt")
r_ol = P.pkg_install("ollama")
c = [x.replace(FAKES + "/", "") for x in calls()]
zi = [i for i, x in enumerate(c) if x.startswith("sudo") and x.endswith("apt-get install -y -q zstd")]
t("apt: zstd first when missing (Ollama's script needs it; WSL's Ubuntu lacks it), then the script",
  r_ol == (True, 0) and len(zi) == 1 and zi[0] < c.index("curl -fsSL https://ollama.com/install.sh"), c)
reset(ALTA_PLATFORM_PKG="dnf", FAKE_INSTALLED="sqlite")
t("dnf: rpm -q, sudo -n dnf install -y with the Fedora name",
  P.pkg_installed("sqlite") and P.pkg_install("node") == (True, 0)
  and any(x.startswith("sudo -n") and x.endswith("dnf install -y -q nodejs") for x in calls())
  and P.pkg_hint("sqlite") == "sudo dnf install sqlite", calls())

reset(ALTA_PLATFORM_PKG="apt", FAKE_INSTALLED="build-essential cmake git")
wbin = os.path.join(os.environ["HOME"], ".local", "bin", "whisper-cli")
before = P.pkg_installed("whisper.cpp")
r = P.pkg_install("whisper.cpp")
c = [x.replace(FAKES + "/", "") for x in calls()]
src = os.path.join(os.environ["HOME"], ".local", "share", "alta", "src", "whisper.cpp")
t("apt: whisper.cpp built from its pinned tag (cmake, static) into ~/.local/bin/whisper-cli, found there afterwards",
  not before and r == (True, 0) and os.access(wbin, os.X_OK) and P.pkg_installed("whisper.cpp")
  and f"git clone --quiet --depth 1 --branch v1.9.6 https://github.com/ggml-org/whisper.cpp {src}" in c
  and any(x.startswith("cmake -S") and "-DBUILD_SHARED_LIBS=OFF" in x for x in c)
  and any(x.startswith("cmake --build") and "--target whisper-cli" in x for x in c)
  and not any("apt-get install" in x for x in c), c)
reset(ALTA_PLATFORM_PKG="apt", FAKE_INSTALLED="build-essential cmake git", FAKE_SHA="0" * 40)
r = P.pkg_install("whisper.cpp")
t("apt: whisper.cpp at another commit than the pin -> rc 3, nothing built (rerun fetches the tag in the clone)",
  r == (False, 3) and not any(x.startswith("cmake") for x in calls())
  and any("fetch --quiet --depth 1 origin tag v1.9.6" in x for x in calls()), calls())
reset(ALTA_PLATFORM_PKG="apt")
os.remove(wbin)
P.pkg_install("whisper.cpp")
t("apt: whisper.cpp build tools come from apt first", any(x.endswith("install -y -q build-essential") for x in calls())
  and any(x.endswith("install -y -q cmake") for x in calls()), calls())

# --- Postgres: the distribution's binaries, the owner's own cluster
PGROOT = os.path.join(TMP, "pgroot")
CCD = os.path.join(TMP, "etc", "createcluster.d")
reset(ALTA_PLATFORM_PKG="apt", ALTA_PLATFORM_PG_ROOT=PGROOT, ALTA_PLATFORM_PG_CREATECLUSTER_D=CCD)
t("postgres: nothing installed -> major from apt-cache (postgresql-16), packages server + pgvector, both missing",
  P.pg_bindir() is None and P.pg_major() == 16 and P.pg_packages() == ["postgresql-16", "postgresql-16-pgvector"]
  and P.pg_missing() == ["postgresql-16", "postgresql-16-pgvector"], calls())
reset(ALTA_PLATFORM_PKG="apt", ALTA_PLATFORM_PG_ROOT=PGROOT, ALTA_PLATFORM_PG_CREATECLUSTER_D=CCD)
ok, detail = P.pg_install(["postgresql-16", "postgresql-16-pgvector"])
conf = open(os.path.join(CCD, "alta-no-main-cluster.conf")).read()
c = calls()
t("postgres: apt's main cluster turned off (createcluster.d drop-in, through sudo -n) BEFORE the packages",
  ok and "create_main_cluster = false" in conf
  and c.index(next(x for x in c if x.startswith("sudo -n tee"))) < c.index(next(x for x in c if "install -y -q postgresql-16" in x))
  and any(x.endswith("install -y -q postgresql-16-pgvector") for x in c), (ok, detail, c))
reset(ALTA_PLATFORM_PKG="apt", ALTA_PLATFORM_PG_ROOT=PGROOT, ALTA_PLATFORM_PG_CREATECLUSTER_D=CCD)
open(os.path.join(CCD, "alta-no-main-cluster.conf"), "w").write("kept\n")
P.pg_install(["postgresql-16"])
t("postgres: an existing drop-in is never rewritten", open(os.path.join(CCD, "alta-no-main-cluster.conf")).read() == "kept\n"
  and not any(x.startswith("sudo -n tee") for x in calls()), calls())
os.makedirs(os.path.join(PGROOT, "16", "bin"))
for name, body in (("postgres", 'echo "postgres (PostgreSQL) 16.11 (Ubuntu 16.11-0ubuntu0.24.04.1)"'),
                   ("initdb", 'echo "initdb $*" >> "$CALLS"; mkdir -p "$2"; echo 16 > "$2/PG_VERSION"')):
    with open(os.path.join(PGROOT, "16", "bin", name), "w") as f:
        f.write("#!/bin/bash\n" + body + "\n")
    os.chmod(os.path.join(PGROOT, "16", "bin", name), 0o755)
reset(ALTA_PLATFORM_PKG="apt", ALTA_PLATFORM_PG_ROOT=PGROOT)
data = P.pg_data_dir()
rc, _, _ = P.pg_initdb(data, "maria")
units = P.systemd_units(P.pg_service_plist("ai.altasystem.postgres", data, "127.0.0.1", 5432))
svc = units["ai.altasystem.postgres.service"]
t("postgres: installed major from postgres --version; initdb as the owner in ~/.local/share/alta/postgres "
  "(trust on loopback only, peer on the socket)",
  P.pg_bindir() == os.path.join(PGROOT, "16", "bin") and P.pg_major() == 16 and rc == 0
  and data == os.path.join(os.environ["HOME"], ".local", "share", "alta", "postgres")
  and os.path.isfile(os.path.join(data, "PG_VERSION"))
  and any(x.startswith(f"initdb -D {data} -U maria -E UTF8") and "--auth-host=trust" in x and "--auth-local=peer" in x
          for x in calls()), calls())
t("postgres: its systemd --user unit runs postgres on 127.0.0.1:5432 only, socket in the data folder, restarts, logs "
  "under ~/.local/state/alta/logs/postgres",
  f"ExecStart={PGROOT}/16/bin/postgres -D {data} -h 127.0.0.1 -p 5432 -k {data}" in svc and "Restart=always" in svc
  and os.path.join(os.environ["HOME"], ".local", "state", "alta", "logs", "postgres", "stderr.log") in svc, svc)
reset(FAKE_SS="LISTEN 0 244 127.0.0.1:5432 0.0.0.0:*\nLISTEN 0 244 [::1]:5432 [::]:*\nLISTEN 0 244 *:5432 *:*\n")
t("listeners: ss -Hltn addresses (127.0.0.1, [::1], *)", P.tcp_listen_addrs(5432) == ["127.0.0.1", "[::1]", "*"]
  and any("ss -Hltn sport = :5432" in x for x in calls()), (P.tcp_listen_addrs(5432), calls()))

# --- system services (Ollama's own ollama.service), user units written by others (gbrain autopilot)
reset()
absent = P.system_service("ollama")
os.environ["FAKE_SHOW"] = "LoadState=loaded\nActiveState=active\n"
present = P.system_service("ollama")
P.system_service_restart("ollama")
P.service_enable("gbrain-autopilot")
c = [x.replace(FAKES + "/", "") for x in calls()]
t("system services: ollama.service present/active from systemctl show; restart through sudo -n; enable --now a user unit",
  absent == (False, False) and present == (True, True)
  and any(x.startswith("sudo -n") and x.endswith("systemctl restart ollama.service") for x in c)
  and "systemctl --user enable --now gbrain-autopilot.service" in c
  and P.units_dir() == os.path.join(os.environ["HOME"], ".config", "systemd", "user"), c)

# --- a paused job (the owner masked it) is reported, never unmasked
reset()
on = P.service_paused("ai.altasystem.pulse")
os.environ["FAKE_ENABLED"] = "masked"
off = P.service_paused("ai.altasystem.pulse")
t("pause: a masked unit is paused, the undo is systemctl --user unmask",
  on is False and off is True and P.service_pause_words("ai.altasystem.pulse")[1] == "systemctl --user unmask ai.altasystem.pulse.service"
  and not any("unmask" in x for x in calls()), calls())

# --- secrets, Claude
reset()
mark = P.secret_mark("openclaw-telegram")
t("secret-tool: exists by lookup, mark keeps only the modified line, never the secret",
  P.secret_exists("openclaw-telegram") and mark == "modified = 2026-12-03 01:00:00" and "SECRET" not in mark, mark)
cd = os.path.join(TMP, "claude")
os.makedirs(cd)
os.environ["CLAUDE_CONFIG_DIR"] = cd
before = P.claude_credentials_mark()
open(os.path.join(cd, ".credentials.json"), "w").write("{}")
t("Claude credentials: the file's mtime in $CLAUDE_CONFIG_DIR, empty before sign-in",
  before == "" and P.claude_credentials_mark().isdigit())
os.environ.pop("CLAUDE_CONFIG_DIR")

# --- name, power, opening
reset()
t("name: hostnamectl pretty name; set through sudo -n hostnamectl (host and pretty)",
  P.computer_name() == "Maria box" and P.set_computer_name("Maria box", "maria-box")
  and any(x.startswith("sudo -n") and x.endswith("hostnamectl set-hostname maria-box") for x in calls())
  and any(x.endswith("set-hostname --pretty Maria box") for x in calls()), calls())
reset()
off = P.power_server_ok()
P.power_set_server()
os.environ["FAKE_ENABLED"] = "masked"
t("power: server-ready when the sleep targets are masked; set masks them through sudo -n systemctl",
  not off and P.power_server_ok()
  and any(x.startswith("sudo -n") and x.endswith("mask sleep.target suspend.target hibernate.target hybrid-sleep.target")
          for x in calls()), calls())
reset()
t("headless: no browser and no terminal window opened, no app bundle",
  P.open_url("https://example.com") is False and P.open_in_terminal("/tmp/x.sh") is False
  and P.open_app("OpenClaw") is False and P.install_app_image("/tmp/x.dmg")[0] is False and calls() == [], calls())

# --- WSL2 on Windows: links in the Windows browser, name and sleep left to Windows, systemd required
WINBIN = os.path.join(TMP, "winbin")
os.makedirs(WINBIN)
for name, body in (("wslview", LOG + '\nexit "${FAKE_WSLVIEW:-0}"'), ("explorer.exe", LOG + "\nexit 1"),
                   ("powershell.exe", LOG + '\necho "powershell.exe target=$ALTA_OPEN_TARGET wslenv=$WSLENV" >> "$CALLS"'),
                   ("hostnamectl", LOG + '\n[ "$1 $2" = "hostname --pretty" ] && echo "DESKTOP-MARIA"; exit 0')):
    with open(os.path.join(WINBIN, name), "w") as f:
        f.write("#!/bin/bash\n" + body + "\n")
    os.chmod(os.path.join(WINBIN, name), 0o755)
url = "http://127.0.0.1:8123/welcome.html?t=abc&x=1"
reset(ALTA_PLATFORM_WSL="")
os.environ.pop("ALTA_PLATFORM_WSL")
os.environ["WSL_DISTRO_NAME"] = "Ubuntu-24.04"
detected = P.is_wsl()
os.environ.pop("WSL_DISTRO_NAME")
t("wsl: WSL_DISTRO_NAME detects WSL; ALTA_PLATFORM_WSL=0 forces plain Linux",
  detected and (os.environ.update(ALTA_PLATFORM_WSL="0") or not P.is_wsl()))
path0 = os.environ["PATH"]
reset(ALTA_PLATFORM_WSL="1", PATH=WINBIN + os.pathsep + path0)
ok_view = P.open_url(url)
c1 = calls()
reset(ALTA_PLATFORM_WSL="1", PATH=WINBIN + os.pathsep + path0, FAKE_WSLVIEW="3")
ok_explorer = P.open_url(url)
c2 = calls()
t("wsl: a URL opens in the Windows browser (wslview first; explorer.exe next, its exit 1 counts), headless or not",
  ok_view and c1 == ["wslview " + url] and ok_explorer and c2 == ["wslview " + url, "explorer.exe " + url], (c1, c2))
os.remove(os.path.join(WINBIN, "wslview"))
os.remove(os.path.join(WINBIN, "explorer.exe"))
reset(ALTA_PLATFORM_WSL="1", PATH=WINBIN + os.pathsep + path0)
ok_ps = P.open_url(url)
c3 = calls()
t("wsl: without wslview or explorer.exe, PowerShell Start-Process gets the URL through the environment (never argv)",
  ok_ps and len(c3) == 2 and url not in c3[0] and "Start-Process -FilePath $env:ALTA_OPEN_TARGET" in c3[0]
  and c3[1] == f"powershell.exe target={url} wslenv=ALTA_OPEN_TARGET", c3)
reset(ALTA_PLATFORM_WSL="1", PATH=WINBIN + os.pathsep + path0, WSL_DISTRO_NAME="Ubuntu-24.04")
ok_term = P.open_in_terminal("/home/maria/x.sh")
c4 = calls()
t("wsl: a terminal window is a new Windows console running the script in this distribution",
  ok_term and any("Start-Process wsl.exe" in x for x in c4)
  and c4[-1] == "powershell.exe target=/home/maria/x.sh wslenv=ALTA_OPEN_TARGET:WSL_DISTRO_NAME", c4)
reset(ALTA_PLATFORM_WSL="1", PATH=WINBIN + os.pathsep + path0)
renamed = P.set_computer_name("Maria box", "maria-box")
t("wsl: name is Windows' (no hostnamectl set-hostname), sleep is Windows' (no systemctl mask), both reported ok",
  P.computer_name() == "DESKTOP-MARIA" and renamed is False and P.power_server_ok() and P.power_set_server()
  and "Windows" in P.power_describe() and P.power_settings() == {}
  and not any("set-hostname" in x or "systemctl" in x for x in calls()), calls())
reset(ALTA_PLATFORM_WSL="1", ALTA_PLATFORM_SYSTEMD_DIR=os.path.join(TMP, "no-systemd"))
why = P.supported()
os.makedirs(os.path.join(TMP, "systemd"))
os.environ["ALTA_PLATFORM_SYSTEMD_DIR"] = os.path.join(TMP, "systemd")
t("wsl: without systemd, supported() says how to turn it on (install.ps1 or /etc/wsl.conf); with it, supported",
  why and "systemd=true" in why and "install.ps1" in why and P.supported() is None, why)
os.environ["PATH"] = path0
reset()

# --- everything above: never a macOS command
mac = open(CALLS + ".macos").read() if os.path.exists(CALLS + ".macos") else ""
t("no macOS command called (launchctl, pmset, scutil, security, plutil, brew, open, codesign, hdiutil)", mac == "", mac)

shutil.rmtree(TMP, ignore_errors=True)
print(f"platform linux: {passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
