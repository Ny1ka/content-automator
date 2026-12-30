# Panel

The Content Automator panel: a DaVinci Resolve Workflow Integration plugin (React + TypeScript, Vite).
It talks only to the engine daemon on 127.0.0.1 (ADRs 0013, 0014). Start one with
`uv run python -m engine daemon start` in `ai-clipper/`; `pnpm dev` finds it through `daemon.json`.

```sh
pnpm install
pnpm dev            # http://localhost:5178 (the gallery is at #/gallery)
pnpm test           # unit tests + token guard (regenerates src/styles/tokens.css first)
pnpm typecheck
pnpm e2e            # build, then Playwright in the installed Chrome: screenshots from 320 to 560 px, axe, keyboard, reduced motion
pnpm e2e:update     # re-baseline screenshots (review the PNGs in e2e/__screenshots__ before committing)
pnpm package        # build/com.contentautomator.panel; then run its install.sh (admin) and restart Resolve
```

- `src/api/`: the JSON-RPC client and daemon discovery. `src/app/`: the window, the shell and `useRpc`.
  `src/chat`, `src/settings`, `src/firstrun`: everything there is to see.
- `src-tauri/`: the Mac app around it. `plugin/`: the Resolve plugin, which opens the Mac app's panel when it's there.
- `tests/fakeDaemon.ts`: an in-memory daemon shared by vitest and Playwright.
- `src/ui/`: ports of `design/system-v2` components (same names, props, `ca-` classes, CSS variables).
- `src/styles/tokens.css` is generated from `design/system-v2/tokens.json`; never edit it.
- `tests/tokenGuard.test.ts` fails on raw hex colors or pixel sizes that a token names.
