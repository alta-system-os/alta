#!/bin/bash
# The Alta window opens early in the install, before OpenClaw and the agents exist. Its server must notice them once the
# installer has set them up: chat on, agents awake, without restarting the app. Real server, temp HOME, a stand-in
# openclaw that appears mid-run; nothing real is called.
set -euo pipefail
cd "$(dirname "$0")/../.."
python3 - <<'PY'
import http.cookiejar, json, os, pathlib, subprocess, tempfile, time, urllib.request
root = pathlib.Path.cwd()
with tempfile.TemporaryDirectory() as tmp:
    t = pathlib.Path(tmp); home = t / 'home'; (home / '.openclaw/bin').mkdir(parents=True); ready = t / 'ready.json'
    env = dict(os.environ, HOME=str(home), PATH='/usr/bin:/bin', ALTA_RECHECK_SECONDS='0.2')
    proc = subprocess.Popen(['python3', str(root / 'install/onboarding/server.py'), '--page', str(root / 'install/onboarding/journey/index.html'),
                             '--ready', str(ready), '--answers', str(t / 'a.json'), '--state', str(t / 's.json'), '--chats', str(t / 'c.json'),
                             '--status', str(t / 'status'), '--idle-timeout', '30'], env=env)
    try:
        for _ in range(200):
            if ready.exists(): break
            time.sleep(.03)
        url = json.loads(ready.read_text())['url']; origin = url.split('/?')[0]
        op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())); op.open(url).read()
        def system():
            return json.loads(op.open(urllib.request.Request(origin + '/api/system', headers={'Origin': origin})).read())
        time.sleep(.5); s = system()
        assert s['chat'] == 'off' and not any(s['agents'].values()), s
        # the installer sets OpenClaw up and creates the five agents
        oc = home / '.openclaw/bin/openclaw'
        oc.write_text('#!/bin/bash\ncase "$1 $2" in "agents list") echo \'[{"id":"main"},{"id":"architect"},{"id":"operator"},{"id":"reviewer"},{"id":"guardian"}]\' ;; *) exit 1 ;; esac\n')
        oc.chmod(0o755)
        for _ in range(50):
            s = system()
            if s['chat'] == 'openclaw' and s['agents'] and all(s['agents'].values()): break
            time.sleep(.2)
        assert s['chat'] == 'openclaw' and all(s['agents'].values()), s
        print('PASS recheck: chat off and no agents at first; once OpenClaw and the agents exist, chat on and all five awake, no restart')
    finally:
        proc.terminate(); proc.wait(5)
PY
