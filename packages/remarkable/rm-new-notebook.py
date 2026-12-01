#!/usr/bin/env -S ${HOME}/.local/share/rmc-venv/bin/python
"""rm-new-notebook.py "<reMarkable folder>" "<name>" ["<title line>" ["<line>" ...]] [--color blue] [--size 2.3]
                     [--font scripts|futural] [--template Blank] [--put | --replace]

Create a one-page v6 reMarkable notebook (.rmdoc: .content, .metadata, <uuid>/<page>.rm) built with rmscene.
The first line (title) is written as Hershey cursive Fineliner strokes near the top of the page; further lines are
laid out below it with rm-append-lines.py's own layout/wrap code (same font, pen, accents, spacing).
Accented letters (é è ê à ç ô ù î ï, œ...) are composed by rm-append-lines.glyph(): base glyph + accent strokes.
Without any line the page is blank (valid notebook, but rm-append-lines.py refuses to append to a blank page).

Default: dry run. Builds the .rmdoc and a preview PNG in a temp dir, prints both paths, uploads nothing.
--put      NEW doc: aborts if a doc with the same name already exists in the folder, then `rmapi put` (no --force,
           never overwrites), prints the doc ID.
--replace  (dry run unless --apply) REWRITE an existing doc in place (same document ID and page ID): downloads it, backs it up to
           <data dir>/backups/YYYY-MM-DD/<name> HHMMSS.rmdoc (data dir as in rm-append-lines.py), and ABORTS unless every
           stroke on it is agent-written (Fineliner, constant pressure 130 / speed 3 as produced by these scripts),
           so handwriting from the tablet is never erased. Re-downloads right before upload (aborts if it changed),
           `rmapi put --force`, then verifies the ID is unchanged and the cloud page equals the new page byte-for-byte.
Prints RMDOC <path>, PREVIEW <png>, then DRY_RUN | UPLOADED <path> ID <uuid> | REPLACED ... VERIFIED, or ABORT <reason> (exit 2).
"""
import sys, os, io, json, time, uuid, zipfile, tempfile, subprocess, argparse, importlib.util, shutil, fcntl, datetime
import logging; logging.disable(logging.WARNING)
import warnings; warnings.filterwarnings("ignore")
from packaging.version import Version
from rmscene import scene_items as si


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
from rmscene.scene_stream import (AuthorIdsBlock, MigrationInfoBlock, PageInfoBlock, SceneTreeBlock,
                                  TreeNodeBlock, SceneGroupItemBlock, SceneLineItemBlock, write_blocks)
from rmscene.crdt_sequence import CrdtSequenceItem
from rmscene.tagged_block_common import CrdtId, LwwValue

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
# rm-append-lines.py is a sibling of this file (the clone, whatever link points here)
spec = importlib.util.spec_from_file_location("rmappend", os.path.join(os.path.dirname(os.path.realpath(__file__)), "rm-append-lines.py"))
ra = importlib.util.module_from_spec(spec); spec.loader.exec_module(ra)   # reuse font, colours, stroke builder, render


def abort(msg):
    print("ABORT", msg); sys.exit(2)


