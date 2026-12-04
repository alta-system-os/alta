#!/bin/zsh
# scripts/install.sh [--dry-run] [--with-design] [--no-service] [--link-dir DIR]   (workflow local-voice)
#
# Idempotent installer of the Daemon's local voice (Apple silicon):
#   1. the engine: mlx-audio (pinned, with its server) as a uv tool, Python 3.12
#   2. the models, pinned to a Hugging Face commit, in ~/.local/share/alta/models/tts/ (+ SOURCE.md):
#      base and custom (about 4 GB); design (3.1 GB) only with --with-design or later on demand
#   3. the command: ~/.local/bin/local-voice
#   4. a first voice when there is none: the preset "ryan", in the owner's language (the owner changes it in the quest
#      "Give me a voice")
#   5. the server, kept running by a LaunchAgent on 127.0.0.1:8797 only (LOCAL_VOICE_PORT); local-tts is pointed at it
# Never deletes: a file in the way is archived to ~/.local/share/archive/<date>/local-voice/. --dry-run writes nothing.
# Exit 0 = installed (or nothing to do; also on a machine that cannot run it, with a WARN), 1 = failed, 2 = bad usage.
set -euo pipefail
ROOT=${0:A:h:h}
source $ROOT/lib.sh
LINKDIR=$HOME/.local/bin; DRY=0; DESIGN=0; SERVICE=1
while (( $# )); do
  case $1 in
    --dry-run) DRY=1 ;;
    --with-design) DESIGN=1 ;;
    --no-service) SERVICE=0 ;;
    --link-dir) shift; LINKDIR=${1:?--link-dir needs a path} ;;
    -h|--help) sed -n '2,15p' $0; exit 0 ;;
    *) print -u2 "install.sh: unknown argument $1"; exit 2 ;;
  esac
  shift
done
run() { if (( DRY )); then print "  would run: ${(q-)@}"; else "$@"; fi }
rc=0

if [[ ${ALTA_LV_PLATFORM:-$(uname -s)/$(uname -m)} != Darwin/arm64 ]]; then
  print "WARN local voice needs a Mac with Apple silicon (MLX); nothing installed on this machine"
  exit 0
fi
[[ -x $LV_UV ]] || { print "FAIL uv is missing (brew install uv); the Alta installer installs it"; exit 1; }

# 1 · engine
if lv_engine_ok; then print "KEEP mlx-audio v$LV_MLX_AUDIO_VERSION"
else
  print "INSTALL mlx-audio v$LV_MLX_AUDIO_VERSION (the voice engine, with its local server)"
  run $LV_UV tool install --python 3.12 --force "mlx-audio[server]==$LV_MLX_AUDIO_VERSION" >/dev/null || { print "FAIL mlx-audio did not install"; exit 1; }
fi

# 2 · models (the engine's own Python downloads them, at the pinned commit)
WANT=(base custom); (( DESIGN )) && WANT+=(design)
for n in $WANT; do
  e=$(lv_model $n); repo=$(lv_field $e 2); rev=$(lv_field $e 3); dir=$(lv_model_dir $n)
  if lv_model_ok $n; then print "KEEP model $n ($repo @ ${rev[1,8]})"; continue; fi
  print "DOWNLOAD model $n: $repo @ ${rev[1,8]} ($(lv_field $e 4), once)"
  (( DRY )) && continue
  mkdir -p $dir
  if HF_HUB_DISABLE_TELEMETRY=1 $(lv_python) -I -c 'import sys; from huggingface_hub import snapshot_download as s; s(sys.argv[1], revision=sys.argv[2], local_dir=sys.argv[3])' \
       $repo $rev $dir >/dev/null 2>&1 && [[ -f $dir/config.json ]]; then
    print -r -- $rev > $dir/.revision
  else
    print "FAIL model $n did not download completely: run this again (it resumes)"; rc=1
  fi
done
if (( ! DRY )); then
  mkdir -p $LV_MODELS
  { print "# Source of the voice models (workflow local-voice)\n"
    print "| model | URL at the pinned commit | role | licence |\n|---|---|---|---|"
    for e in $LV_MODEL_LIST; do print "| $(lv_field $e 2) | https://huggingface.co/$(lv_field $e 2)/tree/$(lv_field $e 3) | $(lv_field $e 5) | Apache-2.0 (Qwen3-TTS) |"; done
    print "\nEngine: mlx-audio v$LV_MLX_AUDIO_VERSION (MIT), https://github.com/Blaizzy/mlx-audio. Upstream model: https://huggingface.co/Qwen.\nDownloaded by scripts/install.sh at the pinned commit; written $(date +%F)."
  } > $LV_MODELS/SOURCE.md
