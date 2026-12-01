'use strict';
const {app, BrowserWindow, session} = require('electron');
const fs = require('node:fs');
const path = require('node:path');
app.setName('Alta');
app.commandLine.appendSwitch('disable-background-networking');
let win;
app.whenReady().then(() => {
  // Written 0600 by the launcher. Never accept arbitrary CLI URLs or remote content.
  const launch = JSON.parse(fs.readFileSync(path.join(__dirname, 'launch.json'), 'utf8'));
  const url = new URL(launch.url);
  if (url.protocol !== 'http:' || url.hostname !== '127.0.0.1' || !url.port ||
      url.username || url.password || url.pathname !== '/' || !url.searchParams.get('token') ||
      typeof launch.receipt !== 'string' || !path.isAbsolute(launch.receipt)) throw Error('Invalid local launch URL');
  const ses = session.fromPartition('alta-onboarding'); // ephemeral, no disk cookies
  ses.setPermissionRequestHandler((_wc, _permission, callback) => callback(false));
  ses.setPermissionCheckHandler(() => false);
  ses.webRequest.onBeforeRequest((details, callback) => {
    let allowed = false;
    try { allowed = new URL(details.url).origin === url.origin; } catch {}
    callback({cancel: !allowed});
  });
  win = new BrowserWindow({width:1100,height:860,minWidth:390,minHeight:640,titleBarStyle:'hiddenInset',  // macOS window buttons; the page has a drag strip
    
    backgroundColor:'#000000',title:'Alta',show:false,
    webPreferences:{session:ses,contextIsolation:true,nodeIntegration:false,sandbox:true,webSecurity:true}});
  win.webContents.setWindowOpenHandler(() => ({action:'deny'}));
  win.webContents.on('will-navigate', (event, target) => {
    if (new URL(target).origin !== url.origin) event.preventDefault();
  });
  win.webContents.on('will-attach-webview', event => event.preventDefault());
  win.webContents.on('did-fail-load', () => app.exit(1));
  win.once('ready-to-show', () => {
    win.show();
    // Never mutate a signed bundle: the launch receipt lives next to the server's temporary ready file.
    try { fs.writeFileSync(launch.receipt, 'ready\n', {mode:0o600}); } catch { app.exit(1); }
  });
  win.loadURL(url.href);
}).catch(() => app.exit(1));
app.on('window-all-closed', () => app.quit());
