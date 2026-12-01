#!/usr/bin/env -S ${HOME}/.local/share/rmc-venv/bin/python
"""rm-append-lines.py "<reMarkable doc path>" "<line>" ["<line>" ...] [--color blue] [--page N] [--apply]

Append handwriting-like lines (Hershey single-stroke script font) in a distinct pen colour
below the last written row of a reMarkable v6 notebook page. Original strokes are preserved
BYTE-FOR-BYTE: new stroke blocks are serialized with rmscene and appended to the end of the
original .rm file (the file itself is never re-serialized, because an rmscene round-trip is lossy).

Default is a dry run: it downloads, backs up, builds the new page and renders a preview PNG,
but uploads nothing. With --apply it also:
  1. re-downloads the doc right before upload and aborts if it changed (tablet edited it meanwhile),
  2. uploads with `rmapi put --force` (same document ID, kept from the .rmdoc),
  3. re-downloads and checks the cloud .rm equals the local result byte-for-byte,
     the doc ID is unchanged, and the original strokes are intact.

Backups: <data dir>/backups/YYYY-MM-DD/<name> HHMMSS.rmdoc (before any write). Data dir: $RM_DATA_DIR, else
          "data_dir" of ~/.config/remarkable/config.json, else ~/.local/share/remarkable.
Preview:  same folder, <name> HHMMSS preview.png
Options:  --color blue|red|black|green|gray (default blue) --page N (1-indexed, default last page)
          --font scripts|futural (default scripts = cursive) --size 2.3 (glyph scale; ~28 px/char)
Accents: é è ê à ç ô ù î ï œ etc. are composed from the base glyph + accent strokes (glyph()).
Pen: Fineliner (uniform width; renders in colour on the tablet and in rmc, unlike Ballpoint)
Prints PREVIEW <png>, BACKUP <rmdoc>, then DRY_RUN or UPLOADED/VERIFIED, or ABORT <reason> (exit 2).
"""
import sys, os, io, json, glob, zipfile, tempfile, subprocess, datetime, shutil, argparse, statistics, fcntl, time
import logging; logging.disable(logging.WARNING)
import warnings; warnings.filterwarnings("ignore")
from packaging.version import Version
from rmscene import read_blocks
from rmscene.tagged_block_writer import TaggedBlockWriter
from rmscene.scene_stream import SceneLineItemBlock


def data_dir():
    """$RM_DATA_DIR, else "data_dir" of ~/.config/remarkable/config.json, else ~/.local/share/remarkable."""
    d = os.environ.get("RM_DATA_DIR")
    if not d:
        try:
            with open(os.path.expanduser("~/.config/remarkable/config.json"), encoding="utf-8") as f:
                d = json.load(f).get("data_dir")
        except (OSError, ValueError, AttributeError):
            d = None
    return os.path.expanduser(d if isinstance(d, str) and d else "~/.local/share/remarkable")
from rmscene.crdt_sequence import CrdtSequenceItem, toposort_items
from rmscene.tagged_block_common import CrdtId
from rmscene import scene_items as si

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
RMAPI = find_rmapi()
RMC = os.path.expanduser("~/.local/share/rmc-venv/bin/rmc")
FONT = os.path.expanduser("~/.local/share/rm-append/hershey.json")
COLORS = {"blue": si.PenColor.BLUE, "red": si.PenColor.RED, "black": si.PenColor.BLACK,
          "green": si.PenColor.GREEN_2, "gray": si.PenColor.GRAY}
X_RIGHT = 650.0          # page x range is about -702..702 (centred coordinates)


def abort(msg):
    print("ABORT", msg); sys.exit(2)


def rmapi(*args, cwd=None, timeout=180):
    p = subprocess.run([RMAPI, *args], cwd=cwd, capture_output=True, text=True, timeout=timeout)
    if p.returncode != 0:
        abort(f"rmapi {args[0]} failed: {(p.stderr or p.stdout).strip()[:300]}")
    return p.stdout


def fetch(doc, where):
    os.makedirs(where, exist_ok=True)
    rmapi("get", doc, cwd=where)
    z = glob.glob(os.path.join(where, "*.rmdoc")) + glob.glob(os.path.join(where, "*.zip"))
    if len(z) != 1: abort(f"unexpected download result in {where}: {os.listdir(where)}")
    return z[0]


def stat_id(doc):
    return json.loads(rmapi("stat", doc))["ID"]


