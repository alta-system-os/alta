#!/usr/bin/env -S /usr/bin/python3 -I
"""rm-send.py: upload ONE document to an allowlisted folder of the owner's reMarkable (through the cloud, rmapi).

Usage:
  rm-send.py send <file> [--to <alias>] [--dry-run] [--requester <who>]
  rm-send.py check [--if-configured]
  rm-send.py selftest
  rm-send.py --help

send       Upload one file (PDF or EPUB; no folders, no batches) to the folder <alias> (default: the config's
           `default`). --to also accepts a folder path, but only if it is a value of the allowlist. Anything
           else = FAIL. The document name on the tablet is the file name without its extension; if a document
           or folder with that name already exists in the target folder, the send is refused (never overwritten,
           `--force` is never passed to rmapi). The target folder must already exist; it is never created.
           --dry-run does every check, including the read-only `rmapi ls` of the target folder, but uploads nothing.
           --requester (or env RM_SEND_REQUESTER) is written to the ledger; default "unspecified".
check      Read-only: config present, mode 600, owned by the user, allowlist non-empty and well-formed, default
           alias on it, rmapi present. Uploads nothing and makes no cloud call.
           With --if-configured, a missing config is a WARN (exit 0) instead of a FAIL.
selftest   Offline tests in a temp dir against a fake rmapi (the real rmapi and the real tablet are never used):
           allowlist refusal, no-overwrite refusal, missing folder, format and size checks, dry-run, ledger line,
           upload through the fake rmapi, environment ignored.

Markers: every result line starts with OK, WARN or FAIL. Exit 0 = OK/WARN, 1 = FAIL, 2 = usage error.
Contract: the `deliver` connector family (same verbs, markers, exit codes and ledger fields as the kindle module's sender, the reference).

Config: ~/.config/remarkable/config.json (fixed path, no env override), mode 600, instance data (never in a repo):
  {"folders": {"<alias>": "/<Folder>[/<Sub>]"}, "default": "<alias>", "max_bytes": 104857600}
  Folder paths are absolute cloud paths ("/Inbox"); "..", "." and empty components are refused. Optional "data_dir" (backups and redraws of the
  other rm-* scripts; $RM_DATA_DIR wins).
rmapi: the config's optional "rmapi" key (absolute path), else the first `rmapi` on PATH, else <home>/.local/bin/rmapi
       (no RMAPI env override).
Ledger: ~/.local/share/remarkable/sent.jsonl (fixed path, no env override), one JSON line per attempt:
  date, file (name only), sha256, size, alias, drm, requester, result (sent | dry-run | refused:<why> | error:<why>).

DRM: drm is read from a sibling source.json ("drm" key) when present, else an EPUB whose META-INF/encryption.xml
encrypts more than fonts (or that carries META-INF/rights.xml) counts as DRM. A DRM file is uploaded anyway with
a WARN (it will most likely not open on the tablet); it is never decrypted or converted.
Python 3.9 compatible, standard library only. Does not touch the watcher state files (~/.local/share/rm-watch/)."""
import contextlib, datetime, hashlib, io, json, os, re, shutil, stat, subprocess, sys, tempfile, zipfile

HOME = os.path.expanduser("~")
DEFAULT_CONFIG = os.path.join(HOME, ".config/remarkable/config.json")
DEFAULT_LEDGER = os.path.join(HOME, ".local/share/remarkable/sent.jsonl")
DEFAULT_RMAPI = None                         # resolved per run: config "rmapi", else PATH (see find_rmapi)
DEFAULT_MAX_BYTES = 100 * 1024 * 1024        # reMarkable cloud upload limit, about 100 MB (not verified)
SUPPORTED_EXTS = (".pdf", ".epub")           # what `rmapi put` uploads as a document
FONT_OBFUSCATION = ("http://www.idpf.org/2008/embedding", "http://ns.adobe.com/pdf/enc#RC")
ALIAS_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
LS_TIMEOUT, PUT_TIMEOUT = 120, 300


class Fail(Exception):
    """A refusal or error: printed as one FAIL line, recorded in the ledger when a file is involved."""

    def __init__(self, msg, kind="refused"):
        Exception.__init__(self, msg)
        self.kind = kind


def out(marker, msg):
    print(f"{marker} {msg}", flush=True)


def human(n):
    return f"{n / 1048576:.1f} MB" if n >= 1048576 else f"{n / 1024:.0f} KB"


