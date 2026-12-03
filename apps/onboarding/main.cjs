'use strict';
// Alta.app: one window on a loopback page. Two ways in:
// 1. Opened by the installer (launch.json, first launch): the installer's own server, the film, then the team while it installs.
// 2. Opened again later from the Dock, or once the installer's server is gone: Alta starts its own local server
//    (site/server.py, Python stdlib, 127.0.0.1, one-use token) and stops it when the app quits.
const {app, BrowserWindow, session, shell} = require('electron');
const {spawn} = require('node:child_process');
const fs = require('node:fs');
const net = require('node:net');
const os = require('node:os');
const path = require('node:path');
app.setName('Alta');
app.commandLine.appendSwitch('disable-background-networking');
const SITE = path.join(__dirname, 'site');
let win, server = null, origin = null, watch = null;

function checkUrl(u){
  const url = new URL(u);
  if (url.protocol !== 'http:' || url.hostname !== '127.0.0.1' || !url.port ||
      url.username || url.password || url.pathname !== '/' || !url.searchParams.get('token')) throw Error('Invalid local launch URL');
  return url;
}
function python(){
  for (const p of ['/opt/homebrew/bin/python3', '/usr/local/bin/python3', '/usr/bin/python3']) if (fs.existsSync(p)) return p;
  throw Error('python3 not found');
}
const portOpen = (port, ms = 800) => new Promise(res => { const s = net.connect({host: '127.0.0.1', port});
  const done = ok => { s.destroy(); res(ok); }; s.setTimeout(ms, () => done(false)); s.once('connect', () => done(true)); s.once('error', () => done(false)); });
const sleep = ms => new Promise(r => setTimeout(r, ms));

// Our own server: fixed argv, private temp dir for the ready file, exits with us (--parent).
async function ownServer(){
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'alta-app-')), ready = path.join(dir, 'ready.json');
  const args = [path.join(SITE, 'server.py'), '--page', path.join(SITE, 'journey', 'index.html'), '--app-page', path.join(SITE, 'app', 'app.html'),
    '--ready', ready, '--persistent', '--parent', String(process.pid)];
  // Tests and the demo only: a scratch data folder and demo replies, so they never touch the owner's answers or live
  // agents. From the environment (tests) or from config.json written into a demo build by launch.sh.
  let conf = {}; try { conf = JSON.parse(fs.readFileSync(path.join(__dirname, 'config.json'), 'utf8')); } catch {}
  const data = process.env.ALTA_APP_DATA || conf.data;
  if (typeof data === 'string' && path.isAbsolute(data)) args.push('--answers', path.join(data, 'onboarding.json'), '--state', path.join(data, 'app.json'),
    '--chats', path.join(data, 'chats.json'));
  const chat = process.env.ALTA_APP_CHAT || conf.chat;
  if (['demo', 'off'].includes(chat)) args.push('--chat', chat);
  server = spawn(python(), args, {stdio: 'ignore'});
  server.once('exit', () => { server = null; });
  for (let i = 0; i < 150; i++){ await sleep(100);
    try { const u = JSON.parse(fs.readFileSync(ready, 'utf8')).url; fs.rmSync(dir, {recursive: true, force: true}); return checkUrl(u); } catch {} }
  throw Error('local server did not start');
}

// The installer's launch, once: used only if its receipt was never written and its server still answers.
async function installerLaunch(){
  try {
    const launch = JSON.parse(fs.readFileSync(path.join(__dirname, 'launch.json'), 'utf8'));
    if (typeof launch.receipt !== 'string' || !path.isAbsolute(launch.receipt) || fs.existsSync(launch.receipt)) return null;
    // the installer's ready file sits next to the receipt and goes when the install is cleaned up
    if (!fs.existsSync(launch.receipt.replace(/\.opened$/, ''))) return null;
    const url = checkUrl(launch.url);
    return await portOpen(url.port) ? {url, receipt: launch.receipt} : null;
  } catch { return null; }
}

function open(url, receipt){
  origin = url.origin;
  if (!win){
    const ses = session.fromPartition('alta-app'); // in memory: no cookies on disk; each launch signs in with a fresh one-use token
    ses.setPermissionRequestHandler((_wc, _permission, callback) => callback(false));
    ses.setPermissionCheckHandler(() => false);
    ses.webRequest.onBeforeRequest((details, callback) => {
      let allowed = false;
      try { allowed = new URL(details.url).origin === origin; } catch {}
      callback({cancel: !allowed});
    });
    win = new BrowserWindow({width: 1360, height: 880, minWidth: 390, minHeight: 640, titleBarStyle: 'hiddenInset',
      backgroundColor: '#000000', title: 'Alta', show: false,
      webPreferences: {session: ses, contextIsolation: true, nodeIntegration: false, sandbox: true, webSecurity: true}});
    // a link in a chat answer (target=_blank) opens in the owner's browser, https only; never a new app window
    win.webContents.setWindowOpenHandler(({url}) => { if (/^https:\/\/[^\s]+$/.test(url)) shell.openExternal(url); return {action: 'deny'}; });
    win.webContents.on('will-navigate', (event, target) => { if (new URL(target).origin !== origin) event.preventDefault(); });
    win.webContents.on('will-attach-webview', event => event.preventDefault());
    win.webContents.on('did-fail-load', (_e, code, _d, _u, mainFrame) => { if (mainFrame && code !== -3) recover(); });
    win.once('ready-to-show', () => {
      win.show();
      // Never mutate a signed bundle: the launch receipt lives next to the installer's temporary ready file.
      if (receipt) try { fs.writeFileSync(receipt, 'ready\n', {mode: 0o600}); } catch {}
    });
    // The system pages (Galaxy, Body, Cycles, Rhythms) are plain pages of the same origin: Back works as in a browser
    // (Cmd+[, Cmd+Left, the mouse's back button, a swipe), and never leaves the app's origin.
    const back = () => { const h = win && win.webContents.navigationHistory; if (h && h.canGoBack()) h.goBack(); };
    const forward = () => { const h = win && win.webContents.navigationHistory; if (h && h.canGoForward()) h.goForward(); };
    win.webContents.on('before-input-event', (event, input) => {
      if (input.type !== 'keyDown' || !input.meta || input.alt || input.control) return;
      if (input.key === '[' || input.key === 'ArrowLeft') { back(); event.preventDefault(); }
      else if (input.key === ']' || input.key === 'ArrowRight') { forward(); event.preventDefault(); }
    });
    win.on('app-command', (_e, cmd) => { if (cmd === 'browser-backward') back(); else if (cmd === 'browser-forward') forward(); });
    win.on('swipe', (_e, dir) => { if (dir === 'right') back(); else if (dir === 'left') forward(); });
    win.on('closed', () => { win = null; });
  }
  win.loadURL(url.href);
  // The installer's server ends some time after the install: then Alta carries on with its own, same page.
  clearInterval(watch);
  watch = setInterval(async () => { if (!server && !(await portOpen(url.port))) recover(); }, 5000);
}
let recovering = false;
async function recover(){
  if (recovering) return; recovering = true;
  try { if (server && await portOpen(new URL(origin).port)) return; open(await ownServer()); }
  catch { app.exit(1); }
  finally { recovering = false; }
}

app.whenReady().then(async () => {
  const first = await installerLaunch();
  if (first) open(first.url, first.receipt);
  else open(await ownServer());
}).catch(() => app.exit(1));
app.on('window-all-closed', () => app.quit());
app.on('will-quit', () => { clearInterval(watch); if (server) server.kill(); });
