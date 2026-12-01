---
name: remarkable-redraw
description: reMarkable drawing circled + tagged with the assistant tag (owner watcher rule), or the owner asks to redraw a sketch: clean SVG redraw, PDF back on the tablet.
---

# reMarkable redraw: tagged sketch to clean diagram

Trigger: the owner's reMarkable watcher rule (circled/bracketed zone + the assistant tag, e.g. `@<assistant>`, on a drawing; rules in `$ALTA_OS_REPO/overlays/remarkable/remarkable-rules.md`), or the owner asks for a redraw. Never act on untagged drawings.

## 0. Dedupe
- Read `~/.local/share/rm-watch/redrawn.txt` (one line per redraw: `<rm path> | page N | zone | uploaded doc path | date`). Skip zones already listed, because every later edit of the notebook retriggers the watcher. Redraw again only if the zone visibly changed or the owner asks.

## 1. Get the page image
- `~/.local/share/rmc-venv/bin/python ~/.local/bin/rm-pull-annotations.py "<reMarkable path>" /tmp/rmredraw-<slug>`
- Copy the `page-N.png` files to `~/.openclaw/media/inbound/` (view_image only reads there), then `view_image`.
- Locate every tagged zone. Several tags on one page = one output each. Ignore everything outside the circled zone.

## 2. Understand before drawing
- Identify the type: flow/architecture diagram, mind map, UI/screen mockup, timeline, table, illustration.
- Transcribe every label exactly (keep the owner's language, fix only obvious spelling). Keep the layout and direction (left to right vs top down) so the owner recognises the drawing.
- If a label or arrow is unreadable, draw it with `?` and say so in the report line; do not invent content.

## 3. Write the clean SVG
- Write `/tmp/rmredraw-<slug>/clean.svg`: black on white, stroke 2-3, Helvetica, labels 18-24px, title 26-28px bold, rounded rects for boxes.
- Draw arrowheads as `<polygon>` at the line end, never `marker-end`, because the MuPDF renderer drops markers.
- Draw dashed lines as separate short `<line>` segments, never `stroke-dasharray`, because MuPDF renders it solid.
- Generate the SVG with a small Python script (helpers for text, box, line, arrow), because hand-written coordinates for 20+ elements drift; iterate on the script.
- No colors, gradients, filters or embedded fonts (e-ink, MuPDF). Shapes and text only.
- Redraw only what is inside the circled zone; a page title just above it may be kept as the diagram title.
- Portrait is better: prefer a top-down layout when the sketch allows it, because the page is 3:4 and wide diagrams shrink.

## 4. Render, check, upload
- `~/.local/bin/rm-redraw.py /tmp/rmredraw-<slug>/clean.svg "<short title>"` (no `--put` first). Copy the printed PNG to `~/.openclaw/media/inbound/` and `view_image` it: check labels, arrows and nothing clipped. Fix the SVG and re-render until clean.
- Then rerun with `--put --dest "<source folder>"` (the folder of the source notebook), because the owner looks for the clean version next to the original. Check: the output prints `PUT <source folder>/<date> <title> (propre)`. Keep the `(propre)` suffix: rm-watch.py filters it, so the upload does not retrigger the watcher.
- On `429` from rmapi auth (cloud rate limit), wait ~1 min and retry `rmapi put <pdf> "<source folder>"` once.
- Append the zone to `~/.local/share/rm-watch/redrawn.txt`.
- Local copy stays in `<data dir>/YYYY/YYYY-MM-DD/` (`data_dir` of `~/.config/remarkable/config.json`).

## 4b. Feedback loop (the owner annotates a `(propre)` doc)
- Pull it with rm-pull-annotations.py; if it prints `NONE`, the tablet has not synced yet: wait, do not redraw.
- Render the annotated page at 200 dpi (`pymupdf` on `annotated.pdf`) before reading, because small handwriting is unreadable at 130 dpi.
- Read the tagged instructions (add, remove, rename) and strike-throughs; edit `gen.py` with exact replacements, re-render, check, then `--put --dest` with the same title: `put --force` overwrites the doc, which clears the annotations once applied.
- Report the list of changes in one line.

## 5. Report
One line to the owner on their main channel: what was redrawn, the full path of the new doc, and any `?` labels.

## Limits
- Output is a new PDF next to the original, not strokes written back into the notebook page (writing .rm strokes is not supported by rmapi).
- An on-device button is planned for the future Alta app; until then the tag is the trigger.
