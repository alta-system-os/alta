// Headless Chrome through the DevTools protocol (Node's built-in WebSocket; no npm packages).
// 1. Web mode (file://): plays the whole film in ?fast mode, screenshots every beat and question into
//    .preview/journey-*.png, answers each question, checks the install command carries exactly those answers.
// 2. App mode (real install/onboarding/server.py, one-use token): same film, answers POSTed after each question,
//    checks the saved onboarding.json; then a second app run with saved answers skips every question.
// Usage: node install/tests/journey-browser.cjs   (from the repo root; needs Google Chrome)
'use strict';
const {spawn} = require('child_process');
const fs = require('fs'), os = require('os'), path = require('path');
const ROOT = path.resolve(__dirname, '../..');
const PAGE = path.join(ROOT, 'install/onboarding/journey/index.html');
const CHROME = process.env.CHROME || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const OUT = path.join(ROOT, '.preview');
const sleep = ms => new Promise(r => setTimeout(r, ms));
const ANSWERS = {daemon_name: 'Nova', telegram: 'yes', briefing: 'yes', briefing_time: '06:45', tablet: 'remarkable',
  import_ai: 'yes', model: 'local'};

async function chrome(){
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'journey-chrome-'));
  const proc = spawn(CHROME, ['--headless=new', '--remote-debugging-port=0', `--user-data-dir=${dir}`, '--no-first-run',
    '--no-default-browser-check', '--disable-gpu', '--hide-scrollbars', '--mute-audio', 'about:blank'], {stdio: 'ignore'});
  let port;
  for (let i = 0; i < 200 && !port; i++){ await sleep(50);
    try { port = fs.readFileSync(path.join(dir, 'DevToolsActivePort'), 'utf8').split('\n'); } catch {} }
  if (!port) throw Error('Chrome did not start');
  const ws = new WebSocket(`ws://127.0.0.1:${port[0]}${port[1]}`);
  await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; });
  let id = 0; const wait = new Map(), errors = [];
  ws.onmessage = e => { const m = JSON.parse(e.data);
    if (m.id && wait.has(m.id)){ const [res, rej] = wait.get(m.id); wait.delete(m.id); m.error ? rej(Error(m.error.message)) : res(m.result); }
    if (m.method === 'Runtime.exceptionThrown') errors.push(m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text); };
  const send = (method, params = {}, sessionId) => new Promise((res, rej) => { const i = ++id; wait.set(i, [res, rej]);
    ws.send(JSON.stringify({id: i, method, params, sessionId})); });
  const close = async () => { try { ws.close(); } catch {} proc.kill();
    await new Promise(r => proc.exitCode !== null ? r() : proc.once('exit', r));
    try { fs.rmSync(dir, {recursive: true, force: true, maxRetries: 5, retryDelay: 100}); } catch {} };
  async function page(width = 1280, height = 800){
    const {targetId} = await send('Target.createTarget', {url: 'about:blank'});
    const {sessionId} = await send('Target.attachToTarget', {targetId, flatten: true});
    const s = (m, p) => send(m, p, sessionId);
    await s('Runtime.enable'); await s('Page.enable');
    await s('Emulation.setDeviceMetricsOverride', {width, height, deviceScaleFactor: 1, mobile: width < 600});
    const ev = async expr => { const r = await s('Runtime.evaluate', {expression: expr, awaitPromise: true, returnByValue: true});
      if (r.exceptionDetails) throw Error(r.exceptionDetails.exception?.description || expr); return r.result.value; };
    return {
      ev,
      // a real mouse click at the element's centre; fails if something else would receive it (overlay, hidden)
      async click(sel){ const r = await ev(`(() => { const e = document.querySelector(${JSON.stringify(sel)}); if (!e) return null;
          const b = e.getBoundingClientRect(), x = b.x + b.width/2, y = b.y + b.height/2, h = document.elementFromPoint(x, y);
          return {x, y, ok: !!h && (h === e || e.contains(h)), hit: h ? (h.id || h.className || h.tagName) : null}; })()`);
        if (!r || !r.ok) throw Error(`click ${sel}: not clickable (${r ? 'covered by ' + r.hit : 'missing'})`);
        for (const type of ['mousePressed', 'mouseReleased']) await s('Input.dispatchMouseEvent', {type, x: r.x, y: r.y, button: 'left', clickCount: 1}); },
      type: text => s('Input.insertText', {text}),
      size: (w, h) => s('Emulation.setDeviceMetricsOverride', {width: w, height: h, deviceScaleFactor: 1, mobile: w < 600}),
      async go(url){ await s('Page.navigate', {url}); for (let i = 0; i < 100; i++){ await sleep(50);
        try { if (await ev('document.readyState') === 'complete' && await ev('!!document.getElementById("enter")')) return; } catch {} }
        throw Error('page did not load: ' + url); },
      async shot(name){ const {data} = await s('Page.captureScreenshot', {format: 'png'});
        fs.writeFileSync(path.join(OUT, `journey-${name}.png`), Buffer.from(data, 'base64')); return `.preview/journey-${name}.png`; },
    };
  }
  return {page, close, errors};
}