# ---------------------------------------------------------------- config

def valid_folder(p):
    if not isinstance(p, str) or not p.startswith("/") or p != p.strip() or "\n" in p or "\t" in p:
        return False
    if p == "/":
        return True
    parts = p[1:].split("/")
    return all(part and part not in (".", "..") for part in parts)


def load_config(path):
    """Load and validate the config. Raises Fail. Mode must be 600 and the file owned by the user."""
    if not os.path.isfile(path):
        raise Fail(f"config missing: {path} (see config/config.json.example)", "error")
    st = os.stat(path)
    if stat.S_IMODE(st.st_mode) != 0o600:
        raise Fail(f"config mode is {oct(stat.S_IMODE(st.st_mode))[2:]}, must be 600: chmod 600 {path}", "error")
    if st.st_uid != os.getuid():
        raise Fail("config is not owned by the current user", "error")
    try:
        with open(path, encoding="utf-8") as f:
            cfg = json.load(f)
    except (OSError, ValueError) as e:
        raise Fail(f"config does not parse: {e.__class__.__name__}", "error")
    if not isinstance(cfg, dict):
        raise Fail("config is not a JSON object", "error")
    folders = cfg.get("folders")
    if not isinstance(folders, dict) or not folders:
        raise Fail("allowlist `folders` is empty", "error")
    for alias, folder in folders.items():
        if not ALIAS_RE.match(alias):
            raise Fail(f"allowlist alias `{alias}` is not a plain name", "error")
        if not valid_folder(folder):
            raise Fail(f"allowlist entry `{alias}` is not an absolute folder path like /Inbox", "error")
    if cfg.get("default") is not None and cfg.get("default") not in folders:
        raise Fail("`default` is not an alias of the allowlist", "error")
    return cfg


def resolve_rmapi(cfg):
    """rmapi binary: the config's "rmapi" key (absolute path), else the first rmapi on PATH, else rmapi in the XDG
    user bin dir (<home>/.local/bin, where rmapi's install puts it; launchd/cron PATHs miss it). No RMAPI override."""
    p = cfg.get("rmapi")
    if isinstance(p, str) and p:
        return os.path.expanduser(p)
    xdg = os.path.join(HOME, ".local", "bin", "rmapi")
    return shutil.which("rmapi") or (xdg if os.access(xdg, os.X_OK) else "rmapi")


def resolve_folder(cfg, to):
    """Return (alias, folder). Only allowlist values are accepted; the allowlist is the one guard."""
    folders = cfg["folders"]
    if to is None:
        to = cfg.get("default")
        if to is None:
            if len(folders) == 1:
                to = next(iter(folders))
            else:
                raise Fail("no --to given and no `default` alias in the config")
    if to in folders:
        return to, folders[to]
    for alias, folder in folders.items():
        if to.rstrip("/") == folder.rstrip("/") and to.startswith("/"):
            return alias, folder
    raise Fail("folder is not on the allowlist (aliases: " + ", ".join(sorted(folders)) + ")")


# ---------------------------------------------------------------- file checks

def detect_drm(path):
    """True/False, and where the answer came from."""
    src = os.path.join(os.path.dirname(os.path.abspath(path)), "source.json")
    if os.path.isfile(src):
        try:
            with open(src, encoding="utf-8") as f:
                meta = json.load(f)
            if isinstance(meta, dict) and isinstance(meta.get("drm"), bool):
                return meta["drm"], "source.json"
        except (OSError, ValueError):
            pass
    if os.path.splitext(path)[1].lower() == ".epub":
        try:
            with zipfile.ZipFile(path) as z:
                names = set(z.namelist())
                if "META-INF/rights.xml" in names:
                    return True, "EPUB rights.xml"
                if "META-INF/encryption.xml" in names:
                    xml = z.read("META-INF/encryption.xml").decode("utf-8", "replace")
                    algs = re.findall(r"Algorithm=\"([^\"]+)\"", xml)
                    methods = [a for a in algs if "xmldsig" not in a]
                    if not methods or any(a not in FONT_OBFUSCATION for a in methods):
                        return True, "EPUB encryption.xml"
                    return False, "EPUB font obfuscation only"
        except (zipfile.BadZipFile, OSError, KeyError):
            return False, "EPUB unreadable as zip"
    return False, "no DRM marker"


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_ledger(entry, p):
    os.makedirs(os.path.dirname(p), mode=0o700, exist_ok=True)
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n")


