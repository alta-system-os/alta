#!/bin/bash
# Real stdlib server, temp HOME; no owner state, network downloads or app launch.
set -euo pipefail
cd "$(dirname "$0")/../.."
python3 install/onboarding/embed.py --check
python3 - <<'PY'
import http.cookiejar, importlib.util, json, os, pathlib, signal, subprocess, tempfile, time, urllib.error, urllib.request
root=pathlib.Path.cwd()
spec=importlib.util.spec_from_file_location('welcome',root/'install/onboarding/server.py'); m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
# Opening a link for the owner: open on macOS, the Windows browser from WSL, xdg-open on a Linux desktop, else nothing.
import sys as _s, shutil as _sh
_env={k:os.environ.pop(k,None) for k in ('ALTA_OPEN_CMD','WSL_DISTRO_NAME','DISPLAY','WAYLAND_DISPLAY')}
_plat,_which,_rt=_s.platform,_sh.which,m.Path.read_text
try:
 _s.platform='darwin'; assert m.url_opener('https://t.me/BotFather')==['/usr/bin/open','https://t.me/BotFather']
 _s.platform='linux'; _sh.which=lambda c:'/bin/'+c if c in ('wslview','explorer.exe','xdg-open') else None
 m.Path.read_text=lambda self,*a,**k:'6.6.0-generic'
 assert m.url_opener('https://t.me/x') is None, 'headless Linux opens nothing'
 os.environ['DISPLAY']=':0'; assert m.url_opener('https://t.me/x')==['/bin/xdg-open','https://t.me/x']; del os.environ['DISPLAY']
 os.environ['WSL_DISTRO_NAME']='Ubuntu-24.04'; assert m.url_opener('https://t.me/x')==['/bin/wslview','https://t.me/x']
 _sh.which=lambda c:'/mnt/c/Windows/explorer.exe' if c=='explorer.exe' else None
 assert m.url_opener('https://t.me/x')==['/mnt/c/Windows/explorer.exe','https://t.me/x']; del os.environ['WSL_DISTRO_NAME']
 m.Path.read_text=lambda self,*a,**k:'5.15.167.4-microsoft-standard-WSL2'
 assert m.url_opener('https://t.me/x')==['/mnt/c/Windows/explorer.exe','https://t.me/x'], 'WSL seen from the kernel'
 assert m.open_for_user('claude',{'telegram':None}) is False, 'Terminal.app sign-in is macOS only'
finally:
 _s.platform,_sh.which,m.Path.read_text=_plat,_which,_rt
 for k,v in _env.items():
  if v is not None: os.environ[k]=v
print('PASS url_opener: macOS open, WSL Windows browser, Linux desktop xdg-open, headless none')
with tempfile.TemporaryDirectory() as tmp:
 t=pathlib.Path(tmp); answers=t/'config/onboarding.json';ready=t/'ready.json'
 # The journey page plus a fixture voice directory (real narration is optional and may be absent).
 (t/'journey/voice').mkdir(parents=True); page_src=t/'journey/index.html'
 page_src.write_bytes((root/'install/onboarding/journey/index.html').read_bytes()); (t/'journey/voice/n01.mp3').write_bytes(b'ID3fixture')
 proc=subprocess.Popen(['python3',str(root/'install/onboarding/server.py'),'--page',str(page_src),'--ready',str(ready),'--answers',str(answers),'--idle-timeout','3'],env={**os.environ,'HOME':str(t/'home')})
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
# the workflow selection from the window's answers and "Daemon · rhythm": lib/alta_machine.py (tests/test_bootstrap_machine.py)
WELCOME_STARTED=0; TTY_OK=0
welcome_start
[ "$WELCOME_STARTED" = 0 ]
TTY_OK=1; ALTA_NO_WELCOME=1
welcome_start
[ "$WELCOME_STARTED" = 0 ]
# Do not let the EXIT trap remove the repository fixture.
WELCOME_TMP=""
echo 'PASS actual installer welcome: no-TTY / opt-out'
''')
 # WSL2 on Windows: no Electron shell, the loopback URL opens in the Windows browser through wslview.
 wb=t/'wslbin'; wb.mkdir()
 (wb/'uname').write_text('#!/bin/sh\necho Linux\n'); (wb/'wslview').write_text('#!/bin/sh\necho "$1" >> "$OPENED"\n')
 for f in ('uname','wslview'): (wb/f).chmod(0o755)
 wsl=t/'wsl.sh'; wsl.write_text('set -eu\n'+block+'''
WELCOME_STARTED=0; TTY_OK=1
welcome_start
[ "$WELCOME_STARTED" = 1 ]
for i in $(seq 100); do [ -s "$OPENED" ] && break; sleep .1; done
grep -Eq '^http://127\.0\.0\.1:[0-9]+/' "$OPENED"
[ ! -e "$WELCOME_TMP/app.log" ]
echo 'PASS actual installer welcome on WSL2: the Windows browser opens the loopback URL, no Electron'
''')
 opened=t/'opened'
 subprocess.run(['bash',str(wsl)],check=True,env={**os.environ,'PATH':f"{wb}:{os.environ['PATH']}",'ALTA_PLATFORM_WSL':'1','OPENED':str(opened)})
 assert len(opened.read_text().split())==1, 'opened once'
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
 assert src.index('\nwelcome_start\n') < src.index('\nsudo -v') < src.index('exec "$PY" "$BOOTSTRAP" install')
 assert '# ---------- 13c.' not in src
 print('PASS starts before sudo and the hand-over to alta-bootstrap (Claude, OpenClaw...), never opens a second tour at the end')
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
