// Headless Chrome through the DevTools protocol (Node's built-in WebSocket; no npm packages). Shared by the browser tests.
'use strict';
const {spawn} = require('child_process');
const fs = require('fs'), os = require('os'), path = require('path');
const ROOT = path.resolve(__dirname, '../..');
const CHROME = process.env.CHROME || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const OUT = path.join(ROOT, '.preview');
const sleep = ms => new Promise(r => setTimeout(r, ms));

async function chrome(prefix = 'journey-'){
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
      async go(url, ready = '#enter'){ await s('Page.navigate', {url}); for (let i = 0; i < 100; i++){ await sleep(50);
        try { if (await ev('document.readyState') === 'complete' && await ev(`!!document.querySelector(${JSON.stringify(ready)})`)) return; } catch {} }
        throw Error('page did not load: ' + url); },
      // wait for a page expression to become truthy
      async until(expr, ms = 8000, what = expr){ const t0 = Date.now(); for (;;){ let v; try { v = await ev(expr); } catch {} if (v) return v;
        if (Date.now() - t0 > ms) throw Error('timed out: ' + what); await sleep(60); } },
      async shot(name){ const {data} = await s('Page.captureScreenshot', {format: 'png'});
        fs.mkdirSync(OUT, {recursive: true}); fs.writeFileSync(path.join(OUT, `${prefix}${name}.png`), Buffer.from(data, 'base64')); return `.preview/${prefix}${name}.png`; },
    };
  }
  return {page, close, errors};
}

module.exports = {chrome, sleep, ROOT, OUT};
