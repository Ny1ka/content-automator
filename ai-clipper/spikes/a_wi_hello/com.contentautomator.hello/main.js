// Spike (a): Workflow Integration hello world.
// Sandboxed renderer + context isolation (the model Resolve >= 19.0.2 enforces).
// Checks: the plugin loads, the Resolve JS API answers, In/Out + markers are
// readable from JS, and the renderer can reach a localhost engine daemon.
const { app, BrowserWindow, ipcMain } = require('electron');
const path = require('path');
const WorkflowIntegration = require('./WorkflowIntegration.node');

const PLUGIN_ID = 'com.contentautomator.hello';
let resolve = null;

async function getResolve() {
  if (resolve) return resolve;
  if (!(await WorkflowIntegration.Initialize(PLUGIN_ID))) throw new Error('Initialize failed');
  resolve = await WorkflowIntegration.GetResolve();
  if (!resolve) throw new Error('GetResolve returned null');
  return resolve;
}

ipcMain.handle('ca:probe', async () => {
  const t0 = Date.now();
  const r = await getResolve();
  const out = {
    wi: WorkflowIntegration.GetInfo ? await WorkflowIntegration.GetInfo() : null,
    product: await r.GetProductName(),
    version: await r.GetVersionString(),
    connectMs: Date.now() - t0,
  };
  const project = await (await r.GetProjectManager()).GetCurrentProject();
  out.project = project ? await project.GetName() : null;
  const tl = project ? await project.GetCurrentTimeline() : null;
  if (tl) {
    out.timeline = await tl.GetName();
    out.startFrame = await tl.GetStartFrame();
    out.markInOut = await tl.GetMarkInOut();
    out.markers = await tl.GetMarkers();
  }
  return out;
});

// Main-process fetch: the fallback if the sandboxed renderer can't reach localhost.
ipcMain.handle('ca:pingDaemon', async (_e, url) => {
  try {
    const res = await fetch(url);
    return { ok: res.ok, status: res.status, via: 'main' };
  } catch (e) {
    return { ok: false, error: String(e), via: 'main' };
  }
});

function createWindow() {
  const win = new BrowserWindow({
    width: 420,
    height: 640,
    backgroundColor: '#141619',
    webPreferences: { preload: path.join(__dirname, 'preload.js'), contextIsolation: true, sandbox: true },
  });
  win.loadFile('index.html');
}

app.whenReady().then(createWindow);
app.on('window-all-closed', () => {
  WorkflowIntegration.CleanUp();
  app.quit();
});
