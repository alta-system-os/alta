---
name: remarkable
description: When the owner asks to send a doc to the reMarkable, pull a doc/notes from it, or create a doc and put it on it: uses rmapi (reMarkable cloud).
---

# reMarkable: send, pull, create

CLI: `~/.local/bin/rmapi` (ddvk fork, cloud sync API); the `rm-*` commands come from the remarkable package (config `~/.config/remarkable/config.json`: folder allowlist, `default` alias, `data_dir`). Config/token: `~/Library/Application Support/rmapi/rmapi.conf` (never print it). Owner rules (folders, watcher triggers): `$ALTA_OS_REPO/overlays/remarkable/remarkable-rules.md` when present; they win over this file.

## 0. Pairing (first run only)
If `rmapi ls` asks for a code: ask the owner for the one-time code from https://my.remarkable.com/device/desktop/connect, then run `rmapi` with the code on stdin (exec + process write). Check: `rmapi ls /` lists folders.

## 1. Send a document to the tablet
- Supported: PDF, EPUB. Convert anything else first: Markdown/HTML to PDF (pandoc if installed, else the browser `pdf` action on an HTML render), web article to PDF via browser `pdf`.
- Send with `~/.local/bin/rm-send.py send <file.pdf> [--to <alias>]`: without `--to` it goes to the config's `default` folder; an owner-named folder must be on the allowlist (never overwrites, ledger). Raw `rmapi put` only when the owner asks for a folder that is not on the allowlist.
- Check: `rmapi ls <folder>` shows the document name.

## 2. Pull a document or handwritten notes
- Find it: `rmapi find / <keyword>` or `rmapi ls <folder>`.
- Download with annotations rendered to PDF: `rmapi geta <path>` (fallback: `rmapi get <path>` gives the raw .rmdoc/zip).
- File it in `<data dir>/YYYY/YYYY-MM-DD/` (`data_dir` of `~/.config/remarkable/config.json`, default `~/.local/share/remarkable`) (date = today unless the doc's modified date is asked for), keep the original name.
- For handwritten notebooks the owner wants as text: render to PDF, then read pages with the image tool and write `<name>.md` next to the PDF.

## 3. Create a document and put it on the tablet
- Write the content as Markdown (structured, no em dashes), render to a clean A5-friendly PDF (large margins, 12pt+ body), then step 1.
- Name files `<YYYY-MM-DD> <title>.pdf` so they sort on the device.

## 4. Automatic use
When a task produces something the owner will read away from the screen (briefs, meeting prep, long summaries), offer to send it to the reMarkable; send without asking only when they have asked for that kind of doc to go there.

## 5. Report
Name, folder on the device, and local path for pulls.
