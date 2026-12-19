# Panel

The Content Automator panel: a DaVinci Resolve Workflow Integration plugin (React + TypeScript, Vite).
It talks only to the engine daemon on 127.0.0.1 (ADR 0013).

```sh
pnpm install
pnpm dev            # http://localhost:5178 (the gallery is at #/gallery)
pnpm test           # unit tests + token guard (regenerates src/styles/tokens.css first)
pnpm typecheck
pnpm e2e            # build, then Playwright in the installed Chrome: screenshots at 360/560, axe, keyboard, reduced motion
pnpm e2e:update     # re-baseline screenshots (review the PNGs in e2e/__screenshots__ before committing)
pnpm package        # build/com.contentautomator.panel; then run its install.sh (admin) and restart Resolve
```

- `src/ui/`: ports of `design/system` components (same names, props, `ca-` classes, CSS variables).
- `src/styles/tokens.css` is generated from `design/system/tokens.json`; never edit it.
- `tests/tokenGuard.test.ts` fails on raw hex colors or pixel sizes that a token names.