fi

# 3 · command
src=$ROOT/local-voice; link=$LINKDIR/local-voice
if [[ -L $link && ${link:A} == ${src:A} ]]; then print "KEEP $link"
else
  if [[ -e $link && ! -L $link ]]; then arch=$HOME/.local/share/archive/$(date +%F)/local-voice
    print "ARCHIVE $link to $arch/"; run mkdir -p $arch; run mv $link $arch/local-voice.$(date +%H%M%S); fi
  print "LINK $link -> $src"; run mkdir -p $LINKDIR; run ln -sfn $src $link
fi

# 4 · a first voice
if [[ -f $LV_VOICE/voice.json ]]; then print "KEEP voice ($LV_VOICE/voice.json)"
elif (( DRY )); then print "  would make the first voice: local-voice preset ryan --lang $(lv_lang)"
elif lv_model_ok custom && lv_model_ok base; then
  zsh $src preset ryan --lang $(lv_lang) || { print "WARN the first voice could not be made: local-voice preset ryan"; }
else print "WARN no voice yet: the models are missing (see above)"; fi

# the saved voice and local-tts's block (when ours) follow the server's port
if [[ -f $LV_VOICE/voice.json ]] && (( ! DRY )); then
  /usr/bin/python3 -I - $LV_VOICE/voice.json $LV_LOCAL_TTS_CONFIG "http://127.0.0.1:$LV_PORT/v1" <<'PY'
import json, os, sys
vj, lt, url = sys.argv[1:]
for path, key, mine in ((vj, "server", True), (lt, "baseUrl", False)):
    try: d = json.load(open(path))
    except Exception: continue
    if (mine or d.get("made_by") == "local-voice") and d.get(key) != url:
        d[key] = url; tmp = path + ".tmp"; json.dump(d, open(tmp, "w"), ensure_ascii=False, indent=2); os.replace(tmp, path)
        print(f"UPDATE {os.path.basename(path)}: {key} {url}")
PY
fi

# 5 · server
if (( SERVICE )); then
  plist=$(cat <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$LV_AGENT</string>
  <key>ProgramArguments</key><array>
    <string>$(lv_tool_bin)/mlx_audio.server</string><string>--host</string><string>127.0.0.1</string><string>--port</string><string>$LV_PORT</string><string>--log-dir</string><string>${LV_LOG:r}</string>
  </array>
  <key>WorkingDirectory</key><string>$LV_DATA/voice-server</string>
  <key>EnvironmentVariables</key><dict><key>HF_HUB_OFFLINE</key><string>1</string><key>HF_HUB_DISABLE_TELEMETRY</key><string>1</string></dict>
  <key>RunAtLoad</key><true/><key>KeepAlive</key><true/><key>ProcessType</key><string>Background</string>
  <key>StandardOutPath</key><string>$LV_LOG</string><key>StandardErrorPath</key><string>$LV_LOG</string>
</dict></plist>
EOF
)
  if [[ -f $LV_PLIST && $(cat $LV_PLIST) == $plist ]]; then print "KEEP LaunchAgent $LV_AGENT"
  else
    print "WRITE LaunchAgent $LV_AGENT (127.0.0.1:$LV_PORT)"
    if (( ! DRY )); then mkdir -p ${LV_PLIST:h} $LV_DATA/voice-server ${LV_LOG:r} ${LV_LOG:h}; print -r -- $plist > $LV_PLIST.tmp && mv $LV_PLIST.tmp $LV_PLIST
      $LV_LAUNCHCTL bootout gui/$UID/$LV_AGENT >/dev/null 2>&1 || true; fi
  fi
  busy=$( { /usr/sbin/lsof -nP -iTCP:$LV_PORT -sTCP:LISTEN 2>/dev/null || true; } | awk 'NR==2{print $1 " pid " $2}')
  [[ -n $busy ]] && ! lv_server_ok && print "WARN port $LV_PORT is used by $busy: set LOCAL_VOICE_PORT to a free port and run this again"
  if $LV_LAUNCHCTL print gui/$UID/$LV_AGENT >/dev/null 2>&1; then print "KEEP server loaded"
  else print "LOAD server"; run $LV_LAUNCHCTL bootstrap gui/$UID $LV_PLIST || { print "FAIL the server did not load ($LV_LOG)"; rc=1; }; fi
fi
exit $rc
