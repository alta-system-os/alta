#!/bin/zsh
# scripts/install.sh [--dry-run] [--link-dir DIR] [--no-register]   (package google)
#
# Idempotent. Installs gog (openclaw/gogcli, through Homebrew) when missing, links alta-google into the link dir
# (--link-dir, $ALTA_GOOGLE_LINK_DIR, ~/.local/bin), then registers its MCP server (`alta-google mcp`, stdio: gog's MCP
# server, read-only, never sends) with each agent runtime found on the Mac, so every agent reaches Gmail and Calendar
# whatever the model:
#   OpenClaw     mcp.servers.alta-google   (openclaw config set: `openclaw mcp add` is refused while the Gateway runs)
#   Claude Code  user scope                (claude mcp add -s user)
#   Codex        [mcp_servers.alta-google] in ~/.codex/config.toml (appended, never rewritten)
# A runtime that is missing is skipped; an entry already there is kept. Never connects an account (alta-google connect).
# --dry-run prints the actions and writes nothing. Exit 0 = done, 1 = something failed, 2 = bad usage.
set -euo pipefail
ROOT=${0:A:h:h}
MODULE=google
CMD=alta-google
LINKDIR=${ALTA_GOOGLE_LINK_DIR:-$HOME/.local/bin}
DRY=0; REG=1
while (( $# )); do
  case $1 in
    --dry-run) DRY=1 ;;
    --link-dir) shift; LINKDIR=${1:?--link-dir needs a path} ;;
    --no-register) REG=0 ;;
    -h|--help) sed -n '2,14p' $0; exit 0 ;;
    *) print -u2 "install.sh: unknown argument $1"; exit 2 ;;
  esac
  shift
done
run() { if (( DRY )); then print "  would run: ${(q)@}"; else "$@"; fi }
rc=0
gog=$(command -v gog || true); for g in /opt/homebrew/bin/gog /usr/local/bin/gog; do [[ -z $gog && -x $g ]] && gog=$g; done
if [[ -n $gog ]]; then print "KEEP gog at $gog"
else
  brew=$(command -v brew || true); for b in /opt/homebrew/bin/brew /usr/local/bin/brew; do [[ -z $brew && -x $b ]] && brew=$b; done
  if [[ -n $brew ]]; then print "INSTALL gog (brew install openclaw/tap/gogcli)"
    # brew can exit 1 for a side issue (a caveat, a cleanup) once gog is in place: judge by gog itself, and on a real
    # failure say what brew said (its progress bars stripped)
    blog=$(mktemp -t alta-gog); run $brew install openclaw/tap/gogcli >/dev/null 2>$blog || true
    if (( ! DRY )) && [[ ! -x ${brew:h}/gog ]]; then
      print "FAIL gog install: $(tr '\r' '\n' < $blog | grep -E '^(Error|Warning|==>)' | tail -3 | tr '\n' ' ')"; rc=1
    elif (( ! DRY )); then print "OK gog installed at ${brew:h}/gog"; fi
    rm -f $blog
  else print "FAIL gog missing and no Homebrew (see github.com/openclaw/gogcli)"; rc=1; fi
fi
src=$ROOT/$CMD; link=$LINKDIR/$CMD
[[ -x $src ]] || { print "FAIL $src missing or not executable"; exit 1; }
if [[ -L $link && ${link:A} == ${src:A} ]]; then print "KEEP $link -> $src"
elif [[ -L $link ]]; then print "RELINK $link: $(readlink $link) -> $src"; run ln -sfn $src $link
elif [[ -e $link ]]; then
  arch=${XDG_DATA_HOME:-$HOME/.local/share}/archive/$(date +%F)/$MODULE
  print "ARCHIVE $link (regular file) to $arch/, then LINK -> $src"
  run mkdir -p $arch; run mv $link $arch/$CMD.$(date +%H%M%S); run ln -s $src $link
else print "LINK $link -> $src"; run mkdir -p $LINKDIR; run ln -s $src $link
fi
(( REG )) || exit $rc

ENTRY="{\"command\":\"$link\",\"args\":[\"mcp\"]}"
oc=$(command -v openclaw || true); [[ -z $oc && -x $HOME/.openclaw/bin/openclaw ]] && oc=$HOME/.openclaw/bin/openclaw
if [[ -n $oc ]]; then
  cur=$($oc config get mcp.servers.alta-google 2>/dev/null || true)
  if [[ $cur == *"$link"* ]]; then print "KEEP OpenClaw mcp.servers.alta-google"
  else
    print "REGISTER OpenClaw mcp.servers.alta-google -> $link mcp"
    if run $oc config set mcp.servers.alta-google "$ENTRY" --strict-json >/dev/null; then run $oc mcp reload >/dev/null 2>&1 || true
    else print "FAIL OpenClaw registration"; rc=1; fi
  fi
else print "SKIP OpenClaw not installed"; fi

cl=$(command -v claude || true)
if [[ -n $cl ]]; then
  if $cl mcp get alta-google >/dev/null 2>&1; then print "KEEP Claude Code mcp alta-google"
  else print "REGISTER Claude Code mcp alta-google (user scope)"
    # Claude Code rewrites ~/.claude.json from every running session (the sign-in, the Gateway's agent turns): an add
    # that lands during one of those writes fails. Retry, accept an entry another writer already put there, and on a
    # real failure say what claude said.
    ok=0; err=""
    for try in 1 2 3 4 5; do
      if (( DRY )); then run $cl mcp add -s user alta-google -- $link mcp; ok=1; break; fi
      if err=$($cl mcp add -s user alta-google -- $link mcp 2>&1 >/dev/null); then ok=1; break; fi
      $cl mcp get alta-google >/dev/null 2>&1 && { ok=1; break; }
      sleep $try
    done
    (( ok )) || { print "FAIL Claude Code registration: ${${err//$'\n'/ }[-300,-1]}"; rc=1; }
  fi
else print "SKIP Claude Code not installed"; fi

cx=${CODEX_HOME:-$HOME/.codex}/config.toml
if command -v codex >/dev/null 2>&1 || [[ -f $cx ]]; then
  if [[ -f $cx ]] && grep -q '^\[mcp_servers\.alta-google\]' $cx; then print "KEEP Codex mcp_servers.alta-google"
  else print "REGISTER Codex mcp_servers.alta-google in $cx"
    (( DRY )) || { mkdir -p ${cx:h}; printf '\n[mcp_servers.alta-google]\ncommand = "%s"\nargs = ["mcp"]\n' $link >> $cx; }
  fi
else print "SKIP Codex not installed"; fi
exit $rc
