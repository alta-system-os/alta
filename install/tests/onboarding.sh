#!/bin/bash
# Real stdlib server, temp HOME; no owner state, network downloads or app launch.
set -euo pipefail
cd "$(dirname "$0")/../.."
python3 install/onboarding/embed.py --check
python3 - <<'PY'
import http.cookiejar, importlib.util, json, os, pathlib, signal, subprocess, tempfile, time, urllib.error, urllib.request
root=pathlib.Path.cwd()
spec=importlib.util.spec_from_file_location('welcome',root/'install/onboarding/server.py'); m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
with tempfile.TemporaryDirectory() as tmp:
 t=pathlib.Path(tmp); answers=t/'config/onboarding.json';ready=t/'ready.json'
 # The journey page plus a fixture voice directory (real narration is optional and may be absent).
 (t/'journey/voice').mkdir(parents=True); page_src=t/'journey/index.html'
 page_src.write_bytes((root/'install/onboarding/journey/index.html').read_bytes()); (t/'journey/voice/n01.mp3').write_bytes(b'ID3fixture')
 proc=subprocess.Popen(['python3',str(root/'install/onboarding/server.py'),'--page',str(page_src),'--ready',str(ready),'--answers',str(answers),'--idle-timeout','3'])
 try:
  for _ in range(100):
   if ready.exists():break
   time.sleep(.03)
  url=json.loads(ready.read_text())['url'];origin=url.split('/?')[0]
  assert origin.startswith('http://127.0.0.1:')
  jar=http.cookiejar.CookieJar();op=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
  def req(path,data=None,auth=True,origin_header=True,extra=None):
   headers={'Content-Type':'application/json'}
   if origin_header:headers['Origin']=origin
   headers.update(extra or {})
   r=urllib.request.Request(origin+path,data=None if data is None else json.dumps(data).encode(),headers=headers)
   try:
    with (op if auth else urllib.request.build_opener()).open(r) as response:return response.status,response.read(),response.headers
   except urllib.error.HTTPError as e:return e.code,e.read(),e.headers
  assert req('/welcome.html',auth=False)[0]==403
  page=op.open(url).read();assert b'__OWNER_JSON__' not in page and b'fonts.googleapis' not in page
  assert b'<meta name="alta-mode" content="app">' in page and b'content="web"' not in page, 'served page must run in app mode'
  st,body,hd=req('/voice/n01.mp3');assert st==200 and body==b'ID3fixture' and hd['Content-Type']=='audio/mpeg'
  assert "media-src 'self'" in hd['Content-Security-Policy']
  assert req('/voice/n02.mp3')[0]==404, 'missing narration is a 404 (page falls back to subtitles)'
  for bad in ('/voice/../index.html','/voice/x.mp3','/voice/n001.mp3','/voice/n01.mp3x','/journey/index.html'):
   assert req(bad)[0]==404,bad
  assert req('/voice/n01.mp3',auth=False)[0]==403
  assert req(url[len(origin):],auth=False)[0]==403, 'one-use token replay'
  assert req('/api/answers',{'daemon_name':'Nova'},auth=False)[0]==403
  assert req('/api/answers',{'daemon_name':'Nova'},origin_header=False)[0]==403
  assert req('/api/answers',{'daemon_name':'Nova'},extra={'Origin':'https://evil.test'})[0]==403
  assert req('/api/answers',extra={'Host':'evil.test'})[0]==403
  for data in [{'token':'secret'},{'tablet':'shell'},{'daemon_name':''},{'briefing_time':'99:99'},{'first_priority':'x'*141},{'daemon_name':'x'*25},{'briefing':True}]:
   assert req('/api/answers',data)[0]==400,data
  assert not answers.exists()
  assert req('/api/answers',{'daemon_name':'Nova','telegram':'later'})[0]==200
  assert req('/api/answers',{'briefing':'yes','briefing_time':'07:00','briefing_topics':'My day','tablet':'ipad','import_ai':'no','first_priority':'Help plan my work'})[0]==200
  saved=json.loads(answers.read_text());assert saved['daemon_name']=='Nova'
  assert answers.stat().st_mode & 0o777 == 0o600
  assert ready.stat().st_mode & 0o777 == 0o600
  assert m.workflows(saved)=='briefing,ipad'
  assert m.workflows({'briefing':'no','tablet':'none'})==''
  assert m.workflows({'tablet':'remarkable'})=='remarkable'
  assert req('/../../etc/passwd')[0]==404
  assert req('/api/status')[0]==200
  st,body,_=req('/api/telegram',{'step':'token','token':'123456:'+'A'*35});assert st==409 and b'123456' not in body, 'no handoff: Telegram is for later'
  st,body,_=req('/api/telegram',{'step':'group'});assert st==409
  st,body,_=req('/api/embeddings-key',{'provider':'openai','key':'sk-'+'k'*30});assert st==409 and b'sk-' not in body, 'no handoff: the memory key is for later'
  assert not (answers.parent/'telegram.json').exists()
  print('PASS loopback / one-use URL / auth / origin / host / validation / atomic merge / 0600 / workflow mapping / traversal')
  # Status polling is not user activity: it cannot keep the server alive forever.
  proc.wait(timeout=6);assert proc.returncode==0
  print('PASS idle timeout')
 finally:
  if proc.poll() is None:proc.terminate();proc.wait(timeout=5)
 # Read actual shell functions without running installation.
 src=(root/'install.sh').read_text();block=src[src.index('# ---------- Early welcome:'):src.index('# ---------- 0. Preflight')]
 # Put code after the generated payload on stdout? No: tokens and source stay private in temp files.
 sh=t/'test.sh'; sh.write_text('set -eu\n'+block+'''
WELCOME_STARTED=1
WELCOME_TMP="$FIXTURE"
WELCOME_PY=python3
WORKFLOW_SELECTION=sunrise,ipad
PILOT_ARGS=()
warn(){ echo "$*"; }
welcome_selection
[ "$WORKFLOW_SELECTION" = sunrise,ipad,google,rhythms,briefing ]
[ "${PILOT_ARGS[0]}" = --with ]
[ "${PILOT_ARGS[1]}" = sunrise,ipad,google,rhythms,briefing ]
WELCOME_STARTED=0; TTY_OK=0
welcome_start
[ "$WELCOME_STARTED" = 0 ]
TTY_OK=1; ALTA_NO_WELCOME=1
welcome_start
[ "$WELCOME_STARTED" = 0 ]
# "Daemon · rhythm": turned on once (a fake openclaw: list then enable), marker written, never again after that
ok(){ echo "ok $*"; }
FAKE="$HOME/fakebin"; mkdir -p "$FAKE"
cat >"$FAKE/openclaw" <<'OC'
#!/bin/bash
echo "$*" >>"$HOME/oc.log"
case "$1 $2" in
  "automations list") printf '{"jobs":[{"id":"a1","name":"Other","enabled":false},{"id":"r9","name":"Daemon \\u00b7 rhythm","declarationKey":"alta:rhythms:ritual","enabled":false}],"hasMore":false}' ;;
  "automations enable") echo '{"ok":true}' ;;
esac
OC
chmod +x "$FAKE/openclaw"
PATH="$FAKE:$PATH" rhythm_on | grep -q 'Daemon · rhythm" is on'
grep -qx 'automations enable r9' "$HOME/oc.log"
[ -f "$HOME/.config/alta/rhythm-enabled" ]
: >"$HOME/oc.log"; PATH="$FAKE:$PATH" rhythm_on; [ ! -s "$HOME/oc.log" ]
rm -f "$HOME/.config/alta/rhythm-enabled" "$FAKE/openclaw"
# Do not let the EXIT trap remove the repository fixture.
WELCOME_TMP=""
echo 'PASS actual installer mapping deduplication / no-TTY / opt-out; Daemon · rhythm turned on once'
''')
 fixture=t/'fixture'; (fixture/'install/onboarding').mkdir(parents=True); (fixture/'install/onboarding/server.py').write_bytes((root/'install/onboarding/server.py').read_bytes())
 home=t/'home'; (home/'.config/alta').mkdir(parents=True);(home/'.config/alta/onboarding.json').write_text(json.dumps(saved))
 subprocess.run(['bash',str(sh)],check=True,env={**os.environ,'HOME':str(home),'FIXTURE':str(fixture)})
 # Exercise EXIT cleanup, including the existing sudo keepalive, using only fixture child processes.
 cleanup=t/'cleanup.sh'; cleanup.write_text('set -eu\n'+block+'''
WELCOME_TMP="$FIXTURE/runtime"; mkdir -p "$WELCOME_TMP"
sleep 60 & WELCOME_PID=$!
sleep 60 & server=$!; echo "$server" > "$WELCOME_TMP/server.pid"
sleep 60 & SUDO_KEEPALIVE=$!
echo "$WELCOME_PID $server $SUDO_KEEPALIVE" > "$FIXTURE/pids"
exit 7
''')
 result=subprocess.run(['bash',str(cleanup)],env={**os.environ,'FIXTURE':str(fixture)})
 assert result.returncode==7, 'cleanup must preserve installer exit status'
 assert not (fixture/'runtime').exists()
 time.sleep(.1)
 for pid in (fixture/'pids').read_text().split():
  try: os.kill(int(pid),0)
  except ProcessLookupError: pass
  else: raise AssertionError('cleanup left child running: '+pid)
 print('PASS EXIT stops worker, server, sudo keepalive; preserves exit code')
 assert src.index('\nwelcome_start\n') < src.index('sudo -v') < src.index('step "Claude Code"')
 assert '# ---------- 13c.' not in src
 print('PASS starts before sudo and Claude, never opens a second tour at the end')
