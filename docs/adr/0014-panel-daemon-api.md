# ADR 0014: Panel ↔ daemon API, settings, first run (M2.5)

- Status: accepted (2026-12-19)
- Code: `ai-clipper/engine/{settings,panel_api,daemon}.py`, `panel/src/{api,app,jobs,settings,firstrun}`

## Decisions

- **Browser auth.** Browsers can't set headers on a WebSocket, so the panel sends the daemon token as
  the subprotocol `ca.token.<token>`, next to `ca.v1`. The daemon accepts either that or the
  `Authorization: Bearer` header the CLI uses, and selects `ca.v1` only when it was offered. The token
  stays in `daemon.json` (0600).
  - Inside Resolve, the plugin's main process reads that file and hands the URL and token to the
    sandboxed renderer over IPC.
  - In `pnpm dev`/`preview`, a Vite middleware serves `./__ca/daemon`. It sends no CORS headers, so
    only the page on the same localhost origin can read it.
- **One RPC client** (`src/api/rpc.ts`): JSON-RPC 2.0 with timeouts. It rejects pending calls when the
  socket drops, and reconnects with backoff (0.5 s, doubling, capped at 8 s). It runs discovery again
  on every attempt, because the daemon's port changes when it restarts.
  - Screens use `useRpc(method)`, which reloads when the connection opens, on `job.event`
    notifications (throttled to 250 ms) and on an optional interval.
- **New daemon methods:** `resolve.status` (cached 3 s), `settings.get`/`settings.set`, `ai.status`,
  `ai.installTier2`, `storage.get`/`storage.clear`, `folders.inspect` and `vods.list`.
- **Settings** live in `settings.json` in the data dir. A patch is validated key by key against the
  defaults: unknown keys, wrong types (a bool is never an int), values outside an enum and relative
  folders are all rejected. A hand-edited file falls back to the defaults for anything invalid.
  What each setting does today:
  - `ai.tier1`/`ai.tier2` set the router order for `ca build` (Rules always stays last).
  - `folders.renders` is the default output folder for `ca build`.
  - `first_run_done`, `headless` and `default_preset` drive the panel.
  - `resource_mode` and `pause_while_live` are stored only. M2.6 applies them (worker niceness and
    concurrency; detecting OBS streaming).
  - `media_sources.*` are stored only, until M5.2.
- **Clear storage** deletes only hash-named directories that live directly under
  `<data>/index/` (never a symlink) and the rows of the AI answer cache. VODs, renders, edits, models
  and Resolve projects are never touched. It refuses while any job is queued or running, and the
  panel asks for confirmation first.
- **Tier 2 download** is a job (`tier2.install`: env → packages → model). It runs only when the user
  clicks Download (consent; ADR 0007), can be cancelled (the subprocess is terminated), and while
  active it's deduplicated.
- **Index ETA**: the time left at the average rate so far, once 5% is done and 5 s have passed.
- **First run** follows the approved mockup (CHECKPOINT 2a):
  1. Resolve check, with "Keep going headless" (stored as `headless`).
  2. Folders.
  3. The optional model.
  4. A built-in preset, which then becomes `default_preset`.
  Twitch, cloud keys and learned presets are shown as "coming in a later version", disabled, rather
  than hidden.
- **Components added** to the panel from the approved proposal (`design/proposals/SettingsAndFirstRun.md`):
  `chevron-left`, `PanelHeader` `onBack` (and `connection={null}` to hide the badge when there's no
  engine to ask), `Toggle` `labelledBy`/`describedBy`, `SettingRow` and `SettingsSection`.

## Verification

- Python: settings validation, subprotocol auth (accepted, wrong token, missing token), every method
  over a real daemon, storage clearing (it keeps a symlinked hash dir's target, non-hash dirs and
  renders), the busy refusal, folder scans, a cancellable install subprocess, AI switches reaching the
  router, and the ETA.
- Panel: unit tests for the RPC client (subprotocols, events, reconnect with rediscovery) and for job
  mapping, plus shell flows against an in-memory fake daemon (`tests/fakeDaemon.ts`): job queue and
  cancel, New job → index, settings writes, the storage confirm, and both first-run paths.
- Playwright drives the same fake daemon over a mocked WebSocket. It covers:
  - screenshots of Jobs, Settings and first run at 360/560 px, and the engine-down screen
  - axe on every screen and every first-run step
  - the file:// build with an injected `caHost`, as inside Resolve
- Live: the real daemon in a scratch data dir with the built panel in Chrome. First run went through,
  `settings.json` was written, and a 12 s VOD indexed from New job in 45 s with live stage progress.
  There were no console errors.
