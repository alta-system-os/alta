"""alta_git_host: host-neutral git hosting helper (R-035, GitLab proposal 2026-11-25 section 6.2 step 1).

One place answers "which host", "clone URL", "repo exists", "repo visibility" and "which repo does this remote URL
point to", so no script hardcodes github.com, `gh` or `glab`.

Host selection, first hit wins:
  1. ALTA_GIT_HOST (environment, tests and one-off overrides)
  2. ~/.config/alta/system.toml top-level `git_host` (the key alta-bootstrap writes; ALTA_SYSTEM_TOML overrides the path)
  3. gitlab.com
Allowed hosts = system.toml `allowed_git_hosts` plus the selected host. A URL on any other host is refused (exit 2 for
queries, "no match" for `slug` / `match`), so a look-alike host never passes.
Backend per host: github.com -> GitHub CLI `gh`; any other host -> GitLab CLI `glab` (gitlab.com or self-hosted,
GITLAB_HOST set for each call). Repo arguments are either a path on the selected host (`alta-system/tools/library`)
or a full remote URL, whose own host then picks the backend (a repo still on GitHub keeps working).
Logical prefix (proposal 6.5): `alta:<path>` is a remote mapped by git config `url."https://<host>/".insteadOf alta:`;
it always means the selected host. `alias-config` prints that git config line, it never writes it.

CLI (scripts/install/alta-git-host):
  host                      selected host and backend, tab separated
  hosts                     allowed hosts, one per line
  clone-url REPO [--ssh|--logical]   https://<host>/<path>.git (default), git@<host>:<path>.git, or alta:<path>.git
  slug URL                  repo path of a remote URL on an allowed host (exit 1 when it is not one)
  match URL PATH            exit 0 when URL is PATH on an allowed host, else 1 (used by the R-019 push guard)
  exists REPO               exit 0 exists, 1 missing, 2 cannot tell (no CLI, auth, network, host not allowed)
  visibility REPO           prints public | internal | private; exit 2 when it cannot tell
  clone REPO DIR            clone through the backend CLI (its stored credentials); the only command that writes
  alias-config              the `git config --global url...insteadOf alta:` line for the selected host
Read-only except `clone`. Never prints a token: the CLIs hold them. Python 3.9 compatible (stdlib only).
"""
import json
import os
import re
import subprocess
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import alta_owner  # noqa: E402

DEFAULT_HOST = "gitlab.com"
GITHUB_HOSTS = ("github.com",)
LOGICAL_PREFIX = "alta:"
HOST_RE = re.compile(r"^[a-z0-9]([a-z0-9.-]*[a-z0-9])?(:[0-9]+)?$")
PATH_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]*(/[A-Za-z0-9_][A-Za-z0-9_.-]*)+$")   # group[/subgroup...]/repo
URL_RES = (
    re.compile(r"^https://(?P<host>[^/@:]+(:[0-9]+)?)/(?P<path>.+)$"),
    re.compile(r"^ssh://git@(?P<host>[^/@:]+)(:[0-9]+)?/(?P<path>.+)$"),
    re.compile(r"^git@(?P<host>[^/@:]+):(?P<path>.+)$"),
)


class HostError(Exception):
    """Cannot tell (exit 2): host not allowed, CLI missing, auth or network failure."""


def _toml():
    return alta_owner.system_toml()


def selected_host():
    h = os.environ.get("ALTA_GIT_HOST") or _toml().get("git_host") or DEFAULT_HOST
    if not isinstance(h, str) or not HOST_RE.match(h.lower()):
        raise HostError(f"git_host {h!r} is not a host name")
    return h.lower()


def allowed_hosts():
    raw = _toml().get("allowed_git_hosts")
    if isinstance(raw, list):
        hosts = [str(x) for x in raw]
    elif isinstance(raw, str):          # Python 3.9 fallback parser keeps arrays raw
        hosts = re.findall(r'"([^"]+)"', raw)
    else:
        hosts = []
    out = []
    for h in hosts + [selected_host()]:
        h = h.lower()
        if HOST_RE.match(h) and h not in out:
            out.append(h)
    return out


def backend(host):
    return "github" if host in GITHUB_HOSTS else "gitlab"


def parse_url(url):
    """(host, path) of a remote URL or alta: logical remote; None when it is not one. Host not checked here."""
    url = (url or "").strip()
    if url.startswith(LOGICAL_PREFIX):
        host, path = selected_host(), url[len(LOGICAL_PREFIX):]
    else:
        for rx in URL_RES:
            m = rx.match(url)
            if m:
                host, path = m.group("host").lower(), m.group("path")
                break
        else:
            return None
    path = re.sub(r"(\.git)?/?$", "", path, count=1)
    return (host, path) if PATH_RE.match(path) else None


