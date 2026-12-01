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
  import_ai: 'yes', first_priority: 'I run a small studio. Take my inbox off my plate.'};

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
      ev, size: (w, h) => s('Emulation.setDeviceMetricsOverride', {width: w, height: h, deviceScaleFactor: 1, mobile: w < 600}),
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
    const label = {qName: 'name-q', qTelegram: 'q-telegram', qBriefing: 'q-brief', qTime: 'q-time', qTablet: 'q-tablet',
      qImport: 'q-import-ai', qPriority: 'q-priority', handoff: 'handoff', begin: 'begin-title'}[on] || on;
    if (shots && on !== 'begin') shots.push(await p.shot(prefix + label));
    const click = v => p.ev(`document.querySelector("#${on} .choice[data-v='${v}']").click()`);
    const type = (sel, v) => p.ev(`(() => { const e = document.querySelector(${JSON.stringify(sel)}); e.value = ${JSON.stringify(v)};
      e.dispatchEvent(new Event("input")); return true; })()`);
    if (on === 'qName'){ asked.push('daemon_name'); await type('#name', a.daemon_name); await p.ev('document.getElementById("nameOk").click()'); }
    else if (on === 'qTelegram'){ asked.push('telegram'); await click(a.telegram); }
    else if (on === 'qBriefing'){ asked.push('briefing'); await click(a.briefing); }
    else if (on === 'qTime'){ asked.push('briefing_time'); await type('#time', a.briefing_time); await p.ev('document.getElementById("timeOk").click()'); }
    else if (on === 'qTablet'){ asked.push('tablet'); await click(a.tablet); }
    else if (on === 'qImport'){ asked.push('import_ai'); await click(a.import_ai); }
    else if (on === 'qPriority'){ asked.push('first_priority'); await type('#prio', a.first_priority); await p.ev('document.getElementById("prioOk").click()'); }
    else if (on === 'handoff') break;
  }
  if (await p.ev('document.body.dataset.beat') !== 'handoff') throw Error('film did not reach the end');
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
    if (JSON.stringify(got) !== JSON.stringify(ANSWERS)) throw Error('command answers differ: ' + JSON.stringify(got));
    if (asked.length !== 7) throw Error('web mode asked ' + asked);
    if (await w.ev('document.getElementById("cmdBox").hidden')) throw Error('Copy box hidden');
    await w.size(390, 844); await sleep(300); shots.push(await w.shot('end-mobile'));
    if (await w.ev('document.documentElement.scrollWidth > innerWidth')) throw Error('mobile overflow');
    console.log(`PASS web: ${shots.length} beats/questions captured, install command carries exactly the 7 answers, Copy shown, mobile fits`);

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
    console.log(`PASS app: real server, 6 answers POSTed one by one and saved 0600, no time question when the brief is declined`);
    server.proc.kill();

    // ---- 3. app mode with answers already given on the website (install.sh --answers): no question again
    const b = await open();
    const askedAgain = await play(b, ANSWERS, null);
    if (askedAgain.length) throw Error('re-asked: ' + askedAgain);
    console.log('PASS app with saved answers: plays the film, asks nothing again');
    if (c.errors.length) throw Error('page errors:\n' + c.errors.join('\n'));
    console.log('PASS no JS errors. Screenshots:\n  ' + shots.join('\n  '));
  } finally {
    if (server) server.proc.kill();
    await c.close(); if (tmp) fs.rmSync(tmp, {recursive: true, force: true});
  }
})().catch(e => { console.error('FAIL', e.message || e); process.exitCode = 1; });
