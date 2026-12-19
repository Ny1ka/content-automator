# ADR 0013: Panel foundation (M2.3)

- Status: accepted (2026-12-19)
- Code: `panel/`

## Decision

- **Stack:** React 18 (the version the design system's reference bundle targets), TypeScript strict,
  Vite, pnpm. Vitest with Testing Library for units; Playwright with axe-core for screenshots and
  accessibility, driving the **installed Google Chrome** (`channel: 'chrome'`). This avoids downloading
  Playwright's browsers, which would go over the 50 MB dependency limit.
- **Port, don't import:** `src/ui/<Component>.tsx` re-implements all 30 exports of
  `design/system/components/bundle.js` with the same names, props, `ca-` classes and CSS variables.
  Each has its own CSS split from `bundle.css`. A unit test asserts parity with the bundle's export list.
- **Tokens:** `scripts/gen-tokens.mjs` writes `src/styles/tokens.css` from `tokens.json` before every
  dev/build/test run. The output is identical to `design/system/tokens.css`.
- **Token guard:** fails on any hex colour in `src/`, and on pixel values that equal a token of the
  property's family: spacing props vs `space-*`, sizes vs `control-*`/`lane-h`, radii vs `radius-*`.
  Type sizes stay raw (type tokens are classes, not variables). The guard has a self-test.
- **Build for file://:** the plugin loads `dist/index.html` from disk. The build is one classic,
  deferred IIFE script (module scripts need CORS, which file:// can't give). A Playwright test opens
  the build from file:// and checks that it renders with no errors.
- **Plugin shell** (`plugin/`): Electron main with a sandboxed, context-isolated renderer. The preload
  exposes only `caHost.daemonInfo()` (port + token from the user-only `daemon.json`) and
  `caHost.resolveStatus()`. `WorkflowIntegration.node` is copied from Resolve's SDK at install time,
  not redistributed.

## Deviations from the reference (improvements, kept minimal)

- Tabs: arrow keys, Home and End move between tabs and select them (the WAI-ARIA tabs pattern). The
  reference used a roving tabindex without key handling, so keyboard users couldn't reach other tabs.
- PanelHeader: the product name stays on one line and truncates. At 360 px with the offline badge and
  Retry, the reference wrapped it inside the 40 px bar.
- Reduced motion: one global rule stops every transition and animation (the reference listed some).

## Open

- ~~The daemon authenticates WebSockets with an `Authorization` header, which browsers can't set.~~
  Done in M2.5: the token also rides as a `ca.token.*` subprotocol (ADR 0014).
- Rejected ClipCards fail AA contrast through the system's 55% opacity. axe excludes them pending
  `design/proposals/ClipCard-rejected-contrast.md`.
- Loading inside Resolve (Electron + WorkflowIntegration.node) needs the GUI and an admin install,
  so it's verified at CHECKPOINT 2.