def slug(url):
    """Repo path of `url` when it points to an allowed host, else None."""
    p = parse_url(url)
    return p[1] if p and p[0] in allowed_hosts() else None


def resolve(repo):
    """(host, path) for a repo path or URL; HostError when the host is not allowed or the argument is malformed."""
    if PATH_RE.match(repo or "") and "://" not in repo and not repo.startswith(("git@", LOGICAL_PREFIX)):
        return selected_host(), repo
    p = parse_url(repo)
    if not p:
        raise HostError(f"not a repo path or remote URL: {repo!r}")
    if p[0] not in allowed_hosts():
        raise HostError(f"host {p[0]} is not in allowed_git_hosts ({', '.join(allowed_hosts())})")
    return p


def clone_url(repo, style="https"):
    host, path = resolve(repo)
    if style == "ssh":
        return f"git@{host}:{path}.git"
    if style == "logical":
        if host != selected_host():
            raise HostError(f"alta: always maps to {selected_host()}, not {host}")
        return f"{LOGICAL_PREFIX}{path}.git"
    return f"https://{host}/{path}.git"


def _run(cmd, host, timeout=30):
    env = dict(os.environ)
    if backend(host) == "gitlab":
        env["GITLAB_HOST"] = host
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)
    except FileNotFoundError:
        raise HostError(f"{cmd[0]} not installed")
    except subprocess.TimeoutExpired:
        raise HostError(f"{cmd[0]} timed out")
    return p.returncode, p.stdout, p.stderr


_MISSING = re.compile(r"404|not found|could not resolve to a repository", re.I)


def _project(repo):
    """(host, json or None when missing). HostError when it cannot tell."""
    host, path = resolve(repo)
    if backend(host) == "github":
        rc, out, err = _run(["gh", "repo", "view", f"{host}/{path}", "--json", "name,visibility"], host)
    else:
        rc, out, err = _run(["glab", "api", "projects/" + urllib.parse.quote(path, safe="")], host)
    if rc != 0:
        if _MISSING.search(err + out):
            return host, None
        raise HostError(f"{'gh' if backend(host) == 'github' else 'glab'} failed on {host}/{path} (exit {rc})")
    try:
        return host, json.loads(out)
    except ValueError:
        raise HostError(f"unreadable answer for {host}/{path}")


def exists(repo):
    return _project(repo)[1] is not None


def visibility(repo):
    host, d = _project(repo)
    if d is None:
        raise HostError(f"repo {repo} not found")
    v = str(d.get("visibility") or "").lower()
    if v not in ("public", "internal", "private"):
        raise HostError(f"unknown visibility {v!r}")
    return v


def clone(repo, dest):
    host, path = resolve(repo)
    cmd = ["gh", "repo", "clone", f"{host}/{path}", dest] if backend(host) == "github" \
        else ["glab", "repo", "clone", path, dest]
    rc, out, err = _run(cmd, host, timeout=600)
    if rc != 0:
        raise HostError(f"clone of {host}/{path} failed (exit {rc})")


def alias_config():
    return f'git config --global url."https://{selected_host()}/".insteadOf "{LOGICAL_PREFIX}"'


USAGE = __doc__.split("CLI (scripts/install/alta-git-host):\n", 1)[1].split("Read-only except", 1)[0]


def main(argv):
    if not argv or argv[0] in ("-h", "--help", "help"):
        print("usage: alta-git-host COMMAND ...\n" + USAGE.rstrip())
        return 0 if argv else 2
    cmd, args = argv[0], argv[1:]
    try:
        if cmd == "host" and not args:
            h = selected_host()
            print(f"{h}\t{backend(h)}")
        elif cmd == "hosts" and not args:
            print("\n".join(allowed_hosts()))
        elif cmd == "clone-url" and len(args) in (1, 2):
            style = {None: "https", "--ssh": "ssh", "--logical": "logical"}.get(args[1] if len(args) == 2 else None)
            if not style:
                raise HostError(f"unknown option {args[1]}")
            print(clone_url(args[0], style))
        elif cmd == "slug" and len(args) == 1:
            s = slug(args[0])
            if not s:
                return 1
            print(s)
        elif cmd == "match" and len(args) == 2:
            return 0 if slug(args[0]) == args[1] else 1
        elif cmd == "exists" and len(args) == 1:
            return 0 if exists(args[0]) else 1
        elif cmd == "visibility" and len(args) == 1:
            print(visibility(args[0]))
        elif cmd == "clone" and len(args) == 2:
            clone(args[0], args[1])
        elif cmd == "alias-config" and not args:
            print(alias_config())
        else:
            print(f"alta-git-host: bad command or arguments: {' '.join(argv)} (see --help)", file=sys.stderr)
            return 2
    except HostError as e:
        print(f"alta-git-host: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
