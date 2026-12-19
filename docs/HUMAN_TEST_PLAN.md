# Human test plan (final test of the whole spec)

Things Claude can't verify alone. Nyika tests them once, when the spec is finished. Each item says
where it came from and what Claude already verified, so the human test is the last step only.

## Setup

1. `cd ai-clipper && uv sync && uv run python -m engine daemon start`
2. `cd panel && pnpm install && pnpm package`, then run `build/com.contentautomator.panel/install.sh`
   (admin password). Restart Resolve and open Workspace › Workflow Integrations › Content Automator.
3. Use a throwaway Resolve project: builds go into the open project.

## Phase 1 (CHECKPOINT 1): rendered shorts

- [ ] Watch the shorts in `~/Library/Application Support/content-automator/renders/checkpoint1/` (and
  rebuild them; they predate the exact-crop fix). Judge cuts, zoom timing, captions and facecam
  framing. *Claude verified:* frame counts, geometry and the zoom maths against the IR, and the
  Resolve/FFmpeg pixel match.

## Phase 2 (CHECKPOINT 2): Resolve panel

- [ ] The panel opens inside Resolve and the header shows "Resolve connected".
- [ ] First run: the Resolve check, the folder pickers (the macOS dialog via Electron), the model
  step, and the preset.
- [ ] Jobs: New job → index a VOD; Build shorts → Build. Watch the timeline appear live in the open
  project, and the render finish. Show in Finder opens the render.
- [ ] Review the panel at 360 px and around 560 px against the design system.
- [ ] A notification appears when a job finishes (macOS lists it under Script Editor; allow
  notifications for it if none appear).
- [ ] Start an OBS recording or stream: the Jobs tab says "Paused while you're live", the running job
  holds, and it resumes after you stop.
- [ ] Decide on `design/proposals/ClipCard-rejected-contrast.md` (rejected cards fail AA contrast).
- *Claude verified:* everything above through the scripting API, a headless Resolve build+render, the
  built panel in Chrome (from file:// with the plugin host), Playwright screenshots and axe, and
  OBS log parsing against real OBS marker lines.