# ---------------------------------------------------------------- rmapi (same ls/put/stat calls as the new-notebook script of this module)

def rmapi_run(rmapi, args, timeout):
    try:
        return subprocess.run([rmapi] + list(args), capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise Fail(f"rmapi {args[0]} timed out after {timeout}s", "error")
    except OSError as e:
        raise Fail(f"rmapi could not run: {e.__class__.__name__}", "error")


def folder_entries(rmapi, folder):
    """Names in the folder (documents and sub-folders), from `rmapi ls <folder>` lines like "[f]\\tName"."""
    p = rmapi_run(rmapi, ["ls", folder], LS_TIMEOUT)
    if p.returncode != 0:
        err = (p.stderr or p.stdout).strip()[:200]
        # rmapi v0.0.35 prints "no matches for '<name>'" for a missing path (checked 2026-11-25)
        if any(k in err.lower() for k in ("no matches for", "directory doesn't exist", "not found", "no such")):
            raise Fail(f"target folder {folder} does not exist on the tablet (it is never created)")
        raise Fail(f"rmapi ls failed: {err}", "error")
    names = set()
    for line in p.stdout.splitlines():
        if "\t" in line:
            names.add(line.split("\t", 1)[1].strip())
    return names


def doc_path(folder, name):
    return (folder.rstrip("/") or "") + "/" + name


# ---------------------------------------------------------------- commands

def cmd_send(args, config=None, ledger=None, rmapi=None):
    # Real runs always use the fixed paths; only the selftest passes temp paths (never via the environment).
    config, ledger, rmapi = config or DEFAULT_CONFIG, ledger or DEFAULT_LEDGER, rmapi or DEFAULT_RMAPI
    if not args or args[0].startswith("-"):
        out("FAIL", "usage: rm-send.py send <file> [--to <alias>] [--dry-run] [--requester <who>]")
        return 2
    path, rest = args[0], args[1:]
    to, dry, requester = None, False, os.environ.get("RM_SEND_REQUESTER") or "unspecified"
    i = 0
    while i < len(rest):
        a = rest[i]
        if a == "--dry-run":
            dry = True
        elif a in ("--to", "--requester") and i + 1 < len(rest):
            if a == "--to":
                to = rest[i + 1]
            else:
                requester = rest[i + 1]
            i += 1
        else:
            out("FAIL", f"unknown or incomplete argument `{a}` (one file per call)")
            return 2
        i += 1

    entry = {"date": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
             "file": os.path.basename(path), "sha256": None, "size": None,
             "alias": ("<path>" if to and to.startswith("/") else to),   # the ledger holds aliases only
             "drm": None, "requester": requester, "result": None}
    try:
        if os.path.isdir(path):
            raise Fail("a folder was given: one file per call")
        if not os.path.isfile(path):
            raise Fail(f"file not found: {os.path.basename(path)}", "error")
        cfg = load_config(config)
        alias, folder = resolve_folder(cfg, to)
        entry["alias"] = alias
        size = os.path.getsize(path)
        entry["size"], entry["sha256"] = size, sha256(path)
        drm, why = detect_drm(path)
        entry["drm"] = drm
        ext = os.path.splitext(path)[1].lower()
        if ext not in SUPPORTED_EXTS:
            raise Fail(f"format {ext or '(none)'} cannot be uploaded as a reMarkable document (PDF or EPUB only)")
        cap = DEFAULT_MAX_BYTES
        if isinstance(cfg.get("max_bytes"), int) and 0 < cfg["max_bytes"] < cap:
            cap = cfg["max_bytes"]
        if size > cap:
            raise Fail(f"file is {human(size)}, above the {human(cap)} upload cap")
        if size == 0:
            raise Fail("file is empty")
        name = os.path.splitext(os.path.basename(path))[0]
        if not name.strip():
            raise Fail("file name without extension is empty")
        if drm:
            out("WARN", f"file is DRM-protected and may be unreadable on the device ({why})")
        rmapi = rmapi or resolve_rmapi(cfg)
        if not os.access(rmapi, os.X_OK):
            raise Fail(f"rmapi not found or not executable at {rmapi} (set \"rmapi\" in {config} or put rmapi on PATH)", "error")
        if name in folder_entries(rmapi, folder):        # R-006: never overwrite
            raise Fail(f"a document named `{name}` already exists in {alias}; not overwritten (rename the file)")
        if dry:
            entry["result"] = "dry-run"
            write_ledger(entry, ledger)
            out("OK", f"dry-run: would upload {entry['file']} ({human(size)}) to {alias} as `{name}`")
            return 0
        p = rmapi_run(rmapi, ["put", path, folder], PUT_TIMEOUT)    # never --force
        if p.returncode != 0:
            raise Fail(f"rmapi put failed: {(p.stderr or p.stdout).strip()[:200]}", "error")
        entry["result"] = "sent"
        write_ledger(entry, ledger)
        st = rmapi_run(rmapi, ["stat", doc_path(folder, name)], LS_TIMEOUT)
        verified = False
        if st.returncode == 0:
            try:
                verified = bool(json.loads(st.stdout).get("ID"))
            except ValueError:
                pass
        if not verified:
            out("WARN", f"uploaded but `rmapi stat` did not confirm `{name}` in {alias}; check the tablet")
        out("OK", f"sent {entry['file']} ({human(size)}) to {alias} as `{name}`")
        return 0
    except Fail as e:
        entry["result"] = f"{e.kind}:{e}"
        try:
            write_ledger(entry, ledger)
        except OSError:
            pass
        out("FAIL", str(e))
        return 1


def cmd_check(args, config=None, ledger=None, rmapi=None):
    path, led, rm = config or DEFAULT_CONFIG, ledger or DEFAULT_LEDGER, rmapi or DEFAULT_RMAPI
    if "--if-configured" in args and not os.path.exists(path):
        out("WARN", f"not configured yet: {path} missing (uploads nothing until the owner sets it up)")
        return 0
    try:
        cfg = load_config(path)
    except Fail as e:
        out("FAIL", str(e))
        return 1
    out("OK", f"config {path} (mode 600)")
    out("OK", f"allowlist: {len(cfg['folders'])} folder(s), aliases " + ", ".join(sorted(cfg["folders"])))
    if cfg.get("default"):
        out("OK", f"default alias `{cfg['default']}` -> {cfg['folders'][cfg['default']]}")
    else:
        out("WARN", "no `default` alias: --to is required when the allowlist has several entries")
    rc = 0
    rm = rm or resolve_rmapi(cfg)
    if os.access(rm, os.X_OK):
        out("OK", f"rmapi {rm} (no cloud call made)")
    else:
        out("FAIL", f"rmapi not found or not executable at {rm}")
        rc = 1
    out("OK" if os.path.exists(led) else "WARN", f"ledger {led}" + ("" if os.path.exists(led) else " (created on first send)"))
    return rc


# ---------------------------------------------------------------- selftest

FAKE_RMAPI = r'''#!/usr/bin/python3 -I
# Fake rmapi for rm-send.py selftest. State: a JSON file next to this script. Never touches the network.
import json, os, sys
here = os.path.dirname(os.path.abspath(__file__))
state_p, log_p = os.path.join(here, "state.json"), os.path.join(here, "calls.log")
with open(log_p, "a") as f:
    f.write(json.dumps(sys.argv[1:]) + "\n")
state = json.load(open(state_p))
cmd, args = sys.argv[1], sys.argv[2:]
if cmd == "ls":
    folder = args[0]
    if folder not in state:
        sys.stderr.write("ERROR: main.go:86: Error:  no matches for '" + folder.rsplit("/", 1)[-1] + "'\n"); sys.exit(1)
    for n in state[folder]:
        print("[f]\t" + n)
elif cmd == "put":
    if "--force" in args or "--content-only" in args:
        sys.stderr.write("forced upload\n"); sys.exit(3)
    src, folder = args[0], args[1]
    name = os.path.splitext(os.path.basename(src))[0]
    if folder not in state:
        sys.stderr.write("directory doesn't exist\n"); sys.exit(1)
    if name in state[folder]:
        sys.stderr.write("entry already exists\n"); sys.exit(1)
    if state.get("_fail_put"):
        sys.stderr.write("simulated upload error\n"); sys.exit(1)
    state[folder].append(name)
    json.dump(state, open(state_p, "w"))
elif cmd == "stat":
    folder, name = args[0].rsplit("/", 1)
    folder = folder or "/"
    if name in state.get(folder, []):
        print(json.dumps({"ID": "fake-" + name, "VissibleName": name}))
    else:
        sys.stderr.write("entry doesn't exist\n"); sys.exit(1)
else:
    sys.exit(2)
'''


def cmd_selftest():
    results = []

    def t(name, cond):
        results.append(bool(cond))
        out("OK" if cond else "FAIL", f"selftest: {name}")

    def run(argv, rm=None):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            if argv[0] == "send":
                rc = cmd_send(argv[1:], config=cfgp, ledger=ledp, rmapi=rm or fake)
            else:
                rc = cmd_check(argv[1:], config=cfgp, ledger=ledp, rmapi=rm or fake)
        return rc, buf.getvalue()

    global DEFAULT_CONFIG, DEFAULT_LEDGER, DEFAULT_RMAPI
    envs = ("RM_SEND_CONFIG", "RM_SEND_LEDGER", "RM_SEND_RMAPI", "REMARKABLE_CONFIG", "RMAPI", "RM_SEND_REQUESTER")
    saved = {k: os.environ.get(k) for k in envs}
    saved_defaults = (DEFAULT_CONFIG, DEFAULT_LEDGER, DEFAULT_RMAPI)
    tmp = tempfile.mkdtemp(prefix="rm-send-selftest-")
    try:
        cfgp, ledp = os.path.join(tmp, "remarkable.json"), os.path.join(tmp, "ledger", "sent.jsonl")
        fakedir = os.path.join(tmp, "fake-rmapi")
        os.makedirs(fakedir)
        fake = os.path.join(fakedir, "rmapi")
        with open(fake, "w") as f:
            f.write(FAKE_RMAPI)
        os.chmod(fake, 0o700)
        statep, callp = os.path.join(fakedir, "state.json"), os.path.join(fakedir, "calls.log")

        def set_state(s):
            with open(statep, "w") as f:
                json.dump(s, f)

        def state():
            with open(statep) as f:
                return json.load(f)

        def calls():
            if not os.path.exists(callp):
                return []
            with open(callp) as f:
                return [json.loads(l) for l in f if l.strip()]

        set_state({"/": ["Alta", "Books"], "/Alta": ["Already there"], "/Books": []})
        for k in envs:
            os.environ.pop(k, None)
        os.environ["RM_SEND_REQUESTER"] = "selftest"
        cfg = {"folders": {"alta": "/Alta", "books": "/Books", "gone": "/Missing"}, "default": "alta",
               "max_bytes": 4096}

        def write_cfg(c, mode=0o600):
            with open(cfgp, "w") as f:
                json.dump(c, f)
            os.chmod(cfgp, mode)

        def lines():
            if not os.path.exists(ledp):
                return []
            with open(ledp) as f:
                return [json.loads(l) for l in f if l.strip()]

        book = os.path.join(tmp, "book", "Plain Book.epub")
        os.makedirs(os.path.dirname(book))
        with zipfile.ZipFile(book, "w") as z:
            z.writestr("mimetype", "application/epub+zip")
            z.writestr("META-INF/container.xml", "<container/>")
        pdf = os.path.join(tmp, "book", "Already there.pdf")
        with open(pdf, "wb") as f:
            f.write(b"%PDF-1.4\n%selftest\n")

        # missing config
        rc, o = run(["check", "--if-configured"])
        t("check --if-configured without config is WARN exit 0", rc == 0 and o.startswith("WARN"))
        rc, o = run(["check"])
        t("check without config is FAIL", rc == 1 and o.startswith("FAIL"))
        # mode 644 refused
        write_cfg(cfg, 0o644)
        rc, o = run(["send", book, "--dry-run"])
        t("config mode 644 refused", rc == 1 and "must be 600" in o)
        # malformed allowlist entries
        for bad_folder, label in (("Alta", "relative path"), ("/Alta/../Journal", "dot-dot"), ("/Alta//x", "empty part")):
            write_cfg({"folders": {"alta": bad_folder}, "default": "alta"})
            rc, o = run(["send", book, "--dry-run"])
            t(f"allowlist {label} refused", rc == 1 and "absolute folder path" in o)
        write_cfg(cfg)
        rc, o = run(["check"])
        t("check on a valid config is OK and makes no rmapi call", rc == 0 and "FAIL" not in o and calls() == [])
        # allowlist refusal (alias and raw path)
        rc, o = run(["send", book, "--to", "/Journal", "--dry-run"])
        t("path not on allowlist = FAIL", rc == 1 and "not on the allowlist" in o)
        rc, o = run(["send", book, "--to", "stranger", "--dry-run"])
        t("unknown alias = FAIL", rc == 1 and "not on the allowlist" in o)
        t("refusal written to ledger", lines() and lines()[-1]["result"].startswith("refused:"))
        t("allowlist refusals made no rmapi call", calls() == [])
        rc, o = run(["send", book, "--to", "/Books/", "--dry-run"])
        t("allowlisted raw path accepted", rc == 0 and "to books" in o)
        # one file per call
        rc, o = run(["send", os.path.dirname(book), "--dry-run"])
        t("folder refused", rc == 1 and "one file per call" in o)
        rc, o = run(["send", book, book])
        t("second file argument refused", rc == 2)
        # dry-run + ledger line
        n0, c0 = len(lines()), len(calls())
        rc, o = run(["send", book, "--dry-run"])
        last = lines()[-1]
        t("dry-run OK", rc == 0 and o.strip().startswith("OK dry-run") and "`Plain Book`" in o and "WARN" not in o)
        t("dry-run writes one ledger line", len(lines()) == n0 + 1 and last["result"] == "dry-run")
        t("dry-run only lists the folder (no put)", [c[0] for c in calls()[c0:]] == ["ls"] and "Plain Book" not in state()["/Alta"])
        t("ledger fields", set(last) == {"date", "file", "sha256", "size", "alias", "drm", "requester", "result"}
          and last["requester"] == "selftest" and last["alias"] == "alta" and last["drm"] is False
          and last["sha256"] == sha256(book) and last["file"] == "Plain Book.epub")
        t("ledger mode 600", stat.S_IMODE(os.stat(ledp).st_mode) == 0o600)
        # R-006: no overwrite
        rc, o = run(["send", pdf])
        t("existing document name refused (no overwrite)", rc == 1 and "already exists" in o
          and lines()[-1]["result"].startswith("refused:"))
        t("no put attempted for an existing name", not any(c[0] == "put" for c in calls()))
        # missing target folder is never created
        rc, o = run(["send", book, "--to", "gone"])
        t("missing target folder = FAIL, not created", rc == 1 and "does not exist" in o and "/Missing" not in state())
        # format and size
        odd = os.path.join(tmp, "book", "notes.txt")
        with open(odd, "w") as f:
            f.write("hello")
        rc, o = run(["send", odd, "--dry-run"])
        t("unsupported format = FAIL", rc == 1 and "PDF or EPUB only" in o)
        big = os.path.join(tmp, "book", "big.pdf")
        with open(big, "wb") as f:
            f.write(b"%PDF" + b"0" * 5000)
        rc, o = run(["send", big, "--dry-run"])
        t("size cap = FAIL", rc == 1 and "upload cap" in o and lines()[-1]["result"].startswith("refused:"))
        empty = os.path.join(tmp, "book", "empty.pdf")
        open(empty, "wb").close()
        rc, o = run(["send", empty, "--dry-run"])
        t("empty file = FAIL", rc == 1 and "empty" in o)
        # DRM: encryption.xml, font obfuscation, source.json
        enc = os.path.join(tmp, "enc", "locked.epub")
        os.makedirs(os.path.dirname(enc))
        with zipfile.ZipFile(enc, "w") as z:
            z.writestr("META-INF/encryption.xml",
                       '<encryption><EncryptedData><EncryptionMethod Algorithm="http://www.w3.org/2001/04/xmlenc#aes128-cbc"/></EncryptedData></encryption>')
        rc, o = run(["send", enc, "--dry-run"])
        t("DRM EPUB: WARN and still accepted (dry-run)",
          rc == 0 and "WARN file is DRM-protected and may be unreadable on the device" in o and lines()[-1]["drm"] is True)
        font = os.path.join(tmp, "enc", "fonts.epub")
        with zipfile.ZipFile(font, "w") as z:
            z.writestr("META-INF/encryption.xml",
                       '<encryption><EncryptedData><EncryptionMethod Algorithm="http://www.idpf.org/2008/embedding"/></EncryptedData></encryption>')
        t("EPUB font obfuscation only = not DRM", detect_drm(font)[0] is False)
        with open(os.path.join(tmp, "book", "source.json"), "w") as f:
            json.dump({"drm": True}, f)
        t("source.json drm flag wins", detect_drm(book) == (True, "source.json"))
        os.remove(os.path.join(tmp, "book", "source.json"))
        # missing rmapi
        rc, o = run(["send", book, "--dry-run"], rm=os.path.join(tmp, "no-such-rmapi"))
        t("missing rmapi = FAIL", rc == 1 and "rmapi not found" in o)
        rc, o = run(["check"], rm=os.path.join(tmp, "no-such-rmapi"))
        t("check reports missing rmapi as FAIL", rc == 1 and "rmapi not found" in o)
        # upload through the fake rmapi
        rc, o = run(["send", book, "--requester", "owner-request"])
        t("fake upload OK", rc == 0 and o.strip().startswith("OK sent Plain Book.epub") and "WARN" not in o)
        t("fake rmapi now holds the document", "Plain Book" in state()["/Alta"])
        t("put called as `put <file> <folder>` without --force",
          [c for c in calls() if c[0] == "put"] == [["put", book, "/Alta"]])
        t("upload verified with stat", calls()[-1] == ["stat", "/Alta/Plain Book"])
        t("ledger result sent + requester arg", lines()[-1]["result"] == "sent" and lines()[-1]["requester"] == "owner-request")
        rc, o = run(["send", book])
        t("second upload of the same name refused", rc == 1 and "already exists" in o
          and sum(1 for c in calls() if c[0] == "put") == 1)
        # rmapi put error is recorded as error:
        s = state()
        s["_fail_put"] = True
        set_state(s)
        other = os.path.join(tmp, "book", "Other.pdf")
        with open(other, "wb") as f:
            f.write(b"%PDF-1.4\n")
        rc, o = run(["send", other, "--to", "books"])
        t("rmapi put failure = FAIL error:", rc == 1 and "rmapi put failed" in o and lines()[-1]["result"].startswith("error:"))
        # env is ignored: a foreign config allowlisting another folder must not be used. The fixed paths are
        # pointed at the temp dir for this test only, so no real file and no real rmapi is touched.
        foreign_cfg, foreign_led = os.path.join(tmp, "foreign.json"), os.path.join(tmp, "foreign-ledger.jsonl")
        with open(foreign_cfg, "w") as f:
            json.dump({"folders": {"alta": "/Journal", "j": "/Journal"}, "default": "j"}, f)
        os.chmod(foreign_cfg, 0o600)
        DEFAULT_CONFIG, DEFAULT_LEDGER, DEFAULT_RMAPI = cfgp, ledp, fake
        os.environ.update(RM_SEND_CONFIG=foreign_cfg, REMARKABLE_CONFIG=foreign_cfg, RM_SEND_LEDGER=foreign_led,
                          RM_SEND_RMAPI="/nonexistent/rmapi", RMAPI="/nonexistent/rmapi")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main(["send", other, "--to", "/Journal", "--dry-run"])
        o = buf.getvalue()
        t("send ignores config env vars (foreign folder refused)", rc == 1 and "not on the allowlist" in o)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main(["send", other, "--dry-run"])
        o = buf.getvalue()
        t("send uses the fixed config and rmapi paths", rc == 0 and "to alta" in o and lines()[-1]["result"] == "dry-run")
        t("send ignores ledger env var", not os.path.exists(foreign_led))
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            main(["check"])
        o = buf.getvalue()
        t("check ignores env vars", cfgp in o and foreign_cfg not in o and "/nonexistent" not in o)
    finally:
        DEFAULT_CONFIG, DEFAULT_LEDGER, DEFAULT_RMAPI = saved_defaults
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        for root, dirs, files in os.walk(tmp, topdown=False):
            for n in files:
                os.remove(os.path.join(root, n))
            for n in dirs:
                os.rmdir(os.path.join(root, n))
        os.rmdir(tmp)
    ok = all(results)
    out("OK" if ok else "FAIL", f"selftest {sum(results)}/{len(results)} passed")
    return 0 if ok else 1


def main(argv):
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0 if argv else 2
    cmd, rest = argv[0], argv[1:]
    if cmd == "send":
        return cmd_send(rest)
    if cmd == "check":
        return cmd_check(rest)
    if cmd == "selftest":
        return cmd_selftest()
    out("FAIL", f"unknown command `{cmd}` (send | check | selftest | --help)")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
