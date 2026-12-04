# lib.sh: shared settings of the local-voice workflow (sourced by scripts/install.sh, scripts/check.sh, local-voice).
# Everything is pinned here: the engine version, each model's Hugging Face commit, the port. Change them here only.
LV_MLX_AUDIO_VERSION=0.6.9
LV_PORT=${LOCAL_VOICE_PORT:-8797}                      # its own port (8791, local-tts's default, is often taken); local-tts gets it in its voice block
LV_DATA=${LOCAL_VOICE_DATA:-$HOME/.local/share/alta}
LV_MODELS=$LV_DATA/models/tts
LV_VOICE=$LV_DATA/voice                                 # voice.json + reference.wav: the Daemon's voice
LV_AGENT=ai.altasystem.local-voice
LV_PLIST=$HOME/Library/LaunchAgents/$LV_AGENT.plist
LV_LOG=$HOME/Library/Logs/alta-local-voice.log
LV_LOCAL_TTS_CONFIG=${XDG_CONFIG_HOME:-$HOME/.config}/local-tts/config.json

# name|Hugging Face repo|commit|size|role. "base" speaks every line with the saved reference voice (cloning);
# "custom" holds the preset voices (to make a reference or preview one); "design" makes a voice from a description.
LV_MODEL_LIST=(
  "base|mlx-community/Qwen3-TTS-12Hz-0.6B-Base-8bit|50f45ef0047cde7e84c2ef04326acb8ada2436a7|2.0 GB|speaks with the saved voice"
  "custom|mlx-community/Qwen3-TTS-12Hz-0.6B-CustomVoice-8bit|049ef77fe8816b536193c0c25f9a214d17921282|2.0 GB|preset voices"
  "design|mlx-community/Qwen3-TTS-12Hz-1.7B-VoiceDesign-8bit|f90d617701d9f7f4ca499291e0b57f2b3c2fd2ee|3.1 GB|a voice from a description (downloaded on demand)"
)
LV_PRESETS=(ryan aiden eric dylan serena vivian uncle_fu ono_anna sohee)

# overridable commands (tests)
LV_UV=${ALTA_UV:-$(command -v uv || print /opt/homebrew/bin/uv)}
LV_LAUNCHCTL=${ALTA_LAUNCHCTL:-/bin/launchctl}
LV_FFMPEG=${ALTA_FFMPEG:-$(command -v ffmpeg || print /opt/homebrew/bin/ffmpeg)}

lv_field() { print -r -- ${${(s:|:)1}[$2]}; }                 # lv_field "<entry>" <n>
lv_model() { local e; for e in $LV_MODEL_LIST; do [[ $(lv_field $e 1) == $1 ]] && { print -r -- $e; return 0; }; done; return 1; }
lv_model_dir() { print -r -- $LV_MODELS/${$(lv_field "$(lv_model $1)" 2):t}; }
lv_model_ok() { local d=$(lv_model_dir $1); [[ -f $d/config.json && $(cat $d/.revision 2>/dev/null) == $(lv_field "$(lv_model $1)" 3) ]]; }
lv_tool_bin() { print -r -- ${ALTA_LV_BIN:-$($LV_UV tool dir 2>/dev/null)/mlx-audio/bin}; }
lv_python() { print -r -- $(lv_tool_bin)/python; }
lv_gen() { print -r -- ${ALTA_TTS_GEN:-$(lv_tool_bin)/mlx_audio.tts.generate}; }
# the voice server answers, and it is a TTS server (another app on the port answers too, with something else)
lv_server_ok() { curl -s -m 2 http://127.0.0.1:$LV_PORT/v1/models 2>/dev/null | grep -q '"object"[[:space:]]*:[[:space:]]*"list"'; }
lv_engine_ok() { $LV_UV tool list 2>/dev/null | grep -q "^mlx-audio v$LV_MLX_AUDIO_VERSION\$"; }

# the owner's language (onboarding answers), as a two-letter code; English by default
lv_lang() {
  local l=$(sed -nE 's/.*"language"[[:space:]]*:[[:space:]]*"([^"]*)".*/\1/p' ${ALTA_ANSWERS:-$HOME/.config/alta/onboarding.json} 2>/dev/null | head -1)
  case ${l:l} in fr*|fran*) print fr ;; es*|spa*) print es ;; de*|ger*|deu*) print de ;; it*) print it ;; pt*|por*) print pt ;; *) print en ;; esac
}
# the sentence a reference voice says (and the owner reads when cloning): known word for word, so the voice never drifts
lv_ref_text() {
  case $1 in
    fr) print -r -- "Bonjour. Je suis ton Daemon. À partir de maintenant, c'est avec cette voix que je te parle." ;;
    es) print -r -- "Hola. Soy tu Daemon. A partir de ahora, esta es la voz con la que te hablo." ;;
    de) print -r -- "Hallo. Ich bin dein Daemon. Ab jetzt spreche ich mit dieser Stimme zu dir." ;;
    *)  print -r -- "Hello. I'm your Daemon. From now on, this is the voice I use to talk to you." ;;
  esac
}