def page_blocks(seed, color, scale, fontname, x0=-560.0, baseline=180.0):
    yield AuthorIdsBlock(author_uuids={1: uuid.uuid4()})
    yield MigrationInfoBlock(migration_id=CrdtId(1, 1), is_device=True)
    yield PageInfoBlock(loads_count=1, merges_count=0, text_chars_count=0, text_lines_count=0)
    yield SceneTreeBlock(tree_id=CrdtId(0, 11), node_id=CrdtId(0, 0), is_update=True, parent_id=CrdtId(0, 1))
    yield TreeNodeBlock(si.Group(node_id=CrdtId(0, 1)))
    yield TreeNodeBlock(si.Group(node_id=CrdtId(0, 11), label=LwwValue(timestamp=CrdtId(0, 12), value="Layer 1")))
    yield SceneGroupItemBlock(parent_id=CrdtId(0, 1), item=CrdtSequenceItem(
        item_id=CrdtId(0, 13), left_id=CrdtId(0, 0), right_id=CrdtId(0, 0), deleted_length=0, value=CrdtId(0, 11)))
    if not seed: return
    font = json.load(open(ra.FONT))[fontname]
    strokes, _ = ra.text_strokes(seed, x0, baseline, scale, font)
    left, counter = CrdtId(0, 0), 16
    for s in strokes:
        pts = [si.Point(x=px, y=py, speed=3, direction=0, width=12, pressure=130) for px, py in s]
        line = si.Line(color=color, tool=si.Pen.FINELINER_2, points=pts, thickness_scale=2.0, starting_length=0.0)
        iid = CrdtId(1, counter); counter += 1
        yield SceneLineItemBlock(parent_id=CrdtId(0, 11), item=CrdtSequenceItem(
            item_id=iid, left_id=left, right_id=CrdtId(0, 0), deleted_length=0, value=line))
        left = iid


def page_bytes(lines, a):
    buf = io.BytesIO()
    write_blocks(buf, list(page_blocks(lines[0] if lines else None, ra.COLORS[a.color], a.size, a.font)),
                 options={"version": "3.6"})
    rm = buf.getvalue()
    if len(lines) > 1:
        rm, _, _ = ra.build(rm, lines[1:], ra.COLORS[a.color], a.font, a.size)
    return rm