// Plays the film; screenshots story beats (held by window.__shot) and each question; answers from `a`.
async function play(p, a, shots, prefix = ''){
  await p.ev(`window.__shot = n => new Promise(r => { window.__held = n; window.__release = () => { window.__held = null; r(); }; }); true`);
  await p.ev('document.getElementById("enterSilent").click()');
  const asked = [], seen = new Set();
  for (let t = 0; t < 1200; t++){
    await sleep(100);
    const st = await p.ev('({held: window.__held || null, screen: document.body.dataset.screen || "", beat: document.body.dataset.beat || ""})');
    if (st.held){ await sleep(1100); if (shots) shots.push(await p.shot(prefix + st.held)); await p.ev('window.__release()'); continue; }
    const on = await p.ev('(document.querySelector(".layer.on") || {}).id || ""');
    if (!on || seen.has(on)) { if (on === 'handoff') break; continue; }
    seen.add(on); await sleep(500);
    const label = {qName: 'name-q', qModel: 'q-model', qSetup: 'q-setup', qTime: 'q-time', handoff: 'handoff', begin: 'begin-title'}[on] || on;
    if (shots && on !== 'begin') shots.push(await p.shot(prefix + label));
    const pick = k => p.ev(`document.querySelector("#qSetup .pick[data-k='${k}']").click()`);
    const type = (sel, v) => p.ev(`(() => { const e = document.querySelector(${JSON.stringify(sel)}); e.value = ${JSON.stringify(v)};
      e.dispatchEvent(new Event("input")); return true; })()`);
    if (on === 'qName'){ asked.push('daemon_name'); await type('#name', a.daemon_name); await p.ev('document.getElementById("nameOk").click()'); }
    else if (on === 'qModel'){ asked.push('model');
      if (await p.ev('document.querySelector("#qModel .pick.soon").disabled') !== true) throw Error('the Soon card is clickable');
      await p.ev('document.getElementById("modelOk").click()');   // nothing picked: stays, with a hint
      if (await p.ev('(document.querySelector(".layer.on") || {}).id') !== 'qModel') throw Error('Continue went on without a model');
      await p.ev(`document.querySelector("#qModel .pick[data-k='${a.model}']").click()`);
      if (shots) shots.push(await p.shot(prefix + 'q-model-picked'));
      await p.ev('document.getElementById("modelOk").click()'); }
    else if (on === 'qSetup'){ asked.push('telegram', 'briefing', 'tablet', 'import_ai');
      if (a.telegram === 'yes') await pick('telegram'); if (a.briefing === 'yes') await pick('briefing');
      if (a.tablet !== 'none') await pick(a.tablet); if (a.import_ai === 'yes') await pick('import_ai');
      if (shots) shots.push(await p.shot(prefix + 'q-setup-picked'));
      await p.ev('document.getElementById("setupOk").click()'); }
    else if (on === 'qTime'){ asked.push('briefing_time'); await type('#time', a.briefing_time); await p.ev('document.getElementById("timeOk").click()'); }
    else if (on === 'handoff') break;
  }
  if (!/^(handoff|next)$/.test(await p.ev('document.body.dataset.beat'))) throw Error('film did not reach the end');
  return asked;
}

