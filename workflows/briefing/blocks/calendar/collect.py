#!/usr/bin/env -S /usr/bin/python3 -I
"""calendar block (needs_llm): asks Claude Code with only the read connector, as the live collect does. Refuses to run when
BRIEF_NO_LLM=1 (the composer sets it in the shadow step). Read-only.
First choice: alta-google (package google), direct to Google, no LLM, any model. The connector is the fallback."""
import argparse, json, os, shutil, subprocess, sys

a = argparse.ArgumentParser()
a.add_argument("--date", required=True); a.add_argument("--owner", default=""); a.add_argument("--params-json", default="{}")
o = a.parse_args()

ag = shutil.which("alta-google") or os.path.expanduser("~/.local/bin/alta-google")
if os.access(ag, os.X_OK):
    try:
        r = subprocess.run([ag, "events", "--days", "1", "--json"], capture_output=True, text=True, timeout=50, stdin=subprocess.DEVNULL)
        if r.returncode == 0:
            items = [{"text": (x["start"][11:16] + "-" + x["end"][11:16] if not x["all_day"] else "all day") + " " + x["title"] + (f" [{x['calendar']}]" if x["calendar"] else "")} for x in json.loads(r.stdout)][:20]
            print(json.dumps({"items": items}, ensure_ascii=False))
            sys.exit(0 if items else 2)
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        pass   # not connected or failed: the connector below
if os.environ.get("BRIEF_NO_LLM") == "1":
    print("needs_llm block refused: BRIEF_NO_LLM=1", file=sys.stderr); sys.exit(3)
cl = shutil.which("claude")
if not cl:
    print("claude not installed", file=sys.stderr); sys.exit(1)
hk = os.environ.get("ALTA_HOOK") or "alta-hook"
par = lambda n: subprocess.run([hk, "param", "briefing", n], capture_output=True, text=True, timeout=10).stdout.strip()
ask = "List today's calendar events in {tz} time, one per line as 'HH:MM-HH:MM title', or the single word NO_CALENDAR if no calendar tool exists. Do not modify anything. Plain text, {lang}, no preamble.".replace("{tz}", par("timezone") or "local").replace("{lang}", par("language") or "English")
r = subprocess.run([cl, "-p", ask, "--allowedTools", "mcp__claude_ai_Google_Calendar__*"], capture_output=True, text=True, timeout=55,
                   stdin=subprocess.DEVNULL, cwd="/tmp")
if r.returncode != 0:
    print("claude failed", file=sys.stderr); sys.exit(1)
items = [{"text": l.strip()} for l in r.stdout.splitlines() if l.strip()][:20]
print(json.dumps({"items": items}, ensure_ascii=False))
sys.exit(0 if items else 2)
