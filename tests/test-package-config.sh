#!/bin/zsh
# scripts/install/package-config (card 047c6dae): check FAILs on a HOME without the package configs, apply writes them,
# check then passes, and the effective settings are the old catalogue copies' (data_collection root, memory guard,
# openclaw.json voice). Temp HOME, no network.
set -u
REPO=${0:A:h:h}; PC=$REPO/scripts/install/package-config
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
mkdir -p $T/.openclaw $T/.local/bin
print -r -- '{"tts":{"providers":{"openai":{"baseUrl":"http://127.0.0.1:8791/v1","model":"m","extraBody":{"ref_audio":"/r.wav","ref_text":"t","lang_code":"french"}}}}}' > $T/.openclaw/openclaw.json
print '#!/bin/sh' > $T/.local/bin/gbrain-local-defer.sh; chmod +x $T/.local/bin/gbrain-local-defer.sh
run() { env -i HOME=$T PATH=/usr/bin:/bin ALTA_OS_REPO=$REPO /usr/bin/env python3 -I $PC "$@" 2>&1; }
fail=0; ok() { print "PASS $1"; }; ko() { print "FAIL $1"; fail=1; }
out=$(run check); [[ $? -ne 0 && $out == *"FAIL plaud-pull"*missing* && $out == *"FAIL whisperx"* && $out == *"FAIL local-tts"* ]] && ok "check fails when configs are missing" || ko "check on empty HOME: $out"
run apply >/dev/null && ok "apply" || ko "apply"
out=$(run check); [[ $? -eq 0 ]] && ok "check passes after apply" || ko "check after apply: $out"
out=$(run print)
[[ $out == *"plaud-pull PLAUD_PULL_ROOT = $T/alta_system/data_collection"* ]] && ok "plaud root = data_collection" || ko "plaud root: $out"
[[ $out == *"whisperx WHISPERX_HOOK = $T/.local/bin/gbrain-local-defer.sh"* ]] && ok "whisperx memory guard" || ko "whisperx hook: $out"
[[ $out == *"local-tts model = m"* && $out == *"lang_code = french"* ]] && ok "tts voice from openclaw.json" || ko "tts: $out"
print 'PLAUD_PULL_ROOT=/elsewhere' > $T/.config/plaud-pull/config
out=$(run check plaud-pull); [[ $? -ne 0 && $out == *differs* ]] && ok "check fails on a drifted config" || ko "drift: $out"
exit $fail