(async () => {
  fs.mkdirSync(OUT, {recursive: true});
  const c = await chrome(); const shots = [];
  let server, tmp;
  try {
    // ---- 1. web mode
    const w = await c.page();
    await w.go('file://' + PAGE + '?fast=1');
    shots.push(await w.shot('00-threshold'));
    const asked = await play(w, ANSWERS, shots);
    const cmd = await w.ev('document.getElementById("cmd").textContent');
    const m = cmd.match(/^curl -fsSL https:\/\/os\.altasystem\.ai\/install \| bash -s -- --answers ([A-Za-z0-9_-]+)$/);
    if (!m) throw Error('install command: ' + cmd);
    const got = JSON.parse(Buffer.from(m[1], 'base64url').toString('utf8'));
    const sorted = o => JSON.stringify(Object.keys(o).sort().map(k => [k, o[k]]));
    if (sorted(got) !== sorted(ANSWERS)) throw Error('command answers differ: ' + JSON.stringify(got));
    if (asked.length !== 7) throw Error('web mode asked ' + asked);
    if (await w.ev('document.getElementById("cmdBox").hidden')) throw Error('Copy box hidden');
    await w.size(390, 844); await sleep(300); shots.push(await w.shot('end-mobile'));
    if (await w.ev('document.documentElement.scrollWidth > innerWidth')) throw Error('mobile overflow');
    console.log(`PASS web: ${shots.length} beats/questions captured, install command carries exactly the 6 answers, Copy shown, mobile fits`);

    // ---- 2. app mode through the real server
    tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'journey-app-'));
    const start = () => { const ready = path.join(tmp, 'ready' + Date.now());
      const proc = spawn('python3', [path.join(ROOT, 'install/onboarding/server.py'), '--page', PAGE, '--ready', ready,
        '--answers', path.join(tmp, 'onboarding.json'), '--idle-timeout', '120'], {stdio: 'ignore'});
      return {proc, ready}; };
    const open = async () => { server = start();
      for (let i = 0; i < 100 && !fs.existsSync(server.ready); i++) await sleep(50);
      const url = JSON.parse(fs.readFileSync(server.ready)).url, a = await c.page();
      await a.go(url); await a.go(url.split('/?')[0] + '/welcome.html?fast=1'); return a; };
    const a = await open();
    if (await a.ev('document.querySelector("meta[name=alta-mode]").content') !== 'app') throw Error('server page not in app mode');
    const appAnswers = {...ANSWERS, telegram: 'later', briefing: 'no', tablet: 'none', import_ai: 'no'};
    delete appAnswers.briefing_time;
    const askedApp = await play(a, appAnswers, shots, 'app-');
    await sleep(300);
    const saved = JSON.parse(fs.readFileSync(path.join(tmp, 'onboarding.json'), 'utf8'));
    if (JSON.stringify(Object.keys(saved).sort()) !== JSON.stringify(Object.keys(appAnswers).sort())) throw Error('saved keys: ' + Object.keys(saved));
    for (const k in appAnswers) if (saved[k] !== appAnswers[k]) throw Error('saved ' + k + ': ' + saved[k]);
    if (askedApp.includes('briefing_time')) throw Error('time asked although brief is no');
    if ((fs.statSync(path.join(tmp, 'onboarding.json')).mode & 0o777) !== 0o600) throw Error('answers not 0600');
    if (!/is waking up/.test(await a.ev('document.getElementById("handoffTitle").textContent'))) throw Error('app handoff');
    if (await a.ev('getComputedStyle(document.getElementById("cmdBox")).display') !== 'none') throw Error('install command shown in the app');
    console.log(`PASS app: real server, the name and the setup choices POSTed and saved 0600, no time question when the brief is declined`);
    server.proc.kill();

    // ---- 3. app mode with answers already given on the website (install.sh --answers): no question again
    const b = await open();
    const askedAgain = await play(b, ANSWERS, null);
    if (askedAgain.length) throw Error('re-asked: ' + askedAgain);
    console.log('PASS app with saved answers: plays the film, asks nothing again');
    // ---- 4. owner's setup: plain static server (python3 -m http.server, no API: POST would 501), sound on, real clicks
    const st = spawn('python3', ['-u', '-m', 'http.server', '0', '--bind', '127.0.0.1'], {cwd: path.dirname(PAGE), stdio: ['ignore', 'pipe', 'ignore']});
    const port = await new Promise((res, rej) => { st.stdout.on('data', d => { const m = String(d).match(/port (\d+)/); if (m) res(m[1]); }); setTimeout(() => { st.kill(); rej(Error('http.server did not print its port')); }, 5000); });
    try {
      const r = await c.page(); await r.go(`http://127.0.0.1:${port}/?fast=1`);
      await r.click('#enter'); await sleep(400);
      // Skip during the film: the name question shows at once (no waiting for the narration or camera)
      await r.click('#skip'); const t0 = Date.now();
      while (await r.ev('(document.querySelector(".layer.on")||{}).id') !== 'qName'){ if (Date.now() - t0 > 4000) throw Error('Skip did not reach the questions'); await sleep(50); }
      if (!(await r.ev('document.getElementById("skip").hidden'))) throw Error('Skip still shown on a question');
      shots.push(await r.shot('skip-to-questions'));
      await r.click('#name'); await r.type('Orion'); await r.click('#nameOk');
      const plan = [['qModel', "#qModel .pick[data-k='claude']"], ['qModel', '#modelOk'], ['qSetup', '#setupOk']];
      for (const [layer, sel] of plan){ const t1 = Date.now();
        while (await r.ev('(document.querySelector(".layer.on")||{}).id') !== layer){
          if (await r.ev('document.body.dataset.beat') === 'memory' || Date.now() - t1 > 8000) throw Error('after Skip, expected ' + layer + ' got ' + await r.ev('document.body.dataset.beat')); await sleep(50); }
        await sleep(300);
        await r.click(sel); }
      // the end: command + Copy clickable at once, then what happens next, then Zoom out / Replay
      const t2 = Date.now(); while (await r.ev('(document.querySelector(".layer.on")||{}).id') !== 'handoff'){ if (Date.now() - t2 > 8000) throw Error('no handoff'); await sleep(50); }
      await sleep(400); await r.click('#copy');
      { const t3 = Date.now(); while (!/Copied|Selected/.test(await r.ev('document.getElementById("copy").textContent'))){ if (Date.now() - t3 > 3000) throw Error('Copy did nothing'); await sleep(50); } }
      const t3 = Date.now(); while (await r.ev('document.body.dataset.beat') !== 'next'){ if (Date.now() - t3 > 8000) throw Error('what-happens-next never finished'); await sleep(50); }
      await sleep(500); shots.push(await r.shot('next-steps'));
      await r.click('#zoomOut'); await sleep(300); await r.click('#back'); await sleep(200);
      const saved = JSON.parse(await r.ev('localStorage.getItem("alta-journey-answers")'));
      if (saved.daemon_name !== 'Orion' || saved.telegram !== 'later' || saved.model !== 'claude') throw Error('answers not kept in localStorage');
      await r.click('#replay'); const t4 = Date.now();
      while (await r.ev('document.body.dataset.beat') !== 'next'){ if (Date.now() - t4 > 120000) throw Error('replay did not come back to the end'); await sleep(200); }
      if (await r.ev('document.querySelectorAll(".layer.on.q").length')) throw Error('replay re-asked a question');
      console.log('PASS static server + real clicks: Skip jumps to the questions at once and skips the rest of the film; end clickable (Copy, Zoom out, Back, Replay); what happens next; answers kept in localStorage');
    } finally { st.kill(); }
    if (c.errors.length) throw Error('page errors:\n' + c.errors.join('\n'));
    console.log('PASS no JS errors. Screenshots:\n  ' + shots.join('\n  '));
  } finally {
    if (server) server.proc.kill();
    await c.close(); if (tmp) fs.rmSync(tmp, {recursive: true, force: true});
  }
})().catch(e => { console.error('FAIL', e.message || e); process.exitCode = 1; });
