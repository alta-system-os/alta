#!/usr/bin/env -S ${HOME}/.local/share/rmc-venv/bin/python
"""rm-redraw.py <clean.svg> "<title>" [--put [--dest "<reMarkable folder>"]]
Render an agent-made clean SVG (redrawn sketch/diagram) onto a reMarkable-sized PDF page
(3:4 portrait, white, 24pt margins, drawing centered and scaled to fit), save it to
<data dir>/YYYY/YYYY-MM-DD/<YYYY-MM-DD> <title> (propre).pdf (data dir: $RM_DATA_DIR, else "data_dir" of
~/.config/remarkable/config.json, else ~/.local/share/remarkable)
plus a .png preview for visual QA. With --put, upload the PDF to --dest (the source document's folder; default: the
folder of the config's `default` alias, else /).
Prints: PDF <path> | PNG <path> | PUT <dest>/<name> (or PUT_FAILED <stderr>)."""
import sys, os, subprocess, datetime, json
import warnings; warnings.filterwarnings('ignore')
def find_rmapi():   # rmapi: config "rmapi" key, else PATH, else the XDG user bin dir
    import json as _j, shutil as _s
    try:
        p = _j.load(open(os.path.expanduser("~/.config/remarkable/config.json"))).get("rmapi")
    except (OSError, ValueError, AttributeError):
        p = None
    if isinstance(p, str) and p:
        return os.path.expanduser(p)
    # the XDG user bin dir ($XDG_BIN_HOME, default <home>/.local/bin) is where rmapi's own install puts it, and
    # launchd/cron PATHs miss it: checked after PATH (the 0.2.0 behaviour)
    xdg = os.path.join(os.environ.get("XDG_BIN_HOME") or os.path.join(os.path.expanduser("~"), ".local", "bin"), "rmapi")
    return _s.which("rmapi") or (xdg if os.access(xdg, os.X_OK) else "rmapi")
import pymupdf as fitz
if len(sys.argv) < 3: sys.exit(__doc__)
svg, title, put = sys.argv[1], sys.argv[2].strip(), "--put" in sys.argv[3:]
try:
    with open(os.path.expanduser("~/.config/remarkable/config.json"), encoding="utf-8") as f:
        cfg = json.load(f)
    cfg = cfg if isinstance(cfg, dict) else {}
except (OSError, ValueError):
    cfg = {}
default_dest = (cfg.get("folders") or {}).get(cfg.get("default")) if isinstance(cfg.get("folders"), dict) else None
default_dest = default_dest if isinstance(default_dest, str) and default_dest.startswith("/") else "/"
dest = (sys.argv[sys.argv.index("--dest") + 1].rstrip("/") or "/") if "--dest" in sys.argv else default_dest
data = os.environ.get("RM_DATA_DIR") or (cfg.get("data_dir") if isinstance(cfg.get("data_dir"), str) else "") or "~/.local/share/remarkable"
today = datetime.date.today()
outdir = os.path.join(os.path.expanduser(data), f"{today:%Y}", f"{today:%Y-%m-%d}")
os.makedirs(outdir, exist_ok=True)
name = f"{today:%Y-%m-%d} {title} (propre)"
W, H, M = 445.0, 594.0, 24.0                      # reMarkable 1404x1872 px ratio
src = fitz.open("pdf", fitz.open(svg).convert_to_pdf())
r = src[0].rect
doc = fitz.open(); page = doc.new_page(width=W, height=H)
box = fitz.Rect(M, M, W - M, H - M)
page.show_pdf_page(box, src, 0, keep_proportion=True)   # no rotation: the owner reads in portrait
pdf = os.path.join(outdir, name + ".pdf"); doc.save(pdf)
png = os.path.join(outdir, name + ".png"); page.get_pixmap(dpi=110).save(png)
print("PDF", pdf); print("PNG", png)
if put:
    # One upload at a time across all agents/watchers (2026-11-21: two concurrent redraws
    # created two docs with the same name). Lock, then pick put / put --force from the
    # number of existing docs with this name; refuse if duplicates already exist.
    import fcntl, time
    rm = find_rmapi()
    os.makedirs(os.path.expanduser("~/.local/share/rm-watch"), exist_ok=True)
    lockf = open(os.path.expanduser("~/.local/share/rm-watch/redraw.lock"), "w")
    t0 = time.time()
    while True:
        try: fcntl.flock(lockf, fcntl.LOCK_EX | fcntl.LOCK_NB); break
        except BlockingIOError:
            if time.time() - t0 > 300: print("PUT_FAILED lock busy for 300 s (another redraw upload running)"); sys.exit(0)
            time.sleep(2)
    try:
        ls = subprocess.run([rm, "ls", dest], capture_output=True, text=True, timeout=120).stdout
        n = sum(1 for l in ls.splitlines() if l.split("\t", 1)[-1].strip() == name)
        if n > 1:
            print(f"PUT_FAILED {n} documents already named '{name}' in {dest}; resolve duplicates first")
        else:
            p = subprocess.run([rm, "put", *(["--force"] if n == 1 else []), pdf, dest], capture_output=True, text=True, timeout=180)
            print(f"PUT {dest.rstrip('/')}/{name}" if p.returncode == 0 else "PUT_FAILED " + (p.stderr or p.stdout).strip()[:300])
    finally:
        fcntl.flock(lockf, fcntl.LOCK_UN); lockf.close()