def agent_only(rm):
    for b in ra.line_items(rm).values():
        v = b.item.value
        if v is None: continue
        if v.tool != si.Pen.FINELINER_2 or any(p.pressure != 130 or p.speed != 3 for p in v.points):
            return False
    return True


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder"); ap.add_argument("name"); ap.add_argument("lines", nargs="*")
    ap.add_argument("--color", default="blue", choices=ra.COLORS); ap.add_argument("--size", type=float, default=2.3)
    ap.add_argument("--font", default="scripts", choices=["scripts", "futural"])
    ap.add_argument("--template", default="Blank")
    g = ap.add_mutually_exclusive_group(); g.add_argument("--put", action="store_true"); g.add_argument("--replace", action="store_true")
    ap.add_argument("--apply", action="store_true", help="with --replace: actually upload")
    a = ap.parse_args()
    folder = "/" + a.folder.strip("/")
    if "/" in a.name: abort("name must not contain '/'")
    docpath = f"{folder}/{a.name}"
    rm = page_bytes(a.lines, a)
    tmp = tempfile.mkdtemp(prefix="rmnew-")
    rmf = os.path.join(tmp, "page.rm"); open(rmf, "wb").write(rm)
    png = os.path.join(tmp, "preview.png")
    if a.lines: ra.render(rmf, png); print("PREVIEW", png)

    if a.replace:
        lockf = open(os.path.expanduser("~/.local/share/rm-watch/redraw.lock"), "a")
        t0 = time.time()
        while True:
            try: fcntl.flock(lockf, fcntl.LOCK_EX | fcntl.LOCK_NB); break
            except BlockingIOError:
                if time.time() - t0 > 300: abort("upload lock busy for 300 s")
                time.sleep(2)
        doc_id = ra.stat_id(docpath)
        z1 = ra.fetch(docpath, os.path.join(tmp, "dl1"))
        now = datetime.datetime.now()
        bdir = os.path.join(data_dir(), "backups", f"{now:%Y-%m-%d}"); os.makedirs(bdir, exist_ok=True)
        backup = os.path.join(bdir, f"{a.name} {now:%H%M%S}.rmdoc"); shutil.copy2(z1, backup); print("BACKUP", backup)
        zf, uid, content, pages = ra.open_doc(z1)
        if uid != doc_id: abort(f"archive id {uid} != cloud id {doc_id}")
        if len(pages) != 1: abort(f"--replace handles one-page docs only (found {len(pages)})")
        member = f"{uid}/{pages[0]}.rm"
        if member not in zf.namelist(): abort("page has no .rm")
        old = zf.read(member)
        if not agent_only(old): abort("doc contains strokes not written by the agent (tablet handwriting); refusing to replace")
        out = os.path.join(tmp, "up", os.path.basename(z1)); os.makedirs(os.path.dirname(out))
        ra.rezip(z1, out, member, rm)
        print("RMDOC", out)
        if not a.apply: print("DRY_RUN replace not uploaded (add --apply)"); return
        z2 = ra.fetch(docpath, os.path.join(tmp, "dl2"))
        if zipfile.ZipFile(z2).read(member) != old: abort("document changed in the cloud since download; retry")
        ra.rmapi("put", "--force", out, folder)
        if ra.stat_id(docpath) != doc_id: abort(f"document ID changed after upload! backup at {backup}")
        z3 = ra.fetch(docpath, os.path.join(tmp, "dl3"))
        if zipfile.ZipFile(z3).read(member) != rm: abort(f"cloud page differs from the uploaded page; backup at {backup}")
        print("REPLACED", docpath, "ID", doc_id, f"strokes {len(ra.line_items(old))} -> {len(ra.line_items(rm))}")
        print("VERIFIED cloud page equals new page byte-for-byte; same ID")
        return

    if a.put:
        ls = subprocess.run([RMAPI, "ls", folder], capture_output=True, text=True, timeout=120)
        if ls.returncode != 0: abort(f"rmapi ls failed: {ls.stderr.strip()[:200]}")
        if any(l.split("\t", 1)[-1].strip() == a.name for l in ls.stdout.splitlines()):
            abort(f"'{a.name}' already exists in {folder}")
    doc, page = str(uuid.uuid4()), str(uuid.uuid4())
    now = str(int(time.time() * 1000))
    content = {"cPages": {"lastOpened": {"timestamp": "1:1", "value": page}, "original": {"timestamp": "0:0", "value": -1},
                          "pages": [{"id": page, "idx": {"timestamp": "1:2", "value": "ba"},
                                     "template": {"timestamp": "1:1", "value": a.template}}],
                          "uuids": [{"first": str(uuid.uuid4()), "second": 1}]},
               "coverPageNumber": -1, "documentMetadata": {}, "extraMetadata": {}, "fileType": "notebook",
               "fontName": "", "formatVersion": 2, "lineHeight": -1, "orientation": "portrait", "pageCount": 1,
               "pageTags": [], "sizeInBytes": str(len(rm)), "tags": [], "textAlignment": "justify",
               "textScale": 1, "zoomMode": "bestFit"}
    meta = {"createdTime": now, "lastModified": now, "lastOpened": now, "lastOpenedPage": 0, "new": False,
            "parent": "", "pinned": False, "source": "", "type": "DocumentType", "visibleName": a.name}
    out = os.path.join(tmp, f"{a.name}.rmdoc")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(f"{doc}.content", json.dumps(content, indent=4))
        z.writestr(f"{doc}.metadata", json.dumps(meta, indent=4))
        z.writestr(f"{doc}/{page}.rm", rm)
    print("RMDOC", out)
    if not a.put: print("DRY_RUN nothing uploaded (pass --put for a new doc, --replace to rewrite an existing one)"); return
    p = subprocess.run([RMAPI, "put", out, folder], capture_output=True, text=True, timeout=180)
    if p.returncode != 0: abort(f"rmapi put failed: {(p.stderr or p.stdout).strip()[:300]}")
    st = subprocess.run([RMAPI, "stat", docpath], capture_output=True, text=True, timeout=120)
    did = json.loads(st.stdout).get("ID") if st.returncode == 0 else "?"
    print("UPLOADED", docpath, "ID", did, "(archive id", doc + ")")


if __name__ == "__main__":
    main()
