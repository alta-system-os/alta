#!/usr/bin/env python3
"""Refresh/check the self-contained curl installer payload (no first-boot repo access)."""
import base64
import gzip
import json
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[2]
FILES = ['install/onboarding/server.py', 'install/onboarding/BOOTSTRAP.md', 'install/onboarding/journey/index.html',
         'apps/onboarding/main.cjs', 'apps/onboarding/package.json',
         'apps/onboarding/launch.sh', 'apps/onboarding/icon.png']
# Narration, when generated (journey/gen-voice.sh). Without it the journey shows timed subtitles.
FILES += sorted(str(v.relative_to(ROOT)) for v in (ROOT / 'install/onboarding/journey/voice').glob('n[0-9][0-9].mp3'))
data = {p: base64.b64encode((ROOT / p).read_bytes()).decode() for p in FILES}
payload = base64.b64encode(gzip.compress(json.dumps(data, sort_keys=True).encode(), mtime=0)).decode()
installer = ROOT / 'install.sh'
s = installer.read_text()
start, end = '# BEGIN GENERATED WELCOME PAYLOAD', '# END GENERATED WELCOME PAYLOAD'
a, b = s.index(start), s.index(end) + len(end)
block = start + "\nWELCOME_PAYLOAD='" + payload + "'\n" + end
if '--check' in sys.argv:
    if s[a:b] != block:
        sys.exit('Welcome payload stale: python3 install/onboarding/embed.py')
    print('OK welcome payload matches sources')
else:
    installer.write_text(s[:a] + block + s[b:])
