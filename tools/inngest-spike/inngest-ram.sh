#!/bin/zsh
# inngest-ram.sh sample | summary [--days N]      (Alta Inngest spike: one-week RAM measurement)
#
# sample   append one row to ~/.local/share/inngest-spike/ram.csv:
#            ts_utc,inngest_rss_mb,worker_rss_mb,mem_free_pct
#          inngest = RSS of the `inngest start` process(es), worker = the node spike worker (0 when not running),
#          mem_free_pct = "System-wide memory free percentage" from memory_pressure. Run every 15 min by the
#          LaunchAgent ai.altasystem.inngest-ram.
# summary  median / p95 / max per column over the last N days (default 7) of ram.csv. Read-only.
# INNGEST_SPIKE_STATE overrides the state dir (tests); INNGEST_RAM_PS / INNGEST_RAM_MP override ps / memory_pressure.
set -uo pipefail
STATE=${INNGEST_SPIKE_STATE:-$HOME/.local/share/inngest-spike}
CSV=$STATE/ram.csv
PS=${INNGEST_RAM_PS:-/bin/ps}
MP=${INNGEST_RAM_MP:-/usr/bin/memory_pressure}

rss_mb() {  # $1 = awk regex on the command line; sums RSS (KiB) of matching processes
  $PS -axo rss=,command= | awk -v re="$1" '$0 ~ re && $0 !~ /awk|inngest-ram/ {s+=$1} END {printf "%.1f", s/1024}'
}

case ${1:-} in
  sample)
    mkdir -p -m 700 $STATE
    [[ -f $CSV ]] || print "ts_utc,inngest_rss_mb,worker_rss_mb,mem_free_pct" > $CSV
    inn=$(rss_mb '/inngest-spike/bin/inngest start|/bin/inngest start')
    wrk=$(rss_mb 'node .*src/main\.ts')
    free=$($MP -Q 2>/dev/null | sed -nE 's/.*free percentage: ([0-9]+)%.*/\1/p')
    print "$(date -u +%Y-%m-%dT%H:%M:%SZ),$inn,$wrk,${free:-}" >> $CSV
    print "OK sample inngest=${inn}MB worker=${wrk}MB free=${free:-?}%"
    ;;
  summary)
    days=7
    [[ ${2:-} == --days ]] && days=${3:?--days needs N}
    [[ -f $CSV ]] || { print "FAIL no samples yet ($CSV)"; exit 1; }
    since=$(date -u -v-${days}d +%Y-%m-%dT%H:%M:%SZ)
    /opt/homebrew/bin/python3 -I - "$CSV" "$since" <<'PY'
import csv, sys
rows = [r for r in csv.DictReader(open(sys.argv[1])) if r["ts_utc"] >= sys.argv[2]]
if not rows:
    print("FAIL no samples in the window"); sys.exit(1)
print(f"samples {len(rows)} from {rows[0]['ts_utc']} to {rows[-1]['ts_utc']}")
for col in ("inngest_rss_mb", "worker_rss_mb", "mem_free_pct"):
    v = sorted(float(r[col]) for r in rows if r[col] not in ("", None))
    if not v:
        print(f"{col}: no data"); continue
    q = lambda p: v[min(len(v) - 1, int(round(p * (len(v) - 1))))]
    print(f"{col}: median {q(0.5):.1f} p95 {q(0.95):.1f} max {v[-1]:.1f} min {v[0]:.1f}")
print("OK summary")
PY
    ;;
  *) sed -n '2,12p' $0; exit 2 ;;
esac
