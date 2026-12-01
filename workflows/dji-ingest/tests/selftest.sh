#!/bin/zsh
# tests/selftest.sh: install.sh, check.sh and an import from a fake card (fake ffmpeg, fake WhisperX), in a temp HOME
# (no network, never touches ~/.local, /Volumes or the real data collection).
set -uo pipefail
ROOT=${0:A:h:h}
T=$(mktemp -d /tmp/dji-ingest-selftest.XXXXXX); T=${T:A}
trap 'rm -rf $T' EXIT
pass=0; failn=0
t() { local name=$1; shift; if "$@" >$T/out 2>&1; then pass=$((pass+1)); print "ok   $name"; else failn=$((failn+1)); print "FAIL $name"; sed 's/^/     /' $T/out; fi }
not() { ! "$@"; }
H=$T/home; mkdir -p $H
FAKE=$T/fakebin; mkdir -p $FAKE
# fake ffmpeg: writes its last argument (the output file)
print '#!/bin/sh\nfor a; do out=$a; done\necho audio > "$out"' > $FAKE/ffmpeg
# fake whisperx: exit code from $T/wxrc (default 0); 75 once when $T/preempt exists
cat > $FAKE/wx <<EOF
#!/bin/sh
[ "\$WX_PRIORITY" = batch ] || exit 9
if [ -f $T/preempt ]; then rm $T/preempt; exit 75; fi
rc=\$(cat $T/wxrc 2>/dev/null || echo 0); [ "\$rc" = 0 ] && echo "words of \$(basename "\$1")"; exit \$rc
EOF
chmod +x $FAKE/ffmpeg $FAKE/wx
ENVS=(HOME=$H PATH=$FAKE:/usr/bin:/bin WHISPERX_CMD=$FAKE/wx ALTA_DATA_COLLECTION=$T/dc DJI_VOLUMES=$T/vol DJI_AUTO_LOCK=$T/lock DJI_WX_RETRY_SLEEP=0)
inst() { env $ENVS zsh $ROOT/scripts/install.sh "$@"; }
chk() { env $ENVS zsh $ROOT/scripts/check.sh "$@"; }
L1=$H/.local/bin/dji-ingest.sh; L2=$H/.local/bin/dji-auto.sh

t "check fails on an empty HOME" not chk
t "install links both commands and exits 0 (fake ffmpeg present)" eval 'inst && [[ ${L1:A} == $ROOT/dji-ingest.sh && ${L2:A} == $ROOT/dji-auto.sh ]]'
t "install again: KEEP twice (idempotent)" eval 'out=$(inst) && [[ $(print -r -- $out | grep -c ^KEEP\ $H) == 2 ]]'
mkdir -p $T/dc/dji
t "check passes once installed (whisperx and data dir present)" chk
mkdir -p $T/os/tools/dji-ingest && cp $ROOT/dji-*.sh $T/os/tools/dji-ingest/ && ln -sfn $T/os/tools/dji-ingest/dji-auto.sh $L2
t "check WARNs (exit 0) on a pre-extraction link" eval 'out=$(chk) && [[ $out == *"WARN"*"pre-extraction"* ]]'
t "install re-points it" eval 'out=$(inst) && [[ $out == *RELINK* && ${L2:A} == $ROOT/dji-auto.sh ]]'
rm $T/os/tools/dji-ingest/dji-auto.sh; ln -sfn $T/os/tools/dji-ingest/dji-auto.sh $L2
t "check FAILs on a dangling link (copy removed at merge)" not chk
inst >/dev/null
t "check FAILs without the whisperx tool" eval 'out=$(env $ENVS WHISPERX_CMD=$T/none zsh $ROOT/scripts/check.sh); [[ $? -ne 0 && $out == *"tool whisperx missing"* ]]'

# import: two clips of 2026-11-20, one of another day, one sidecar
C=$T/vol/CARD/DCIM/DJI_001; mkdir -p $C
print a > $C/DJI_20261120093000_0001_D.MP4; print b > $C/DJI_20261120100000_0002_D.MP4
print c > $C/DJI_20261121080000_0003_D.MP4; print d > $C/DJI_20261120093000_0001_D.LRF
D=$T/dc/dji/2026/2026-11-20
auto() { env $ENVS zsh $L2 "$@"; }
t "dji-ingest copies only that day's MP4s and extracts audio" eval 'out=$(env $ENVS zsh $L1 2026-11-20) && [[ $(print -r -- $out | grep -c "^CLIP .* pending$") == 2 && ! -e $D/DJI_20261120093000_0001_D.LRF && ! -e $D/DJI_20261121080000_0003_D.MP4 && -s $D/DJI_20261120093000_0001_D.m4a ]]'
t "a Plaud pair marks the clip done" eval 'print x > $D/DJI_20261120093000_0001_D.transcript.md; print y > $D/DJI_20261120093000_0001_D.summary.md; out=$(env $ENVS zsh $L1 2026-11-20) && [[ $out == *"0001_D.m4a done"* ]]'
touch $T/preempt
t "dji-auto transcribes both clips, retrying a preempted run" eval 'out=$(auto 2026-11-20) && [[ $out == *WXRETRY* && $out == *"END 2 0"* && -s $D/DJI_20261120100000_0002_D.whisperx.md ]]'
t "transcript has the header and the text" eval 'grep -q "^# Transcript DJI_20261120100000_0002_D" $D/DJI_20261120100000_0002_D.whisperx.md && grep -q "words of DJI_20261120100000_0002_D.m4a" $D/DJI_20261120100000_0002_D.whisperx.md'
t "second run SKIPs (idempotent)" eval 'out=$(auto 2026-11-20) && [[ $out == *"END 0 0"* && $(print -r -- $out | grep -c ^SKIP) == 2 ]]'
print 1 > $T/wxrc
t "a WhisperX failure gives WXFAIL and END 0 1" eval 'out=$(auto 2026-11-21) && [[ $out == *WXFAIL* && $out == *"END 0 1"* ]]'
mkdir $T/lock
t "a held lock gives BUSY and exit 0" eval 'out=$(auto 2026-11-21) && [[ $out == BUSY* ]]'
rmdir $T/lock
t "no card: processes already-copied files only" eval 'out=$(env $ENVS DJI_VOLUMES=$T/empty zsh $L1 2026-11-20) && [[ $out == "VOLUME none"* ]]'
print "selftest: $pass passed, $failn failed"
(( failn == 0 ))
