// Desktop shell: starts the server if needed and shows the same interface as the phone.
const { app, BrowserWindow, dialog, powerSaveBlocker, session, shell } = require('electron');
const { spawn } = require('child_process');
const fs = require('fs');
const http = require('http');
const os = require('os');
const path = require('path');

const ORIGIN = 'http://127.0.0.1:8095';
const POINTER = path.join(os.homedir(), '.private-agent', 'location.json');

/** The server folder: the one already used on this computer, otherwise its own copy. */
function serverDir() {
  const own = path.join(app.getPath('userData'), 'server');
  try {
    const saved = JSON.parse(fs.readFileSync(POINTER, 'utf8')).server;
    // Its own copy is always rewritten, otherwise an updated app would keep running the old code.
    if (path.resolve(saved) !== own && fs.existsSync(path.join(saved, 'server.py'))) return saved;
  } catch { /* primo avvio */ }
  if (!app.isPackaged) return path.join(__dirname, '..');
  // In the package the code is read-only: I copy it to where the server can write next to it.
  fs.cpSync(path.join(process.resourcesPath, 'server'), own, { recursive: true, force: true });
  return own;
}

/** Tenere il computer sempre acceso (come un server). Si spegne con {"keepAwake": false} in ~/.private-agent/desktop.json. */
function keepAwake() {
  try { return JSON.parse(fs.readFileSync(path.join(os.homedir(), '.private-agent', 'desktop.json'), 'utf8')).keepAwake !== false; } catch { return true; }
}

/** Su Windows 'python' puo' essere l'alias dello Store: preferisco il launcher 'py' se risponde. */
function windowsPython() {
  const { spawnSync } = require('child_process');
  for (const candidate of ['python', 'py']) {
    const probe = spawnSync(candidate, ['-c', 'import sys; sys.exit(sys.version_info < (3, 10))'], { windowsHide: true });
    if (probe.status === 0) return candidate;
  }
  return 'python';
}

const answers = () => new Promise((resolve) => {
  const request = http.get(`${ORIGIN}/health`, (response) => { response.resume(); resolve(true); });
  request.on('error', () => resolve(false));
  request.setTimeout(1500, () => { request.destroy(); resolve(false); });
});

async function ensureServer() {
  const directory = serverDir();
  if (!(await answers())) {
    // Apps launched from Finder do not inherit the terminal's PATH (Homebrew, npm).
    if (process.platform !== 'win32') process.env.PATH = `/opt/homebrew/bin:/usr/local/bin:${process.env.PATH}`;
    const python = process.env.PRIVATE_AGENT_PYTHON || (process.platform === 'win32' ? windowsPython() : 'python3');
    const log = fs.openSync(path.join(app.getPath('userData'), 'server.log'), 'a');
    // Stays running even when the window is closed: the phone must be able to reach it.
    let command = python;
    let args = [path.join(directory, 'server.py')];
    // On Linux the server keeps the computer awake by itself, even after the window is closed.
    if (process.platform === 'linux' && keepAwake() && fs.existsSync('/usr/bin/systemd-inhibit')) {
      args = ['--what=sleep:idle', '--who=Private Agent', '--why=Server always on', '--mode=block', python, ...args];
      command = '/usr/bin/systemd-inhibit';
    }
    const child = spawn(command, args, { cwd: directory, detached: true, stdio: ['ignore', log, log], windowsHide: true });
    child.on('error', () => {});
    child.unref();
    for (let attempt = 0; attempt < 180 && !(await answers()); attempt += 1) await new Promise((done) => setTimeout(done, 1000));
  }
  return fs.readFileSync(path.join(directory, '..', 'coding-state', 'desktop.token'), 'utf8').trim();
}

async function open() {
  const window = new BrowserWindow({ width: 1000, height: 760, minWidth: 380, minHeight: 500, title: 'Private Agent', autoHideMenuBar: true, backgroundColor: '#0f1012',
    webPreferences: { contextIsolation: true, sandbox: true, nodeIntegration: false } });
  // Links open in the browser; the window stays on the local server.
  window.webContents.setWindowOpenHandler(({ url }) => { if (/^https?:/.test(url)) void shell.openExternal(url); return { action: 'deny' }; });
  window.webContents.on('will-navigate', (event, url) => { if (!url.startsWith(`${ORIGIN}/`)) event.preventDefault(); });
  try {
    const token = await ensureServer();
    session.defaultSession.webRequest.onBeforeSendHeaders({ urls: [`${ORIGIN}/*`] }, (details, callback) => {
      callback({ requestHeaders: { ...details.requestHeaders, 'X-Desktop-Token': token } });
    });
    await window.loadURL(`${ORIGIN}/`);
  } catch (error) {
    dialog.showErrorBox('Private Agent', `The server does not start. Python 3.10 or later is required.\nDetails in ${path.join(app.getPath('userData'), 'server.log')}\n\n${error.message}`);
  }
}

if (!app.requestSingleInstanceLock()) app.quit();
else {
  app.on('second-instance', () => { const [window] = BrowserWindow.getAllWindows(); if (window) { window.restore(); window.focus(); } });
  app.whenReady().then(() => {
    // Only the microphone, and only for our own page.
    session.defaultSession.setPermissionRequestHandler((contents, permission, callback) => callback(permission === 'media' && contents.getURL().startsWith(`${ORIGIN}/`)));
    if (keepAwake()) {
      powerSaveBlocker.start('prevent-app-suspension');
      powerSaveBlocker.start('prevent-display-sleep'); // niente salvaschermo e blocco schermo mentre l'app e' aperta
    }
    void open();
    app.on('activate', () => { if (!BrowserWindow.getAllWindows().length) void open(); });
  });
  app.on('window-all-closed', () => { if (process.platform !== 'darwin') app.quit(); });
}