def open_doc(zpath):
    zf = zipfile.ZipFile(zpath)
    names = zf.namelist()
    cname = [n for n in names if n.endswith(".content") and "/" not in n]
    if len(cname) != 1: abort("cannot find .content in archive")
    uid = cname[0][:-8]
    content = json.loads(zf.read(cname[0]))
    pages = [p["id"] for p in ((content.get("cPages") or {}).get("pages") or []) if not p.get("deleted")] \
        or (content.get("pages") or [])
    return zf, uid, content, pages


def line_items(data):
    return {b.item.item_id: b for b in read_blocks(io.BytesIO(data)) if isinstance(b, SceneLineItemBlock)}


def max_counter(blocks):
    m = 0
    for b in blocks:
        for attr in ("item", "group"):
            it = getattr(b, attr, None)
            if it is None: continue
            for k in ("item_id", "left_id", "right_id", "node_id"):
                c = getattr(it, k, None)
                if isinstance(c, CrdtId):
                    span = max(getattr(it, "deleted_length", 0) or 0, 1) if k == "item_id" else 1
                    m = max(m, c.part2 + span - 1)
        for k in ("tree_id", "node_id", "parent_id"):
            c = getattr(b, k, None)
            if isinstance(c, CrdtId): m = max(m, c.part2)
    return m


def layout(blocks):
    """Return (layer_id, author, left_anchor, x_start, first_baseline, pitch)."""
    lines = [b for b in blocks if isinstance(b, SceneLineItemBlock)]
    live = [b for b in lines if b.item.value is not None and b.item.value.points]
    if not live: abort("page has no strokes to append below")
    layer = statistics.mode(b.parent_id for b in live)
    author = statistics.mode(b.item.item_id.part1 for b in live)
    seq = [b.item for b in lines if b.parent_id == layer]
    order = list(toposort_items(seq))
    last = {i.item_id: i for i in seq}[order[-1]]
    left = CrdtId(last.item_id.part1, last.item_id.part2 + max(last.deleted_length, 1) - 1)
    # rows: cluster stroke centres
    st = []
    for b in live:
        ys = [p.y for p in b.item.value.points]; xs = [p.x for p in b.item.value.points]
        st.append(((min(ys) + max(ys)) / 2, min(xs), max(ys)))
    st.sort()
    rows = []
    for s in st:
        if rows and s[0] - rows[-1][-1][0] < 35: rows[-1].append(s)
        else: rows.append([s])
    centres = [statistics.median(x[0] for x in r) for r in rows]
    gaps = [b - a for a, b in zip(centres, centres[1:]) if 60 < b - a < 160]
    pitch = statistics.median(gaps) if gaps else 105.0
    x_start = statistics.median(min(x[1] for x in r) for r in rows[-6:])
    baseline = centres[-1] + pitch + 18          # Hershey baseline sits ~18 px under the row centre
    return layer, author, left, x_start, baseline, pitch


_ACC = {"\u0301": "acute", "\u0300": "grave", "\u0302": "circ", "\u0308": "diaer", "\u0327": "cedil"}
_LIG = {"\u0153": "oe", "\u0152": "OE", "\u00e6": "ae", "\u00c6": "AE"}
_glyph_cache = {}


