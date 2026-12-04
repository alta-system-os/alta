#!/bin/zsh
# tests/selftest.sh: install.sh, check.sh and local-voice in a temp HOME with a fake uv, a fake voice engine and a fake
# launchctl (no network, no model download, never touches the real ~/.local or LaunchAgents).
set -uo pipefail
ROOT=${0:A:h:h}
T=$(mktemp -d /tmp/local-voice-selftest.XXXXXX); T=${T:A}
trap 'rm -rf $T' EXIT
GIT0=$(git -C $ROOT status --porcelain --untracked-files=all -- . 2>/dev/null)
cd $T   # every relative path a fake might write lands in the temp dir, never in the checkout
pass=0; failn=0
t() { local name=$1; shift; if "$@" >$T/out 2>&1; then pass=$((pass+1)); print "ok   $name"; else failn=$((failn+1)); print "FAIL $name"; sed 's/^/     /' $T/out; fi }
not() { ! "$@"; }
H=$T/home; mkdir -p $H/.config/alta; B=$T/toolbin; F=$T/fakebin; mkdir -p $B $F
print '{"language": "French"}' > $H/.config/alta/onboarding.json
# fake uv: "tool list" shows mlx-audio once installed; "tool install" records and marks it; "tool dir" points at $T/tools
print -r -- "#!/bin/sh
case \"\$1 \$2\" in
  'tool list') [ -f $T/installed ] && echo 'mlx-audio v0.6.9'; exit 0 ;;
  'tool dir') echo $T/tools; exit 0 ;;
  'tool install') echo \"\$*\" >> $T/uv.log; touch $T/installed; exit 0 ;;
