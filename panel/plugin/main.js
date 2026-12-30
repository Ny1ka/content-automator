// Content Automator: Workflow Integration plugin main process (Electron).
// The renderer is sandboxed with context isolation; it only sees what preload.js exposes.
const { app, BrowserWindow, dialog, ipcMain, screen } = require('electron');
const { execFile } = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { waitForAnswer } = require('./handoff.js');

const PLUGIN_ID = 'com.contentautomator.panel';
const DATA_DIR = process.env.CA_DATA_DIR || path.join(os.homedir(), 'Library', 'Application Support', 'content-automator');
let WorkflowIntegration = null;
let resolve = null;

function wi() {
  if (!WorkflowIntegration) WorkflowIntegration = require('./WorkflowIntegration.node');
  return WorkflowIntegration;
}

async function getResolve() {
  if (resolve) return resolve;
  if (!(await wi().Initialize(PLUGIN_ID))) throw new Error('Initialize failed');
  resolve = await wi().GetResolve();
  if (!resolve) throw new Error('GetResolve returned null');
  return resolve;
}

// Where the engine daemon listens (127.0.0.1, random port) and its token, from the user-only daemon.json.
ipcMain.handle('ca:daemonInfo', async () => {
  try {
    const info = JSON.parse(fs.readFileSync(path.join(DATA_DIR, 'daemon.json'), 'utf8'));
    process.kill(info.pid, 0); // throws if the daemon is gone
    return { ok: true, url: `ws://127.0.0.1:${info.port}`, token: info.token, version: info.version };
  } catch (e) {
    return { ok: false, error: String(e && e.message ? e.message : e) };
  }
});

ipcMain.handle('ca:resolveStatus', async () => {
  try {
    const r = await getResolve();
    return { ok: true, product: await r.GetProductName(), version: await r.GetVersionString() };
  } catch (e) {
    return { ok: false, error: String(e && e.message ? e.message : e) };
  }
});

const VIDEO_EXT = ['mp4', 'mov', 'mkv', 'flv', 'ts', 'm4v'];
const CHAT_EXT = ['json', 'jsonl']; // a stream's chat, saved by TwitchDownloader
const expand = (p) => (typeof p === 'string' && p.startsWith('~') ? path.join(os.homedir(), p.slice(1)) : p);

ipcMain.handle('ca:chooseFolder', async (event, defaultPath) => {
  const win = BrowserWindow.fromWebContents(event.sender);
  const r = await dialog.showOpenDialog(win, { properties: ['openDirectory', 'createDirectory'], defaultPath: expand(defaultPath) });
  return r.canceled || !r.filePaths[0] ? null : r.filePaths[0];
});

ipcMain.handle('ca:chooseFile', async (event, defaultPath) => {
  const win = BrowserWindow.fromWebContents(event.sender);
  const r = await dialog.showOpenDialog(win, {
    properties: ['openFile'],
    defaultPath: expand(defaultPath),
    filters: [{ name: 'Videos', extensions: VIDEO_EXT }],
  });
  return r.canceled || !r.filePaths[0] ? null : r.filePaths[0];
});

// Videos and folders in one dialog (macOS allows both at once).
ipcMain.handle('ca:chooseFootage', async (event, defaultPath) => {
  const win = BrowserWindow.fromWebContents(event.sender);
  const r = await dialog.showOpenDialog(win, {
    properties: ['openFile', 'openDirectory', 'multiSelections'],
    defaultPath: expand(defaultPath),
    filters: [{ name: 'Videos and saved chats', extensions: [...VIDEO_EXT, ...CHAT_EXT] }],
  });
  return r.canceled ? [] : r.filePaths;
});

// The Mac app owns the panel (ADR 0041). This plugin only asks for it.
const MAC_APP = 'com.contentautomator.menubar';
const SHELL = path.join(DATA_DIR, 'shell.json');

function openMacApp(since) {
  return new Promise((done) => {
    execFile('/usr/bin/open', ['-b', MAC_APP], (err) => done(err ? false : waitForAnswer(SHELL, since)));
  });
}

/** The Mac app turned up late: it shows the panel now, so this window goes, once nothing is half-typed in it. */
async function giveWay(win, since) {
  await waitForAnswer(SHELL, since, Infinity, 1000);
  for (;;) {
    if (win.isDestroyed()) return;
    const typed = await win.webContents
      .executeJavaScript("[...document.querySelectorAll('textarea, input[type=text]')].some((e) => e.value)")
      .catch(() => false);
    if (!typed) return win.close();
    await new Promise((r) => setTimeout(r, 1000));
  }
}

/** No Mac app: the panel in a window of the plugin's own, at the right edge of the screen Resolve is on. */
function createWindow() {
  const area = screen.getDisplayNearestPoint(screen.getCursorScreenPoint()).workArea;
  const width = 380;
  const win = new BrowserWindow({
    x: area.x + area.width - width,
    y: area.y,
    width,
    height: area.height,
    minWidth: 320,
    minHeight: 420,
    // The system's blur shows through a clear background. `active`: or it goes flat when Resolve has focus.
    vibrancy: 'sidebar',
    visualEffectState: 'active',
    backgroundColor: '#00000000',
    titleBarStyle: 'hidden',
    trafficLightPosition: { x: 18, y: 18 },
    title: 'Content Automator',
    webPreferences: { preload: path.join(__dirname, 'preload.js'), contextIsolation: true, sandbox: true },
  });
  // The preload hands out the engine's token, so this window only ever shows the panel's own page:
  // no pop-ups, and no navigating away (a stray link must never load a web page that could ask for it).
  win.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  win.webContents.on('will-navigate', (e, url) => {
    if (!url.startsWith('file://')) e.preventDefault();
  });
  win.loadFile(path.join(__dirname, 'index.html'));
  return win;
}

app.whenReady().then(async () => {
  const since = Date.now();
  if (await openMacApp(since)) app.quit();
  else void giveWay(createWindow(), since);
});
app.on('window-all-closed', () => {
  if (WorkflowIntegration) WorkflowIntegration.CleanUp();
  app.quit();
});
