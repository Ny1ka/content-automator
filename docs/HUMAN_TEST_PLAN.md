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

## Phase 3 (CHECKPOINT 3): context and clips

- [ ] Twitch: register an app at dev.twitch.tv/console (category Application Integration, client
  type Public, any OAuth redirect such as `http://localhost`). In Settings › Twitch, paste the client
  ID, Connect Twitch, enter the code on twitch.tv/activate. The panel says "Connected as <you>".
- [ ] Index a VOD with its Twitch link and a TwitchDownloader chat export. Check that `twitch.json`
  in the index folder lists your viewer clips and markers at the right times. Then check that Detect
  Clips ranks your viewer-clipped moments and chat spikes higher.
- [ ] Clips: on an indexed VOD, Detect clips, then review in the Clips tab inside Resolve. Space
  should put In/Out on a "CA review · <VOD>" timeline in your open project. Approve a few with A and
  Build them. Judge whether the picks and titles are moments you'd clip.
- [ ] Decide on `design/proposals/PanelHeader-offline-copy.md` ("Resolve not found" shows when
  Resolve is merely closed).
- *Claude verified:* recorded Helix responses (paging, rate limit, expired token), the device flow,
  a live Keychain round trip, and a live index with a chat file. Not verified: real Twitch data.