def glyph(font, ch):
    """Glyph for ch. Hershey 'scripts' has ASCII only, so accented Latin letters are composed:
    NFD base glyph + small accent strokes (acute, grave, circumflex, diaeresis above; cedilla below);
    i/j lose their dot under an accent; ligatures (oe, ae) are drawn as two joined glyphs.
    Glyph units: y grows downward, baseline y=9, lowercase x-height top y=0, capitals top about y=-12."""
    key = (id(font), ch)
    if key in _glyph_cache: return _glyph_cache[key]
    import unicodedata
    if ch in font: g = font[ch]
    elif ch in _LIG:
        parts = [glyph(font, c) for c in _LIG[ch]]
        s, x = [], 0
        for q in parts:
            s += [[(px - q["l"] + x, py) for px, py in st] for st in q["s"]]; x += q["w"]
        g = {"l": 0, "w": x, "s": s}
    else:
        d = unicodedata.normalize("NFD", ch)
        base, marks = d[0], [m for m in d[1:] if m in _ACC]
        if base not in font or not marks or len(marks) != len(d) - 1:
            g = font["?"]
        else:
            b = font[base]; strokes = [list(st) for st in b["s"]]
            if base in "ij" and any(_ACC[m] != "cedil" for m in marks):   # dotless i/j under an accent
                strokes = [st for st in strokes if max(py for _, py in st) > -1] or strokes
            body = [p for st in strokes for p in st if p[1] > -1 or base.isupper()]
            xs = [px for px, _ in body] or [b["l"], b["l"] + b["w"]]
            cx = (min(xs) + max(xs)) / 2 + 1.0                                # cursive slant: nudge right
            up = -13.0 if base.isupper() or base in "bdfhklt" else 0.0          # accent sits above ascenders/caps
            lo, hi = up - 2.0, up - 5.5
            for m in marks:
                kind = _ACC[m]
                if kind == "acute": strokes.append([(cx - 1.2, lo), (cx + 1.8, hi)])
                elif kind == "grave": strokes.append([(cx - 1.8, hi), (cx + 1.2, lo)])
                elif kind == "circ": strokes.append([(cx - 2.2, lo), (cx, hi), (cx + 2.2, lo)])
                elif kind == "diaer":
                    strokes.append([(cx - 2.0, lo - 1.2), (cx - 1.5, lo - 1.7)])
                    strokes.append([(cx + 1.5, lo - 1.2), (cx + 2.0, lo - 1.7)])
                elif kind == "cedil":
                    strokes.append([(cx - 0.5, 9.0), (cx, 11.0), (cx + 2.0, 12.3), (cx + 0.5, 14.2), (cx - 1.8, 13.8)])
            g = {"l": b["l"], "w": b["w"], "s": strokes}
    _glyph_cache[key] = g
    return g


def text_strokes(text, x0, baseline, scale, font):
    out, x = [], x0
    for ch in text:
        g = glyph(font, ch)
        for s in g["s"]:
            pts = [(x + (px - g["l"]) * scale, baseline + (py - 9) * scale) for px, py in s]
            dense = [pts[0]]
            for (ax, ay), (bx, by) in zip(pts, pts[1:]):
                n = max(1, int(((bx - ax) ** 2 + (by - ay) ** 2) ** 0.5 / 4))
                dense += [(ax + (bx - ax) * k / n, ay + (by - ay) * k / n) for k in range(1, n + 1)]
            if len(dense) >= 2: out.append(dense)
        x += g["w"] * scale
    return out, x


def wrap(text, x0, scale, font):
    """Greedy word wrap at X_RIGHT; continuation rows are indented."""
    width = lambda t: sum(glyph(font, c)["w"] for c in t) * scale
    rows, cur = [], ""
    for w in text.split():
        t = f"{cur} {w}" if cur else w
        if cur and x0 + width(t) > X_RIGHT: rows.append(cur); cur = "    " + w
        else: cur = t
    if cur: rows.append(cur)
    return rows


def build(orig, lines_text, color, fontname, scale):
    blocks = list(read_blocks(io.BytesIO(orig)))
    layer, author, left, x0, baseline, pitch = layout(blocks)
    font = json.load(open(FONT))[fontname]
    counter = max_counter(blocks) + 1
    new_blocks, y = [], baseline
    for text in lines_text:
        for row in wrap(text, x0, scale, font):
            strokes, _ = text_strokes(row, x0, y, scale, font)
            for s in strokes:
                pts = [si.Point(x=px, y=py, speed=3, direction=0, width=12, pressure=130) for px, py in s]
                line = si.Line(color=color, tool=si.Pen.FINELINER_2, points=pts, thickness_scale=2.0, starting_length=0.0)
                iid = CrdtId(author, counter); counter += 1
                new_blocks.append(SceneLineItemBlock(parent_id=layer, item=CrdtSequenceItem(
                    item_id=iid, left_id=left, right_id=CrdtId(0, 0), deleted_length=0, value=line)))
                left = iid
            y += pitch
    buf = io.BytesIO(); w = TaggedBlockWriter(buf, options={"version": Version("3.6")})
    for b in new_blocks: b.write(w)
    return orig + buf.getvalue(), len(new_blocks), y - pitch


def verify(orig, new, n_new):
    if not new.startswith(orig): return "original bytes not a prefix of the new page"
    a, b = line_items(orig), line_items(new)
    for k, blk in a.items():
        if k not in b or b[k].item != blk.item or b[k].parent_id != blk.parent_id:
            return f"original stroke {k} changed or missing"
    if len(b) - len(a) != n_new: return f"expected {n_new} new strokes, found {len(b) - len(a)}"
    return None


