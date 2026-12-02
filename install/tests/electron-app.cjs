// Alta.app on its own (no installer): builds the real Electron bundle into a scratch folder (launch.sh, ALTA_APP_DEST),
// starts it with a scratch data folder and demo chat, and checks through the DevTools protocol:
// first launch plays the film; the film hands over to the team; the next launch opens the team directly;
// the app's own server stops when the app quits. Never touches ~/Applications/Alta.app or ~/.config/alta.
// Usage: node install/tests/electron-app.cjs   (needs the cached Electron zip or network; macOS)
'use strict';
const {spawn, execFileSync} = require('child_process');
const fs = require('fs'), os = require('os'), path = require('path');
const {sleep, ROOT, OUT} = require('./cdp.cjs');

async function cdp(port){
  let list;
  for (let i = 0; i < 150; i++){ await sleep(100);
    try { list = await (await fetch(`http://127.0.0.1:${port}/json`)).json(); if (list.some(t => t.type === 'page' && /^http:\/\/127\.0\.0\.1/.test(t.url))) break; } catch {} }
  const t = list && list.find(t => t.type === 'page' && /^http:\/\/127\.0\.0\.1/.test(t.url));
  if (!t) throw Error('no Alta window');
  const ws = new WebSocket(t.webSocketDebuggerUrl); await new Promise((r, j) => { ws.onopen = r; ws.onerror = j; });
  let id = 0; const wait = new Map();
  ws.onmessage = e => { const m = JSON.parse(e.data); if (m.id && wait.has(m.id)){ const [r, j] = wait.get(m.id); wait.delete(m.id); m.error ? j(Error(m.error.message)) : r(m.result); } };
  const send = (method, params = {}) => new Promise((r, j) => { const i = ++id; wait.set(i, [r, j]); ws.send(JSON.stringify({id: i, method, params})); });
  const ev = async expr => { const r = await send('Runtime.evaluate', {expression: expr, awaitPromise: true, returnByValue: true}); return r.result.value; };
  const until = async (expr, ms, what) => { const t0 = Date.now(); for (;;){ let v; try { v = await ev(expr); } catch {} if (v) return v;
    if (Date.now() - t0 > ms) throw Error('timed out: ' + what); await sleep(100); } };
  const shot = async name => { const {data} = await send('Page.captureScreenshot', {format: 'png'}); fs.mkdirSync(OUT, {recursive: true});
    fs.writeFileSync(path.join(OUT, `electron-${name}.png`), Buffer.from(data, 'base64')); return `.preview/electron-${name}.png`; };
  return {ev, until, shot, close: () => ws.close()};
}
const servers = data => { try { return execFileSync('/usr/bin/pgrep', ['-f', 'server.py.*--chats ' + data], {encoding: 'utf8'}).trim(); } catch { return ''; } };

(async () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'alta-electron-')), data = path.join(tmp, 'data'), dest = path.join(tmp, 'Alta.app');
  fs.mkdirSync(data); const shots = []; let proc;
  const launch = async () => { const port = 9300 + Math.floor(Math.random()*500);
    proc = spawn(path.join(dest, 'Contents/MacOS/Electron'), [`--remote-debugging-port=${port}`],
      {env: {...process.env, ALTA_APP_DATA: data, ALTA_APP_CHAT: 'demo'}, stdio: 'ignore'});
    return cdp(port); };
  const quit = async () => { proc.kill('SIGTERM'); await new Promise(r => proc.exitCode !== null ? r() : proc.once('exit', r)); };
  try {
    execFileSync('/bin/bash', [path.join(ROOT, 'apps/onboarding/launch.sh')], {env: {...process.env, ALTA_APP_DEST: dest, ALTA_APP_NO_OPEN: '1'}, stdio: 'inherit'});
    for (const f of ['main.cjs', 'site/server.py', 'site/qr.py', 'site/journey/index.html', 'site/app/app.html'])
      if (!fs.existsSync(path.join(dest, 'Contents/Resources/app', f))) throw Error('bundle misses ' + f);
    if (fs.existsSync(path.join(dest, 'Contents/Resources/app/launch.json'))) throw Error('standalone build carries an installer launch.json');

    // first launch: the film
    let w = await launch();
    await w.until('location.pathname === "/welcome.html" && document.getElementById("enter")', 15000, 'film on first launch');
    if (await w.ev('document.querySelector("meta[name=alta-mode]").content') !== 'app') throw Error('film not in app mode');
    if (await w.ev('document.getElementById("skip").textContent') !== 'Skip the film') throw Error('skip label');
    shots.push(await w.shot('first-launch'));
    // the film hands over: what toTeam() does at its end (same request), then the page goes to the team
    await w.ev('fetch("/api/state", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({film_seen: true})}).then(r => r.status)');
    await w.ev('location.href = "/app.html?fast=1"; true');
    await w.until('location.pathname === "/app.html" && !document.getElementById("meet").hidden && document.querySelector("#ask button")', 15000, 'team after the film');
    await sleep(1500); shots.push(await w.shot('team'));
    const blocked = await w.ev('fetch("https://example.com").then(() => "reached", () => "blocked")');
    if (blocked !== 'blocked') throw Error('remote request was not blocked');
    w.close(); const pids = servers(data); if (!pids) throw Error('own server not running');
    await quit(); await sleep(600);
    if (servers(data)) throw Error('server still running after quit');
    console.log('PASS first launch: own server (scratch data, demo chat), the film in app mode, then the team; remote requests blocked; server stops on quit');

    // second launch: straight to the team
    w = await launch();
    await w.until('location.pathname === "/app.html" && !document.getElementById("meet").hidden', 15000, 'team on second launch');
    shots.push(await w.shot('second-launch'));
    w.close(); await quit(); await sleep(600);
    if (servers(data)) throw Error('server still running after second quit');
    console.log('PASS second launch: opens on the team, no film. Screenshots:\n  ' + shots.join('\n  '));
  } finally {
    if (proc && proc.exitCode === null) proc.kill('SIGKILL');
    fs.rmSync(tmp, {recursive: true, force: true});
  }
})().catch(e => { console.error('FAIL', e.message || e); process.exitCode = 1; });
