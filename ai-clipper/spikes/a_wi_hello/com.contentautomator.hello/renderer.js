const out = document.getElementById('out');
const show = (label, v) => { out.textContent = label + '\n' + JSON.stringify(v, null, 2); };

document.getElementById('probe').onclick = async () => {
  try { show('probe', await window.ca.probe()); } catch (e) { show('probe failed', String(e)); }
};

document.getElementById('ping').onclick = async () => {
  const url = 'http://127.0.0.1:8765/';
  const result = { renderer: null, main: null };
  try {
    const t0 = performance.now();
    const res = await fetch(url);
    result.renderer = { ok: res.ok, status: res.status, ms: Math.round(performance.now() - t0) };
  } catch (e) {
    result.renderer = { ok: false, error: String(e) };
  }
  result.main = await window.ca.pingDaemonViaMain(url);
  show('ping ' + url, result);
};
