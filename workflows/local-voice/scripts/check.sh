#!/bin/zsh
# scripts/check.sh [--install-only] [--link-dir DIR]   (workflow local-voice)
# Read-only, offline. OK / WARN / FAIL lines, then END. Exit 0 = no FAIL, 1 = at least one FAIL.
# --install-only: what install.sh puts in place (engine, models, command); the voice, the server answering and the
# local-tts block are WARN only, since a fresh machine may still be downloading.
set -uo pipefail
ROOT=${0:A:h:h}
source $ROOT/lib.sh
LINKDIR=$HOME/.local/bin; INSTALL_ONLY=0
while (( $# )); do
  case $1 in --install-only) INSTALL_ONLY=1 ;; --link-dir) shift; LINKDIR=$1 ;; *) print "FAIL unknown argument $1"; print END; exit 1 ;; esac
  shift
done
fails=0
ok() { print "OK    $*"; }; warn() { print "WARN  $*"; }; fail() { print "FAIL  $*"; fails=$((fails+1)); }
soft() { if (( INSTALL_ONLY )); then warn "$@"; else fail "$@"; fi }

if [[ ${ALTA_LV_PLATFORM:-$(uname -s)/$(uname -m)} != Darwin/arm64 ]]; then
  warn "local voice needs Apple silicon: not checked on this machine"; print END; exit 0
fi
for f in local-voice lib.sh scripts/install.sh scripts/check.sh; do zsh -n $ROOT/$f 2>/dev/null || fail "$f: syntax error"; done
lv_engine_ok && ok "engine mlx-audio v$LV_MLX_AUDIO_VERSION" || fail "engine mlx-audio v$LV_MLX_AUDIO_VERSION missing (scripts/install.sh)"
for n in base custom; do
  lv_model_ok $n && ok "model $n at its pinned commit" || fail "model $n missing or not at its pinned commit (scripts/install.sh)"
done
lv_model_ok design && ok "model design installed" || warn "model design not installed (downloaded when the owner describes a voice)"
[[ -f $LV_MODELS/SOURCE.md ]] && ok "models' SOURCE.md" || fail "models' SOURCE.md missing (scripts/install.sh writes it)"
link=$LINKDIR/local-voice
[[ -L $link && ${link:A} == ${ROOT:A}/local-voice ]] && ok "command $link" || fail "command $link not linked to this checkout (scripts/install.sh)"
if [[ -f $LV_VOICE/voice.json && -f $LV_VOICE/reference.wav ]]; then
  ok "voice: $(/usr/bin/python3 -I -c 'import json,sys;v=json.load(open(sys.argv[1]));print(v["mode"], v["detail"], v["lang"])' $LV_VOICE/voice.json 2>/dev/null)"
else soft "no voice saved yet (local-voice preset ryan, or the quest Give me a voice)"; fi
[[ -f $LV_PLIST ]] && ok "LaunchAgent $LV_AGENT" || soft "LaunchAgent $LV_AGENT missing (scripts/install.sh)"
if lv_server_ok; then ok "server answering on 127.0.0.1:$LV_PORT"
else soft "voice server not answering on 127.0.0.1:$LV_PORT ($LV_LOG$( { /usr/sbin/lsof -nP -iTCP:$LV_PORT -sTCP:LISTEN 2>/dev/null || true; } | awk 'NR==2{print "; the port is used by " $1 " pid " $2}'))"; fi
if [[ -f $LV_LOCAL_TTS_CONFIG ]]; then
  grep -q '"made_by": "local-voice"' $LV_LOCAL_TTS_CONFIG && ok "local-tts uses this voice" || warn "local-tts has its own voice block (kept as it is)"
else warn "local-tts voice block not written yet (written with the first voice)"; fi
print END
(( fails == 0 ))
