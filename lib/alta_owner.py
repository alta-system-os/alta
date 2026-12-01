"""alta_owner: resolve the owner OS repo and the owner slug for Engine code (foundation step 4.2 readiness).

Engine code (alta-os-check, alta-backup, alta-lock, agent-viewer, depmap, ...) reads two kinds of files:
  - its own assets (backup/connectors, scripts it calls): relative to the code itself, `code_root(__file__)`;
  - the owner's content (MANIFEST.yaml, skills/, automations/, alta.lock, views, git history): `os_repo(...)`.
Before the Engine flip both are the same checkout. After it, the code lives in ~/alta_system/alta-system/engine
and the owner content stays in the owner's OS repo.

Resolution order, first hit wins:
  1. environment: ALTA_OS_REPO (path, ~ allowed), ALTA_OWNER (slug, ^[a-z0-9]+$)
  2. ~/.config/alta/system.toml top-level keys `os_repo` and `owner` (ALTA_SYSTEM_TOML overrides the path)
     (a file that exists but does not parse exits 2: never read as absent)
  3. fallback, today's behaviour (refused with exit 2 inside an Engine checkout, marker file .alta-engine): the checkout this code lives in; the owner is the prefix of that checkout's main
     working tree name (R-018: <owner>-<domain>), so a run from a linked worktree still finds the right owner.
Python 3.9 compatible (the system /usr/bin/python3 has no tomllib: a minimal top-level parser is used then).
"""
import os
import re
import subprocess

HOME = os.path.expanduser("~")
SLUG_RE = re.compile(r"^[a-z0-9]+$")
ENGINE_MARKER = ".alta-engine"   # file at the root of an Alta Engine checkout (never in an OS repo)


def code_root(file, depth=None):
    """Root of the checkout that holds `file`. Default: the nearest parent holding lib/alta_owner.py (views/x: 2 levels,
    agents/<id>/x, scripts/<purpose>/x, tools/<module>/x: 3 levels). An explicit `depth` counts levels instead."""
    p = os.path.realpath(file)
    if depth is not None:
        for _ in range(depth):
            p = os.path.dirname(p)
        return p
    d = os.path.dirname(p)
    while d != os.path.dirname(d):
        if os.path.isfile(os.path.join(d, "lib", "alta_owner.py")):
            return d
        d = os.path.dirname(d)
    return os.path.dirname(os.path.dirname(p))


class SystemTomlError(SystemExit):
    """Malformed or unreadable machine config: an explicit error (exit 2), never treated as absent."""


def _fail_toml(p, why):
    import sys
    print(f"FAIL machine config {p} is malformed: {why}. Fix it (template: templates/system.toml.example) or move it "
          "away; it is never ignored, because a silent fallback would read the wrong owner repo", file=sys.stderr)
    raise SystemTomlError(2)


_TOP_VALUE = re.compile(r'^\s*([A-Za-z_][A-Za-z0-9_-]*)\s*=\s*(?:"([^"\\]*)"|(-?[0-9]+)|(true|false)|(\[.*))\s*(?:#.*)?$')
_TABLE = re.compile(r'^\s*\[\[?[A-Za-z0-9_."-]+\]\]?\s*(?:#.*)?$')


