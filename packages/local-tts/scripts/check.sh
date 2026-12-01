#!/bin/zsh
# scripts/check.sh [--link-dir DIR]   (package local-tts)
# Read-only; the only network access is one GET to the local TTS server (loopback by default). Prints OK / WARN / FAIL lines, then END. Exit 0 = no FAIL, 1 = at least one FAIL.
#   - module.toml present; every command executable and syntax clean (zsh -n / bash -n / Python compile in memory)
#   - each <link dir>/<command> (--link-dir, $LOCAL_TTS_LINK_DIR, ~/.local/bin) is a symlink resolving to this clone's copy.
#     A link to another existing copy of the command is a WARN; run scripts/install.sh to re-point it.
#   - the package's requirements (tool_checks below)
set -uo pipefail
ROOT=${0:A:h:h}
MODULE=local-tts
CMDS=(tts-synth.sh)
LINKDIR=${LOCAL_TTS_LINK_DIR:-$HOME/.local/bin}
[[ ${1:-} == --link-dir ]] && LINKDIR=${2:?--link-dir needs a path}
fails=0
ok() { print "OK $*"; }
warn() { print "WARN $*"; }
fail() { print "FAIL $*"; fails=$((fails+1)); }
have() { command -v $1 >/dev/null 2>&1 || [[ -x /opt/homebrew/bin/$1 ]]; }

[[ -f $ROOT/module.toml ]] && ok "module.toml" || fail "module.toml missing at $ROOT"
for CMD in $CMDS; do
  src=$ROOT/$CMD
  if [[ ! -x $src ]]; then fail "$src missing or not executable"; continue; fi
  case $(head -1 $src) in
    *python*) /usr/bin/python3 -I -c 'import sys; compile(open(sys.argv[1], encoding="utf-8").read(), sys.argv[1], "exec")' $src 2>/dev/null \
                && ok "$CMD executable, syntax clean" || fail "$CMD: Python compile failed" ;;
    *bash*)   bash -n $src 2>/dev/null && ok "$CMD executable, syntax clean" || fail "$CMD: bash -n failed" ;;
    *)        zsh -n $src 2>/dev/null && ok "$CMD executable, syntax clean" || fail "$CMD: zsh -n failed" ;;
  esac
  link=$LINKDIR/$CMD
  if [[ -L $link ]]; then
    if [[ ! -e $link ]]; then
      fail "$link is a dangling link ($(readlink $link)); run scripts/install.sh"
    elif [[ ${link:A} == ${src:A} ]]; then
      ok "$link -> $src"
    elif [[ ${link:A:t} == $CMD ]]; then
      warn "$link resolves to another copy ${link:A}; run scripts/install.sh"
    else
      fail "$link resolves to ${link:A}, not to $src"
    fi
  elif [[ -e $link ]]; then
    fail "$link is a regular file, not a link to $src (scripts/install.sh archives it and links)"
  else
    fail "$link missing (scripts/install.sh)"
  fi
done

tool_checks() {
  for b in ffmpeg ffprobe jq curl bc; do have $b && ok "$b" || fail "$b missing (brew install ffmpeg jq)"; done
  cfgf=${LOCAL_TTS_CONFIG:-${XDG_CONFIG_HOME:-$HOME/.config}/local-tts/config.json}
  key=${LOCAL_TTS_CONFIG_KEY:-}
  model=""
  if [[ -r $cfgf ]] && have jq; then
    model=$(PATH=$PATH:/opt/homebrew/bin jq -r --arg k "$key" '(if $k == "" then . else getpath($k | split(".")) end) // {} | .model // empty' $cfgf 2>/dev/null)
  fi
  if [[ -n ${LOCAL_TTS_MODEL:-} ]]; then ok "voice model from LOCAL_TTS_MODEL"
  elif [[ -n $model ]]; then ok "voice model set in $cfgf${key:+ ($key)}"
  else warn "no voice model (LOCAL_TTS_MODEL or \"model\" in $cfgf${key:+ at $key}): every call needs --model"; fi
  # server reachable: the command's own read-only probe
  out=$(PATH=$PATH:/opt/homebrew/bin bash $ROOT/tts-synth.sh check 2>&1) && ok "$out" || fail "${out:-tts-synth.sh check failed} (start the local TTS server)"
}
tool_checks
print "END fail=$fails"
(( fails == 0 ))
