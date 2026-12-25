# ADR 0036: The menu-bar app's native shell

- Status: accepted (2026-12-23). Nyika approved Rust, and the Tauri shell is built (`panel/src-tauri/`).
  M7.2 of the master prompt.
- Done without the shell:
  - the popover screen (`panel/src/menubar/`, `#/menubar`), with tests and e2e in both themes;
  - theme following the Mac's appearance (`panel/src/app/theme.ts`);
  - the `paused_by_hand` engine setting;
  - the mockup, `design/proposals/MenuBar.md`.

## What the shell must do

- Show a menu-bar icon with states (idle, working, paused) and open the popover (`index.html#/menubar`,
  360 px) under it. Open a full window (`#/window`, 560 px) on demand.
- Expose the host functions the panel already expects (`panel/src/api/host.ts`):
  - `daemonInfo()`: read `daemon.json` in the data dir;
  - `chooseFile()`;
  - `openPath(path)`;
  - `openWindow(tab)`;
  - `quit()`.

  It must not expose anything else: no general shell or file access.
- Start at login if Nyika wants (separately from the engine's own login agent).

## Options

| | Tauri 2 (the spec's choice) | Swift (AppKit `NSStatusItem` + `WKWebView`) | Standalone Electron |
|---|---|---|---|
| New tools | Rust via rustup (about 1 GB on disk) plus the Tauri CLI | None (Xcode 15.4 is here) | None (Node is here) |
| App size | about 5–10 MB (system WebKit) | about 1 MB | about 200 MB |
| Tray and popover | Built in (`TrayIcon`, positioned window) | Native | Built in |
| Windows (next in Phase 7) | The same code | No: macOS only | The same code |
| Bridge security | Command allowlist (capabilities) | Hand-written `WKScriptMessageHandler` | `contextBridge` |

## Recommendation

**Tauri, as the spec says.** It's the only small option that also covers the Windows step coming next in
Phase 7. Its capability allowlist matches the five host functions above. The cost is installing Rust
through rustup with the minimal profile, about 1 GB. This Mac has 49 GB free (95% full).

If Nyika would rather not install Rust, the Swift shell is the fallback: same host functions, no new
tools, macOS only. Windows would then need its own shell later.

## As built (2026-12-23)

- **Toolchain:** Rust 1.100.1 (rustup, minimal profile, plus clippy and rustfmt) and Tauri 2.
- **Build:** `pnpm exec tauri build` in `panel/` makes a 4.8 MB `Content Automator.app`, from the same
  `dist/` as the Resolve plugin.
- **Bridge:** the page sees only the app's own commands (`src/host.rs`, `src/lib.rs`):
  - `daemon_info`;
  - `choose_file` and `choose_folder`;
  - `open_path`: existing media files only, resolved through links, so never an app or a script;
  - `open_window`: an allowlisted tab;
  - `set_status`: idle, working or paused, each with its own template icon;
  - `fit_popover`: the popover fits its content, 240–640 pt;
  - `quit`.

  The capability file grants no plugin permissions. `src/api/tauriHost.ts` installs `window.caHost`.
- **Behaviour:**
  - no Dock icon (`LSUIElement`);
  - one copy at a time (a second launch opens the running one's popover);
  - left click: the popover, centred under the icon; it hides when it loses focus;
  - right click: Open the full window, Quit;
  - closing the full window leaves the app running.
- **Checked on this Mac with synthetic clicks.** All of these worked:
  - the popover connects to the engine;
  - clicking the icon toggles it;
  - Review clips opens the window;
  - the icon follows I'm streaming;
  - Quit exits.

  On this Mac the menu bar is full, so the notch half-covers the new icon. ⌘-drag it to the right.
- **Open at login (2026-12-24):** a checkbox in the right-click menu (`src/login.rs`). It writes or removes
  `~/Library/LaunchAgents/com.contentautomator.menubar.plist`, which runs `open -a <the .app>` once at
  login and never keeps it alive, so a quit app stays quit. It's the same mechanism as the engine's own
  agent, and needs no new dependency. Checked with synthetic clicks against a scratch home folder: the
  tick writes the file, the untick removes it.
- **In the installer:** `installer/build.py` builds the app and puts it in `/Applications`. The postinstall
  runs `content-automator-menubar --login-item on` as the logged-in user, then opens the app.
- **Not done yet:**
  - signing (needs a Developer ID);
  - a Windows build.
