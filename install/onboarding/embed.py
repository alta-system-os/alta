#!/usr/bin/env python3
"""Refresh/check the self-contained curl installer payload (no first-boot repo access)."""
import base64
import gzip
import json
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[2]
FILES = ['install/onboarding/server.py', 'install/onboarding/qr.py', 'install/onboarding/BOOTSTRAP.md', 'install/onboarding/journey/index.html',
         'install/onboarding/app/app.html',
         'apps/onboarding/main.cjs', 'apps/onboarding/package.json',
         'apps/onboarding/launch.sh', 'apps/onboarding/icon.png']
# Voice lines, per section (journey/SCRIPT.md "## Narration" / "## Questions" / "## Team", each with its own voice in
# gen-voice.sh). A line without a file plays as timed subtitles. Only ids listed in SCRIPT.md are embedded, so a
# stray file from another voice/section never ships.
JOURNEY = ROOT / 'install/onboarding/journey'
def script_sections():
    sections, cur = {}, None
    for line in (JOURNEY / 'SCRIPT.md').read_text().splitlines():
        if line.startswith('## '):
            cur = line[3:].strip().lower()
            continue
        parts = [x.strip() for x in line.strip().strip('|').split('|')]
        if cur in ('narration', 'questions', 'team') and len(parts) == 2 and parts[0][:1] in ('n', 't') and parts[0][1:].isdigit():
            sections.setdefault(cur, []).append(parts[0])
    return sections
SECTIONS = script_sections()
for name, ids in sorted(SECTIONS.items()):
    have = [i for i in ids if (JOURNEY / 'voice' / (i + '.mp3')).is_file()]
    FILES += ['install/onboarding/journey/voice/%s.mp3' % i for i in have]
    print('%s: %d/%d voice lines embedded' % (name, len(have), len(ids)), file=sys.stderr)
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
