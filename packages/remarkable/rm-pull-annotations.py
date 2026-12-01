#!/usr/bin/env -S ${HOME}/.local/share/rmc-venv/bin/python
"""rm-pull-annotations.py "<reMarkable path>" <outdir>
Download a document from the reMarkable cloud, overlay handwritten strokes on the original PDF pages,
write <outdir>/annotated.pdf and one PNG per annotated page (page-N.png) for the agent to read.
Prints: ANNOTATED <n> pages | NONE (no strokes synced yet)."""
import sys, os, subprocess, zipfile, json, glob, tempfile
import warnings; warnings.filterwarnings('ignore')
import pymupdf as fitz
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
src, out = sys.argv[1], sys.argv[2]; os.makedirs(out, exist_ok=True)
rmapi = find_rmapi(); rmc = os.path.expanduser("~/.local/share/rmc-venv/bin/rmc")
tmp = tempfile.mkdtemp(prefix="rmpull-")
subprocess.run([rmapi, "get", src], cwd=tmp, check=True, capture_output=True)
z = glob.glob(os.path.join(tmp, "*.rmdoc")) + glob.glob(os.path.join(tmp, "*.zip"))
zipfile.ZipFile(z[0]).extractall(tmp)
content = json.load(open(glob.glob(os.path.join(tmp, "*.content"))[0]))
pages = [p["id"] for p in ((content.get("cPages") or {}).get("pages") or [])] or (content.get("pages") or [])
if not glob.glob(os.path.join(tmp, "*", "*.rm")): print("NONE"); sys.exit(0)
uid = os.path.basename(glob.glob(os.path.join(tmp, "*.content"))[0])[:-8]
pdfs = glob.glob(os.path.join(tmp, "*.pdf")); base = fitz.open(pdfs[0]) if pdfs else None
n = 0
for i, pid in enumerate(pages):
    rm = os.path.join(tmp, uid, pid + ".rm")
    if not os.path.exists(rm): continue
    svg = os.path.join(tmp, f"{i}.svg"); subprocess.run([rmc, "-t", "svg", "-o", svg, rm], check=True, capture_output=True)
    ink = fitz.open("pdf", fitz.open(svg).convert_to_pdf())
    if base is not None and i < len(base): base[i].show_pdf_page(base[i].rect, ink, 0, keep_proportion=True)
    else:
        if base is None: base = fitz.open()
        pg = base.new_page(width=ink[0].rect.width, height=ink[0].rect.height); pg.show_pdf_page(pg.rect, ink, 0)
    base[i].get_pixmap(dpi=130).save(os.path.join(out, f"page-{i+1}.png")); n += 1
if base is not None: base.save(os.path.join(out, "annotated.pdf"))
print(f"ANNOTATED {n} pages" if n else "NONE")