esac; exit 1" > $F/uv
mkdir -p $T/tools/mlx-audio/bin
# fake python of the engine: snapshot_download writes config.json into local_dir (argv 4); counts downloads
print -r -- "#!/bin/sh
[ \"\$1\" = -I ] && shift; shift 2; echo \"\$1 \$2\" >> $T/dl.log; case \"\$3\" in /*) ;; *) echo \"relative local_dir \$3\" >&2; exit 9 ;; esac; mkdir -p \"\$3\"; echo '{}' > \"\$3/config.json\"; exit 0" > $T/tools/mlx-audio/bin/python
# fake engine: writes <output_path>/<prefix>_000.wav and records its args
print -r -- "#!/bin/sh
echo \"\$*\" >> $T/gen.log; out=; pre=
while [ \$# -gt 0 ]; do case \$1 in --output_path) out=\$2 ;; --file_prefix) pre=\$2 ;; esac; shift; done
printf 'RIFFfake' > \"\$out/\${pre}_000.wav\"" > $T/tools/mlx-audio/bin/mlx_audio.tts.generate
print -r -- "#!/bin/sh
echo \"\$*\" >> $T/lc.log; [ \"\$1\" = print ] && [ -f $T/loaded ] && exit 0; [ \"\$1\" = bootstrap ] && touch $T/loaded; [ \"\$1\" = print ] && exit 1; exit 0" > $F/launchctl
print -r -- "#!/bin/sh
for a; do o=\$a; done; cp \"\$4\" \"\$o\" 2>/dev/null || printf 'x' > \"\$o\"" > $F/ffmpeg
chmod +x $F/* $T/tools/mlx-audio/bin/*
ENVS=(HOME=$H PATH=$F:/usr/bin:/bin ALTA_UV=$F/uv ALTA_LAUNCHCTL=$F/launchctl ALTA_FFMPEG=$F/ffmpeg ALTA_LV_PLATFORM=Darwin/arm64 LOCAL_VOICE_PORT=1)
inst() { env $ENVS zsh $ROOT/scripts/install.sh "$@"; }
chk() { env $ENVS zsh $ROOT/scripts/check.sh "$@"; }
lv() { env $ENVS zsh $ROOT/local-voice "$@"; }
V=$H/.local/share/alta/voice

t "not Apple silicon: WARN, nothing installed, exit 0" eval 'out=$(env $ENVS ALTA_LV_PLATFORM=Linux/x86_64 zsh $ROOT/scripts/install.sh) && [[ $out == *WARN*"Apple silicon"* && ! -e $T/installed ]]'
t "dry run writes nothing" eval 'out=$(inst --dry-run) && [[ $out == *"would run"* && ! -e $T/installed && ! -d $H/.local ]]'
t "check fails before install" not chk
t "install: engine pinned, base + custom downloaded at their commits, design not" eval 'inst && grep -q "mlx-audio\[server\]==0.6.9" $T/uv.log && [[ $(wc -l < $T/dl.log) -eq 2 ]] && grep -q "0.6B-Base-8bit 50f45ef" $T/dl.log && ! grep -q VoiceDesign $T/dl.log'
t "install: SOURCE.md, the command linked, LaunchAgent on 127.0.0.1 loaded" eval 'grep -q "huggingface.co/mlx-community/Qwen3-TTS-12Hz-0.6B-Base-8bit/tree/50f45ef0047cde7e84c2ef04326acb8ada2436a7" $H/.local/share/alta/models/tts/SOURCE.md && [[ -L $H/.local/bin/local-voice ]] && grep -q "<string>127.0.0.1</string>" $H/Library/LaunchAgents/ai.altasystem.local-voice.plist && grep -q "<key>WorkingDirectory</key>" $H/Library/LaunchAgents/ai.altasystem.local-voice.plist && [[ -d $H/.local/share/alta/voice-server ]] && [[ -f $T/loaded ]]'
t "install: a first voice, preset ryan, in French (onboarding language)" eval 'grep -q "\"detail\": \"ryan\"" $V/voice.json && grep -q "\"lang\": \"fr\"" $V/voice.json && grep -q "voice ryan" $T/gen.log && grep -q "c.est avec cette voix" $V/voice.json'
t "install: local-tts voice block written (it had none)" eval 'grep -q "\"made_by\": \"local-voice\"" $H/.config/local-tts/config.json'
: > $T/dl.log; : > $T/uv.log
t "install again: nothing downloaded, the voice kept" eval 'out=$(inst) && [[ ! -s $T/dl.log && ! -s $T/uv.log && $out == *"KEEP voice"* ]]'
t "check passes (install-only), WARN design" eval 'out=$(chk --install-only) && [[ $out == *"WARN  model design"* ]]'
t "design without its model: clear refusal" eval 'out=$(lv design "warm" 2>&1); [[ $? -ne 0 && $out == *"--with-design"* ]]'
inst --with-design >/dev/null
t "design: the old voice archived, the new one saved" eval 'lv design "a warm calm voice" && grep -q "\"mode\": \"design\"" $V/voice.json && ls $H/.local/share/archive/*/voice/reference.*.wav >/dev/null'
print '{"baseUrl": "http://x", "model": "mine"}' > $H/.config/local-tts/config.json
t "a local-tts block the owner wrote is kept" eval 'lv preset aiden && grep -q mine $H/.config/local-tts/config.json && grep -q "\"detail\": \"aiden\"" $V/voice.json'
print 'rec' > $T/me.m4a
t "clone: a recording becomes the voice, with the reference sentence" eval 'lv clone $T/me.m4a && grep -q "\"mode\": \"clone\"" $V/voice.json && grep -q "Je suis ton Daemon" $V/voice.json'
t "unknown preset refused" not lv preset nobody
t "say: no server, the engine speaks with the saved reference" eval 'lv say "Bonjour" $T/l.wav && [[ -f $T/l.wav ]] && tail -1 $T/gen.log | grep -q -- "--ref_audio $V/reference.wav"'
t "nothing was written inside the checkout" eval '[[ $(git -C $ROOT status --porcelain --untracked-files=all -- . 2>/dev/null) == $GIT0 ]]'
print "local-voice selftest: $pass passed, $failn failed"
(( failn == 0 ))
