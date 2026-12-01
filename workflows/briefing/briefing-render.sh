#!/bin/zsh
# briefing-render.sh [--no-upload] <body.html> <title> [folder] : wrap body in the A5 reMarkable template, render PDF with headless Chrome, upload to [folder] (default /Alta). Prints the PDF path.
# --no-upload (dry run, off by default): render only, never call rmapi, works offline; prints the PDF path and a NOUPLOAD note on stderr.
# ALTA_RMAPI (tests only): rmapi binary to call, default ~/.local/bin/rmapi.
# BRIEFING_DELIVERY_TARGET (optional; unset or "remarkable" = the rmapi put below, unchanged): another module id hands
# the PDF to that module's deliver backend (<module>/module.toml [files] deliver, [provides] deliver = 1; contract
# DELIVER.md of the workflow ipad) as `put <pdf> <folder> <title>`. Its failure, or no such backend, prints the reason on stderr
# (UPLOADFAIL no-backend, ...) and the usual "UPLOADFAIL <pdf>" with exit 2; the PDF stays next to body.html.
NOUP=0; [ "${1:-}" = "--no-upload" ] && { NOUP=1; shift; }
B="$1"; T="$2"; F="${3:-/Alta}"; D=$(cd "$(dirname "$B")" && pwd); P="$D/$T.pdf"
cat > "$D/full.html" <<HTML
<!doctype html><html lang="fr"><meta charset="utf-8"><style>
@page{size:A5;margin:13mm 12mm}
body{font-family:-apple-system,Helvetica,Arial,sans-serif;font-size:11pt;line-height:1.42;color:#171916}
h1{font-size:18pt;margin:0 0 2pt}.sub{color:#595D55;font-size:9.5pt;margin-bottom:8pt}
h2{font-size:12.5pt;border-bottom:1.5px solid #3454F5;padding-bottom:2pt;margin:12pt 0 5pt;page-break-after:avoid}
ul{padding-left:13pt;margin:3pt 0}li{margin:3pt 0}.why{color:#595D55;font-style:italic}
.ck li{list-style:none;margin-left:-13pt}.box{border:1px solid #171916;padding:6pt 8pt;margin-top:8pt}
.flag{font-weight:700;color:#F65C35}.foot{margin-top:12pt;font-size:8pt;color:#595D55}
</style><body>
$(cat "$B")
</body></html>
HTML
rm -f "$P"; "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless=new --disable-gpu --no-pdf-header-footer --print-to-pdf="$P" "file://$D/full.html" >/dev/null 2>&1 || exit 1
[ $NOUP = 1 ] && { echo "NOUPLOAD would put to $F" >&2; echo "$P"; exit 0; }
DT="${BRIEFING_DELIVERY_TARGET:-remarkable}"
if [ "$DT" != remarkable ]; then
  # backend module: a sibling workflow (<workflows checkout>/<id>, e.g. ipad), else a package clone
  # (${ALTA_PACKAGES_DIR:-~/alta_system/alta-system/packages}/<id>, e.g. remarkable's rm-deliver)
  TD="${0:A:h:h}/$DT"; [ -f "$TD/module.toml" ] || TD="${ALTA_PACKAGES_DIR:-$HOME/alta_system/alta-system/packages}/$DT"; DS=""
  if [[ "$DT" =~ '^[a-z0-9][a-z0-9-]{0,40}$' ]] && grep -Eq '^deliver *= *1([^0-9]|$)' "$TD/module.toml" 2>/dev/null; then
    DS=$(sed -n 's/^deliver *= *"\([A-Za-z0-9._-]*\)".*/\1/p' "$TD/module.toml" | head -1)
  fi
  [ -n "$DS" ] && [ -x "$TD/$DS" ] || { echo "UPLOADFAIL no-backend ($DT)" >&2; echo "UPLOADFAIL $P"; exit 2; }
  R=$("$TD/$DS" put "$P" "$F" "$T" | tail -1)
  case "$R" in ""|UPLOADFAIL*) echo "${R:-UPLOADFAIL no-output} ($DT)" >&2; echo "UPLOADFAIL $P"; exit 2 ;; esac
  echo "DELIVERED $R" >&2; echo "$P"; exit 0
fi
"${ALTA_RMAPI:-$HOME/.local/bin/rmapi}" put "$P" "$F" >/dev/null 2>&1 || { echo "UPLOADFAIL $P"; exit 2; }
echo "$P"