PY

TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
mkdir -p "$TMP/bin" "$TMP/home"
cat > "$TMP/bin/uname" <<'EOF'
#!/bin/bash
printf '%s\n' "$TEST_ARCH"
EOF
cat > "$TMP/bin/curl" <<'EOF'
#!/bin/bash
printf '%s\n' "$*" > "$TEST_REQUEST"
[ "${TEST_NETWORK_FAIL:-0}" != 1 ] || exit 7
while [ "$#" -gt 0 ]; do
  if [ "$1" = -o ]; then printf 'corrupt archive' > "$2"; break; fi
  shift
done
EOF
chmod +x "$TMP/bin/"*
for arch in arm64 x86_64; do
  if env HOME="$TMP/home" ALTA_APP_DEST="$TMP/home/Applications/Alta.app" PATH="$TMP/bin:$PATH" TEST_ARCH="$arch" TEST_REQUEST="$TMP/request" \
    bash apps/onboarding/launch.sh "$TMP/no-ready"; then echo 'FAIL corrupt Electron archive accepted'; exit 1; fi
  expected=arm64; [ "$arch" != x86_64 ] || expected=x64
  grep -q "electron-v45.5.0-darwin-$expected.zip" "$TMP/request"
  [ ! -e "$TMP/home/Applications/Alta.app" ]
done
if env HOME="$TMP/home" ALTA_APP_DEST="$TMP/home/Applications/Alta.app" PATH="$TMP/bin:$PATH" TEST_ARCH=arm64 TEST_NETWORK_FAIL=1 TEST_REQUEST="$TMP/request" \
  bash apps/onboarding/launch.sh "$TMP/no-ready"; then echo 'FAIL failed Electron download accepted'; exit 1; fi
echo 'PASS Electron arm64/x64 pins, checksum rejection and failed-download exit (browser fallback signal)'