def _parse_top_level(p):
    """Python 3.9 fallback: top-level `key = "str" | int | true/false | [array]` lines, strict. Raises ValueError."""
    d, in_array = {}, False
    with open(p, encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            s = line.strip()
            if in_array:
                in_array = "]" not in s.split("#", 1)[0]
                continue
            if not s or s.startswith("#"):
                continue
            if s.startswith("["):
                if not _TABLE.match(s):
                    raise ValueError(f"line {n}: bad table header {s[:60]!r}")
                break  # top-level keys only
            m = _TOP_VALUE.match(line)
            if not m:
                raise ValueError(f"line {n}: not a top-level key = value line: {s[:60]!r}")
            k, sv, iv, bv, av = m.groups()
            if k in d:
                raise ValueError(f"line {n}: duplicate key {k}")
            if av is not None:
                in_array = "]" not in av.split("#", 1)[0]
                d[k] = av  # arrays are kept raw: no caller reads them through this parser
            else:
                d[k] = sv if sv is not None else int(iv) if iv is not None else bv == "true"
    if in_array:
        raise ValueError("unterminated array")
    return d


def system_toml():
    """Top-level keys of the machine config. {} only when the file does not exist.

    A file that exists but cannot be read or parsed, or whose `owner` / `os_repo` is not a string, exits 2 with a
    FAIL line (SystemTomlError): a malformed config is an error, never "absent" (Architect review 2026-11-25)."""
    p = os.environ.get("ALTA_SYSTEM_TOML") or os.path.join(HOME, ".config", "alta", "system.toml")
    if not os.path.exists(p):
        return {}
    if not os.path.isfile(p):
        _fail_toml(p, "not a regular file")
    try:
        try:
            import tomllib  # Python >= 3.11
        except ImportError:
            d = _parse_top_level(p)
        else:
            with open(p, "rb") as f:
                d = tomllib.load(f)
    except (OSError, UnicodeDecodeError) as e:
        _fail_toml(p, f"unreadable ({e.__class__.__name__}: {e})")
    except Exception as e:  # tomllib.TOMLDecodeError, ValueError from the fallback parser
        _fail_toml(p, str(e))
    for k in ("owner", "os_repo"):
        if k in d and not isinstance(d[k], str):
            _fail_toml(p, f"{k} must be a string, found {type(d[k]).__name__}")
    return d


def _source(env_key, toml_key):
    v = os.environ.get(env_key)
    if v:
        return v, "env " + env_key
    v = system_toml().get(toml_key)
    if isinstance(v, str) and v:
        return v, "system.toml " + toml_key
    return None, "fallback"


def os_repo(root):
    """Owner OS repo. `root` is the fallback (code_root of the caller). Exits on a configured path that is not a dir."""
    v, src = _source("ALTA_OS_REPO", "os_repo")
    if not v:
        if os.path.exists(os.path.join(root, ENGINE_MARKER)):
            # An Engine checkout holds no owner content: never fall back to it (it would read the Engine's own files
            # as if they were the owner's MANIFEST, alta.lock, skills ...).
            import sys
            print(f"FAIL no owner OS repo: {root} is an Alta Engine checkout ({ENGINE_MARKER}); "
                  "set ALTA_OS_REPO or os_repo in ~/.config/alta/system.toml", file=sys.stderr)
            raise SystemExit(2)
        return root
    p = os.path.realpath(os.path.expanduser(v))
    if not os.path.isdir(p):
        raise SystemExit(f"FAIL owner OS repo {p} (from ALTA_OS_REPO or system.toml os_repo) is not a directory")
    if src.startswith("system.toml"):
        # A linked worktree of the configured repo checks its own content, not the main checkout's (card fae04438:
        # alta-os-check and the pre-commit hook in a build worktree read main's MANIFEST and said 0 FAIL on a broken
        # branch). The env var still wins: ALTA_OS_REPO is an explicit choice.
        r = os.path.realpath(root)
        if r != p and os.path.isdir(os.path.join(r, ".git")) is False and os.path.realpath(live_repo(r)) == p:
            return r
    return p


def records_path(repo, *parts):
    """A path in the Architect's owner records: <core>/agents/architect/records/<parts> (R-059), or architect/<parts> in
    an OS repo checkout that has no records folder yet. owner.md (the owner addendum) moved into the agents' addenda:
    records_path(repo, "owner.md") gives agents/architect/addenda/charter-addendum.md there."""
    rec = os.path.join(repo, "agents", "architect", "records")
    if os.path.isdir(rec):
        if parts == ("owner.md",):
            return os.path.join(repo, "agents", "architect", "addenda", "charter-addendum.md")
        return os.path.join(rec, *parts)
    return os.path.join(repo, "architect", *parts)


def live_repo(repo):
    """Main working tree of `repo` (itself unless `repo` is a linked worktree).

    `repo` must be the top of its own checkout: a plain folder inside another repo (a temp fixture under a workspace
    repo, since the OpenClaw runtime sets TMP to <workspace>/.openclaw/tmp) is itself, never that enclosing repo."""
    try:
        out = subprocess.run(["git", "-C", repo, "rev-parse", "--path-format=absolute", "--show-toplevel",
                              "--git-common-dir"], capture_output=True, text=True, timeout=5).stdout.split("\n")
        top, common = (out + ["", ""])[0].strip(), (out + ["", ""])[1].strip()
        if top and os.path.realpath(top) == os.path.realpath(repo) and common.endswith("/.git"):
            return os.path.dirname(common)
    except Exception:
        pass
    return repo


def owner(repo):
    """Owner slug. `repo` is the resolved OS repo; the fallback derives the slug from its main working tree name."""
    v, src = _source("ALTA_OWNER", "owner")
    if not v:
        v = os.path.basename(live_repo(repo)).split("-")[0]
    if not SLUG_RE.match(v or ""):
        raise SystemExit(f"FAIL owner slug {v!r} ({src}) does not match ^[a-z0-9]+$")
    return v


# Task board ids (plan architect/plans/2026-11-24-task-board.md section 2.1, card d2a86235). Two Cards boards: the
# agents' board and the owner's own board. The ids recorded in lifecycle.json task_board.boards {agents, owner} win
# (alta-bootstrap M2 writes them); otherwise the agents' board is Workboard's `default` (every card created without a
# board id lands there) and the owner's board id is the owner slug. Engine code never writes an owner value literally.
AGENTS_BOARD_DEFAULT = "default"


def lifecycle_path():
    return os.environ.get("ALTA_LIFECYCLE_CONFIG") or os.path.join(HOME, ".config", "alta", "lifecycle.json")


def task_boards(slug, cfg=None):
    """{"agents": <board id>, "owner": <board id>, "owner_label": "owner:<slug>", "wait_label": "wait:<slug>"}.
    `slug` is the owner slug (owner(repo)); `cfg` the parsed lifecycle.json (read from lifecycle_path() when None;
    a missing file gives the defaults, a file that does not parse raises ValueError: never read as absent)."""
    if not SLUG_RE.match(slug or ""):
        raise ValueError(f"owner slug {slug!r} does not match ^[a-z0-9]+$")
    if cfg is None:
        p = lifecycle_path()
        cfg = {}
        if os.path.exists(p):
            import json
            with open(p, encoding="utf-8") as f:
                cfg = json.load(f) or {}
    rec = ((cfg.get("task_board") or {}).get("boards") or {}) if isinstance(cfg, dict) else {}
    return {"agents": str(rec.get("agents") or AGENTS_BOARD_DEFAULT), "owner": str(rec.get("owner") or slug),
            "owner_label": f"owner:{slug}", "wait_label": f"wait:{slug}"}


def card_board(card):
    """Board id of a Workboard card. `workboard list --json` carries it in metadata.automation.boardId (absent on
    cards created without one = `default`); the tool shape has a top-level boardId."""
    if not isinstance(card, dict):
        return AGENTS_BOARD_DEFAULT
    auto = (card.get("metadata") or {}).get("automation") or {}
    return str(auto.get("boardId") or card.get("boardId") or AGENTS_BOARD_DEFAULT)


# Folder layout (R-038 point 13, plan architect/plans/2026-11-25-folder-layout.md): every executable file one level
# below agents/, scripts/, tools/, and directly in views/, is a command linked as ~/.local/bin/<basename>.
# Optional workflows are not in this repo: they live in alta-system/workflows and each one links its own commands
# with its scripts/install.sh (R-058 amendment 2026-11-29, that repo's INTERFACE.md).
LINKED_DIRS = ("agents", "scripts", "tools")   # agents/<id>/<file>, scripts/<folder>/<file>, tools/<module>/<file>
VIEW_DIR = "views"                              # views/<file>
# Engine folders under scripts/ (purpose); every other scripts/<folder>/ is an owner module (scripts/<module>/).
ENGINE_SCRIPT_DIRS = ("install", "run", "checks", "sync", "backup", "collect", "brain")


def linked_rel(rel, repo):
    """True when repo-relative `rel` is an executable file linked as ~/.local/bin/<basename>: `agents/<id>/<file>`,
    `scripts/<folder>/<file>`, `tools/<module>/<file>` or `views/<file>`. Non-executable files (module.toml, a
    selftest run by path, a helper package such as tools/<module>/<pkg>/*.py) are not linked."""
    parts = rel.split("/")
    if (parts[0] in LINKED_DIRS and len(parts) == 3) or (parts[0] == VIEW_DIR and len(parts) == 2):
        p = os.path.join(repo, rel)
        return os.path.isfile(p) and os.access(p, os.X_OK)
    return False


def is_engine_rel(rel):
    """True when repo-relative `rel` sits in an Engine folder: agents/, lib/, views/ or scripts/<purpose>/."""
    parts = rel.split("/")
    return parts[0] in ("agents", "lib", VIEW_DIR) or (parts[0] == "scripts" and len(parts) > 2
                                                        and parts[1] in ENGINE_SCRIPT_DIRS)


def linked_files(repo):
    """Repo-relative paths of every linked script (see linked_rel), sorted. The Engine link pass (alta-engine-link,
    alta-bootstrap S4) links exactly these; a workflow of alta-system/workflows links its own commands."""
    import glob
    out = []
    pats = [os.path.join(repo, d, "*", "*") for d in LINKED_DIRS] + [os.path.join(repo, VIEW_DIR, "*")]
    for pat in pats:
        for p in glob.glob(pat):
            rel = os.path.relpath(p, repo)
            if linked_rel(rel, repo):
                out.append(rel)
    return sorted(out)


def describe(root):
    """One line for --help/--debug output: where each value came from."""
    r = os_repo(root)
    return f"os_repo={r} ({_source('ALTA_OS_REPO', 'os_repo')[1]}) owner={owner(r)} ({_source('ALTA_OWNER', 'owner')[1]})"


if __name__ == "__main__":
    import sys
    root = os.path.realpath(sys.argv[1]) if len(sys.argv) > 1 else code_root(__file__, 2)
    r = os_repo(root)
    print(f"os_repo\t{r}\nowner\t{owner(r)}")