def render(rm, png):
    import pymupdf as fitz
    svg = png[:-4] + ".svg"
    subprocess.run([RMC, "-t", "svg", "-o", svg, rm], check=True, capture_output=True)
    d = fitz.open("pdf", fitz.open(svg).convert_to_pdf())
    d[0].get_pixmap(dpi=110).save(png); os.remove(svg)


def rezip(src_zip, out_zip, member, data):
    zin = zipfile.ZipFile(src_zip)
    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            zout.writestr(info, data if info.filename == member else zin.read(info.filename))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("doc"); ap.add_argument("lines", nargs="+")
    ap.add_argument("--color", default="blue", choices=COLORS)
    ap.add_argument("--page", type=int); ap.add_argument("--font", default="scripts", choices=["scripts", "futural"])
    ap.add_argument("--size", type=float, default=2.3)
    ap.add_argument("--apply", action="store_true"); ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    apply = a.apply and not a.dry_run
    name = a.doc.rstrip("/").split("/")[-1]
    now = datetime.datetime.now()
    bdir = os.path.join(data_dir(), "backups", f"{now:%Y-%m-%d}")
    os.makedirs(bdir, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="rmappend-")

    os.makedirs(os.path.expanduser("~/.local/share/rm-watch"), exist_ok=True)
    lockf = open(os.path.expanduser("~/.local/share/rm-watch/redraw.lock"), "a")   # shared with rm-redraw uploads
    t0 = time.time()
    while True:
        try: fcntl.flock(lockf, fcntl.LOCK_EX | fcntl.LOCK_NB); break
        except BlockingIOError:
            if time.time() - t0 > 300: abort("upload lock busy for 300 s")
            time.sleep(2)

    doc_id = stat_id(a.doc)
    z1 = fetch(a.doc, os.path.join(tmp, "dl1"))
    backup = os.path.join(bdir, f"{name} {now:%H%M%S}.rmdoc"); shutil.copy2(z1, backup)
    print("BACKUP", backup)
    zf, uid, content, pages = open_doc(z1)
    if uid != doc_id: abort(f"archive id {uid} != cloud id {doc_id}")
    if not pages: abort("document has no pages")
    pid = pages[(a.page - 1) if a.page else -1]
    member = f"{uid}/{pid}.rm"
    if member not in zf.namelist(): abort(f"page {pid} has no .rm (blank page?)")
    orig = zf.read(member)
    if not orig.startswith(b"reMarkable .lines file, version=6"): abort("page is not a v6 .rm file")

    new, n_new, last_y = build(orig, a.lines, COLORS[a.color], a.font, a.size)
    err = verify(orig, new, n_new)
    if err: abort("local verification failed: " + err)
    out_rm = os.path.join(tmp, "new.rm"); open(out_rm, "wb").write(new)
    png = os.path.join(bdir, f"{name} {now:%H%M%S} preview.png"); render(out_rm, png)
    print("PREVIEW", png)
    print(f"STROKES +{n_new} (original {len(line_items(orig))} preserved byte-for-byte), last baseline y={last_y:.0f}"
          + ("  WARNING: below the 1872 px page height, the page will scroll" if last_y > 1850 else ""))
    if not apply:
        print("DRY_RUN nothing uploaded (pass --apply to write)"); return

    z2 = fetch(a.doc, os.path.join(tmp, "dl2"))
    if zipfile.ZipFile(z2).read(member) != orig: abort("document changed in the cloud since download; retry")
    up = os.path.join(tmp, "up"); os.makedirs(up)
    out_zip = os.path.join(up, os.path.basename(z1)); rezip(z1, out_zip, member, new)
    folder = "/".join(a.doc.rstrip("/").split("/")[:-1]) or "/"
    rmapi("put", "--force", out_zip, folder)
    print("UPLOADED", a.doc)

    if stat_id(a.doc) != doc_id: abort(f"document ID changed after upload! backup at {backup}")
    z3 = fetch(a.doc, os.path.join(tmp, "dl3"))
    cloud = zipfile.ZipFile(z3).read(member)
    if cloud != new: abort(f"cloud page differs from the uploaded page; backup at {backup}")
    err = verify(orig, cloud, n_new)
    if err: abort(f"post-upload verification failed: {err}; backup at {backup}")
    print("VERIFIED cloud copy has original strokes intact + new lines; same ID", doc_id)


if __name__ == "__main__":
    main()
