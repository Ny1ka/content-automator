// Handing the panel over to the Mac app, which owns it (ADR 0041): it sits on Resolve's edge and outlives
// Resolve. The app writes `shell.json` when it starts and whenever it's asked for the panel. Only an answer
// that's newer than the question counts, so a file left by an app that's gone (or replaced by one too old to
// follow Resolve) never hides the plugin's own window.
const fs = require('fs');

const HANDOFF_MS = 6000;

function answered(file, since) {
  try {
    if (fs.statSync(file).mtimeMs < since) return false;
    process.kill(JSON.parse(fs.readFileSync(file, 'utf8')).pid, 0); // throws if it's gone again
    return true;
  } catch {
    return false;
  }
}

/** Resolves to true once the Mac app has answered, or false after `ms` (or never, with Infinity). */
function waitForAnswer(file, since, ms = HANDOFF_MS, every = 200) {
  return new Promise((done) => {
    const check = () => {
      if (answered(file, since)) return done(true);
      if (Date.now() - since > ms) return done(false);
      setTimeout(check, every);
    };
    check();
  });
}

module.exports = { answered, waitForAnswer };
