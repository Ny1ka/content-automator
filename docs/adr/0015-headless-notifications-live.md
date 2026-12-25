# ADR 0015: Headless builds, notifications, pause while live, resource mode (M2.6)

- Status: accepted (2026-12-19)
- Code: `ai-clipper/engine/{policy,notify,build,panel_api,worker,daemon}.py`, `panel/src/jobs`

## Decisions

- **Build jobs** (`build.submit` → job kind `build`): a candidate rank or a window, presets (the
  default is the user's `default_preset`), and a target. `plan_target` applies the §7.7 rule:
  - `auto`: Resolve open → build in the open project (the user watches it) and render with Resolve;
    closed → render with the FFmpeg compiler.
  - `resolve`: always Resolve. If it's closed, `connect(launch_headless=True)` starts `Resolve -nogui`,
    builds, renders, and quits it (only an instance it launched). Headless builds go into the named
    project, or into a "Content Automator" project, never into whatever project Resolve restored.
  - `ffmpeg`: never touches Resolve.

  Progress maps the compiler's stages to Plan / Timeline / Render. The result lists each
  deliverable's video, IR, timeline name and whether it was built headless. The panel gets
  "Build shorts" on every indexed VOD (the top 5 moments from `find.candidates`) and "Show in Finder"
  on finished builds. `files.reveal` only opens paths inside the Renders folders.
- **Notifications** for finished and failed index, build and model-download jobs come from the
  daemon's event loop. That covers jobs started from the panel and from the CLI, with the panel
  open or closed. `osascript` gets the title and body as arguments (`on run argv`), never spliced
  into the script, so job names and error text can't inject AppleScript. macOS files them under
  Script Editor until the app is packaged with its own bundle (Phase 7).
- **Pause while I'm live** reads OBS's own logs (`~/Library/Application Support/obs-studio/logs`).
  OBS counts as live when it's running and its newest log has an unmatched `==== Streaming Start` or
  `==== Recording Start`. That means no network call, no OBS WebSocket password and no plugin.
  - While live, workers don't claim jobs.
  - Running jobs hold at their next progress step: they stay alive (heartbeats), stay cancellable,
    and record `held`/`resumed` events.
  - The panel says "Paused while you're live" with an icon and a reason, marks running jobs
    Paused, and marks queued ones "Starts when you're done streaming".
- **Resource mode**:
  - background: macOS background priority for the daemon (`setpriority(PRIO_DARWIN_PROCESS, BG)`,
    measured pri 31 → 4). It's reversible, and children started while it's on inherit it, including
    a headless Resolve.
  - balanced: today's low priority (nice from startup), one job at a time.
  - fast: the same priority, two workers.

  Nice can't be lowered again without root, so Fast doesn't raise priority; it raises concurrency.
  The Settings copy says exactly that.

## Verification

- Python: OBS log parsing and the watcher (newest log only, only while OBS runs), worker slots per
  mode, background applied once per change, no claim while gated, a job holding then resuming,
  notification texts and the AppleScript-injection test, daemon → notifier for a finished index job,
  the headless decision table, build validation, handler plumbing (preset, renders folder, target,
  progress), `build.submit`/`engine.status` over RPC, and reveal confinement.
- Panel: the paused banner and job states, build-stage mapping, Build shorts → `build.submit`, and
  Show in Finder. There are Playwright baselines and axe for the paused queue and the build picker.
- Live, with the real daemon in a scratch data dir (the existing index of the ranking VOD reused):
  - From the panel, Build shorts → moment 2 with Resolve closed rendered with FFmpeg in 12 s, with the
    AI title "Sketch is funny".
  - `target: resolve` with Resolve closed launched `Resolve -nogui`, built timeline
    `c02_sketch_is_funny_shorts_9x16_v2` in `content-automator-spike-m26-headless`, rendered it with
    Resolve and quit Resolve, in 110 s including launch.
  - Both renders were 1080×1920, 60 fps, 1602 frames.
  - With Background on, the daemon and the Resolve it launched ran at pri 4; Balanced put the daemon
    back to 31.

## Not verified

- A real OBS stream pausing jobs (covered by parsing tests against OBS's real marker lines, which
  were checked in this Mac's OBS logs).
- That the notification banners appear on screen. The `osascript` calls returned without errors,
  but nobody watched the screen.
