# ADR 0035: Packaging: an offline .pkg, a login agent, models at first run

- Status: accepted (2026-12-23). M7.1 of the master prompt (Phase 7 "Packaging").
- Code:
  - `ai-clipper/installer/build.py` (`uv run python -m installer.build`);
  - `engine/agent.py`, plus `engine agent install|uninstall|status`;
  - the daemon's `daemon.lock`;
  - `engine/panel_api.py` (`find_uv`, `speech.install`, `ai.installSpeech`);
  - the panel's first-run Models step.
- Tests:
  - `tests/test_agent.py`. The real launchctl round trip runs with `CA_TEST_AGENT=1`.
  - `tests/test_installer.py`.
  - The first-run speech-model test in `panel/src/app/App.test.tsx`.

## Decisions

**1. The login agent.** It is `~/Library/LaunchAgents/com.contentautomator.engine.plist`.
- It runs `python -m engine.daemon` with `RunAtLoad` and `KeepAlive: {SuccessfulExit: false}`: restart
  after a crash, not after a clean stop. It uses `ThrottleInterval` 30 and `ProcessType` Background.
- Logs go to `~/Library/Logs/content-automator/daemon.log`, and no secrets go in the plist.
- `engine daemon start` kick-starts the agent when one is loaded. Installing hands over from a manually
  started daemon.

**2. One engine at a time.** The daemon holds an exclusive `flock` on `<data>/daemon.lock`. A second copy
logs "another engine daemon is running" and exits 0, so launchd doesn't loop. Before this, two daemons would
have worked the same SQLite queue.

**3. The installer is one offline .pkg** (154 MB). Nothing is fetched when it installs.

| Path | What |
|---|---|
| `/Library/Application Support/Content Automator/runtime/python` | uv's standalone CPython 3.13 (relocatable), with the locked runtime dependencies copied into its site-packages. Built with `uv sync --frozen --no-dev --offline`. Bytecode is precompiled, because the installed folder is root-owned. |
| `…/engine` | The engine's source (tracked and untracked-but-not-ignored files), minus tests, eval, spikes and bench. |
| `…/bin/content-automator`, `…/bin/uv` | The CLI launcher, and uv for the Qwen download's environment. |
| Resolve's Workflow Integration Plugins folder | The panel plugin. |
| `/Applications/Content Automator.app` | The menu-bar app (ADR 0036), built with `tauri build`. Leave it out with `--no-menubar`, which needs no Rust. Added 2026-12-24; the .pkg is now 157 MB. |

- The postinstall links `/usr/local/bin/content-automator` and installs the login agent as the console
  user. Then it turns on the menu-bar app's "Open at login" and opens the app. It always exits 0, so a failed agent step never fails the install.
- Bundles are pinned non-relocatable (`BundleIsRelocatable: false`), so Installer never "follows" a moved
  copy.
- Rejected alternatives:
  - **Bundle the dev venv:** it points at the python.org framework Python (889 MB, not relocatable).
  - **Install from PyPI at install time:** that's a network call at install, and it needs a matching
    Python on the user's Mac.
  - **PyInstaller-style freezing:** fragile with the native wheels (ctranslate2, av, mlx), and it hides
    the source the launcher runs.

**4. Models at first run.** The first-run step is now "Download the models":
- **Speech to text (Whisper medium, 1.5 GB):** before this, it downloaded silently in the middle of the
  first index. The download is the same Hugging Face fetch, moved earlier.
  *2026-12-30:* the row now gets Whisper small (0.5 GB) too. Every finished edit is listened to with it, so it used to
  download in the middle of the first edit. A model that's here is loaded from its folder, without asking Hugging
  Face, and Stop ends the download.
- **Qwen3.5 2B (2.4 GB):** as before.

Each model has its own Download and Cancel. Both can be skipped.

**5. Signing and notarization are scripted but gated.** They run with `--sign-app`, `--sign-installer` and
`--notary-profile`:
- every Mach-O in the payload gets a hardened-runtime signature;
- the .pkg is signed, then `notarytool submit --wait`, then `stapler`.

This Mac has no Developer ID identity (`security find-identity -v -p codesigning`: 0). The .pkg built
here is unsigned: it installs on this Mac, but Gatekeeper refuses it elsewhere. A Developer ID costs
$99 a year and belongs to Nyika.

## Evidence (this Mac)

- **launchctl:** install → the daemon serves (`daemon.json`, `status` pid matches) → `kill -9` → launchd
  restarts it with a new pid → uninstall leaves nothing loaded or on disk. 32 s, mostly the throttle
  wait.
- **The .pkg:**
  - Built in about 50 s, with `pkgutil --expand-full` on the payload.
  - Run relocated from a scratch folder, with the whole tree `chmod -R a-w`: the runtime imports
    faster-whisper, av, ctranslate2, numpy and Pillow; `caps` and `ai status` work (Tier 1 available);
    the daemon serves RPC.
  - A second daemon exits 0, and nothing is written into the engine folder.
  - A warm start takes 0.20 s; a cold start, 1.6 s.
  - The bundled uv makes the Qwen env on the bundled Python.

## Not verified

- **A real `sudo installer -pkg` run:** it needs an admin password. It's in HUMAN_TEST_PLAN.md.
- **Signing and notarization:** no identity on this Mac.
- **Uninstalling:** there's no uninstaller yet. To remove it by hand:
  1. Run `content-automator agent uninstall`.
  2. Delete `/Library/Application Support/Content Automator`, the panel plugin folder,
     `/usr/local/bin/content-automator`, `/Applications/Content Automator.app` and
     `~/Library/LaunchAgents/com.contentautomator.menubar.plist`.
