#!/usr/bin/env python3
"""sunrise.py [YYYY-MM-DD]  -> sunrise/sunset for that date at the owner's current place.
Default date: the next wake-up (today before noon local time, else tomorrow).
Place: the phone's location via `openclaw nodes location get --node <node>` when a node is configured, else the
cached place file {"name","lat","lon","tz"} (default ~/.local/share/bedtime-briefing/location.json, override
SUNRISE_LOCATION). A phone fix refreshes that cache, so the next background run reuses it.
Node: SUNRISE_NODE, else the owner's param `node` (`alta-hook param sunrise node`, set in overlays/sunrise/hooks.toml
of the owner's core repo), else none (cache only). Time zone of the output: the place's "tz", else local time.
NOAA algorithm, no dependencies.
Prints one line: SUNRISE <date> <HH:MM> sunset <HH:MM> place=<name> source=<phone|config>  (or SUNRISE_UNKNOWN <reason>)."""
import json, math, os, re, shutil, subprocess, sys, datetime as dt
from zoneinfo import ZoneInfo

CFG = os.path.expanduser(os.environ.get("SUNRISE_LOCATION") or "~/.local/share/bedtime-briefing/location.json")
HERE = os.path.dirname(os.path.realpath(__file__))


def node_id():
    n = os.environ.get("SUNRISE_NODE")
    if n is None:
        hook = shutil.which("alta-hook") or os.path.expanduser("~/.local/bin/alta-hook")
        n = ""
        if os.access(hook, os.X_OK):
            try:   # this clone's parent dir lets alta-hook find module.toml (declared params) wherever it is installed
                env = dict(os.environ, ALTA_TOOL_DIRS=os.path.dirname(HERE))
                n = subprocess.run([hook, "param", "sunrise", "node"], capture_output=True, text=True,
                                   timeout=20, env=env).stdout.strip()
            except Exception:
                n = ""
    return n if re.fullmatch(r"[0-9A-Za-z_.:-]{1,128}", n or "") else ""


def local_tz():
    return dt.datetime.now().astimezone().tzinfo


def zone(name):
    try:
        return ZoneInfo(name) if name else local_tz()
    except Exception:
        return local_tz()


def place():
    cfg = json.load(open(CFG)) if os.path.exists(CFG) else {}
    node = node_id()
    if node:
        try:
            p = subprocess.run(["openclaw", "nodes", "location", "get", "--node", node, "--json"],
                               capture_output=True, text=True, timeout=60)
            d = json.loads(p.stdout); loc = d.get("location", d)
            lat = loc.get("lat", loc.get("latitude")); lon = loc.get("lon", loc.get("lng", loc.get("longitude")))
            if lat is not None and lon is not None:
                fix = {"name": "last phone fix", "lat": round(float(lat), 3), "lon": round(float(lon), 3)}
                if cfg.get("tz"):
                    fix["tz"] = cfg["tz"]
                os.makedirs(os.path.dirname(CFG), exist_ok=True)
                json.dump(fix, open(CFG, "w"))  # cache: next background run reuses it
                return float(lat), float(lon), cfg.get("tz", ""), "current position", "phone"
        except Exception:
            pass
    if cfg:
        return float(cfg["lat"]), float(cfg["lon"]), cfg.get("tz", ""), cfg.get("name", "?"), "config"
    return None


def sun_utc(day, lat, lon, rising):
    n = day.timetuple().tm_yday
    for _ in range(2):
        g = 2 * math.pi / 365 * (n - 1 + 0.5)
        eq = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g) - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
        dec = 0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g) + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g)
        c = (math.cos(math.radians(90.833)) / (math.cos(math.radians(lat)) * math.cos(dec)) - math.tan(math.radians(lat)) * math.tan(dec))
        if abs(c) > 1:
            return None
        ha = math.degrees(math.acos(c))
        mins = 720 - 4 * (lon + (ha if rising else -ha)) - eq
    return dt.datetime.combine(day, dt.time(0), dt.timezone.utc) + dt.timedelta(minutes=mins)


def main():
    now = dt.datetime.now().astimezone()
    day = dt.date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else now.date() + dt.timedelta(days=0 if now.hour < 12 else 1)  # after midnight, the next wake-up is today
    p = place()
    if not p:
        print("SUNRISE_UNKNOWN no location (no phone node configured or no fix, and no location file)")
        return 0   # exit 0 on every SUNRISE_UNKNOWN line: callers show the line as is
    lat, lon, tz, name, src = p
    r, s = sun_utc(day, lat, lon, True), sun_utc(day, lat, lon, False)
    if not r:
        print("SUNRISE_UNKNOWN polar day/night")
        return 0
    z = zone(tz)
    print(f"SUNRISE {day} {r.astimezone(z):%H:%M} sunset {s.astimezone(z):%H:%M} place={name} source={src}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
