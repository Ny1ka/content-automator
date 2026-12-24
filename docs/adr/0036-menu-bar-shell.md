# ADR 0036: The menu-bar app's native shell

- Status: proposed (2026-12-23). The shell build waits on Nyika approving the Rust toolchain (over 50 MB).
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
