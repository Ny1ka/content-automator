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
- [ ] Segments: put a few music tracks in your Library's `music/` folder (optionally a sidecar
  `<track>.json` with `{"mood": ["chill"]}`). In Clips › Segments, pick a segment (Detected, Markers,
  pasted timestamps, or Find), keep the Long-form preset and Build. Watch the render: are breaks cut,
  is the music level right, does it duck under your voice, and do the loops and fades sound OK?
  In Resolve, check the music sits on A3 and set its level and Fairlight sidechain by hand.
- [ ] Clip review (CHECKPOINT 3): read `ai-clipper/eval/results/m35_stream_vod_2026-07-18.md` and the
  judgements in `ai-clipper/eval/judgements/`. Claude judged every returned clip from the transcript;
  mark where you disagree. Then run Detect clips on a fully indexed VOD of yours (ideally with its chat
  export) and approve or reject the top 15. Those picks become the labels for tuning Tier 0 and the
  Twitch weights.
- [ ] Decide on `design/proposals/PanelHeader-offline-copy.md` ("Resolve not found" shows when
  Resolve is merely closed).
- *Claude verified:* recorded Helix responses (paging, rate limit, expired token), the device flow,
  a live Keychain round trip, and a live index with a chat file. Not verified: real Twitch data.
- *Claude verified (M3.4):* a 6.3 min long-form build of the ranking VOD with a synthetic test tone as
  music (FFmpeg one-pass and 4-part chunked renders match: 1080p60, −14.2 LUFS) and its Resolve
  timeline (10 A3 beds, no gaps). Not verified: how real music sounds, or beat sync on real tracks.

## Phase 4 (CHECKPOINT 4): style packs

- [ ] Presets tab: make a preset from Vertical short, change a few values, add two reference files,
  duplicate it, export it as a `.zip` and import it back. Set it as the default for new shorts and build
  a short with it.
- [ ] Sound events: on a VOD you know well, Detect clips and check the "Laughing ×N" / "Screaming"
  badges against what happens. The precision numbers in `ai-clipper/eval/results/sounds_ranking.md`
  are Claude's judgement from transcripts, not yours.
- [ ] Inserts: measure 2–3 shorts that cut in memes, screenshots or clips (`engine measure <files…>`).
  Check that the inserts found match what you see (start, end, kind, full screen or part of it). Look at
  the keyframes in the index's `inserts/` folder and at the line before each.
- [ ] Creator preset: add 10+ clips of one creator to a preset and measure them. The values the summary
  marks as the creator's signature should be what you'd say they always do.
- [ ] Learn Style: in a preset with 2–3 reference files, run Learn style (panel, or
  `engine learn <preset>`). Read `style.md` and open `report.html` in the preset folder. Do the rules
  match the references? Is what's marked "Always" what you'd say the style always does? Build a short
  with the preset and compare it with a reference.
- [ ] Style check: build 3–4 shorts with a learned preset and look at each style score (Jobs, and
  Presets for the latest). Do higher scores look more like the references to you? Note any short that
  scores high but looks off, or the other way round: that's what tunes the tolerances.
- [ ] Spelling flags: on a build that names people or places, check that "Check the spelling of"
  lists the names the captions got wrong, and not ordinary words.
- [ ] Caption pop: build a Vertical short and watch a few caption cards appear: they should grow in
  quickly (about a tenth of a second), in the FFmpeg render and in Resolve.
- [ ] Measuring references: download 2–3 shorts in a style you'd like to copy (any creator's; links are
  for M4.4, files work now) and run `uv run python -m engine measure <files…>` from `ai-clipper/`.
  Check the summary against what you see: cuts per minute, zooms (smooth or punch, how far), the
  facecam layout, caption words, position, size and font. Note anything wrong.
- *Claude verified (M4.2):* the analyzers on two engine renders with a known edit
  (`ai-clipper/eval/results/m42_measure.md`): every zoom found, at the right scale (exact for punches,
  about 2% low for smooth zooms); both jump cuts; caption pop-in told apart; the pop effect found at every
  zoom and named; fonts, sizes and colours right; both renders at −14 LUFS. Not verified: references
  from the wild, a whoosh mixed under speech (missed).
- *Claude verified (M4.3):* inserts on the same two shorts with five synthetic inserts each
  (`ai-clipper/eval/results/m43_inserts.md`): 10/10 found, 0 false, kind and placement right for all,
  and layout, cuts and zooms unchanged by them. Not verified: real inserts (slides, fades, borders), the
  VLM labels (Tier 2 off), and a creator preset from many real clips.
- *Claude verified (M4.4):* Learn Style on two renders with a known edit (`ai-clipper/eval/results/m44_learn.md`).
  The preset values were right. The pop at the zooms was found by pooling and named. Inserts were marked
  "Varies". The report had all 15 frames. Repeat runs were identical. Not verified: links (no
  downloader), real creator clips, and a useful Tier 1 rewrite of `style.md` (it changed symbols, so the
  template was kept).
- *Claude verified (M4.5):* the style check on three 50 s builds (`ai-clipper/eval/results/m45_check.md`).
  Truth preset on its references' window scored 100, on new footage 73 (zoom rate fixed by a retry; the
  footage's own scene changes flagged), and an "Off" preset 20 with captions, zooms and cuts out of range.
  Not verified: whether the scores match your eye, tolerances on real creator references, smooth zooms
  under about 1.1×.

## Phase 5 (CHECKPOINT 5): media library and inserts

- [ ] Media library: put a handful of your own memes, reaction pictures and clips in the Library folder's
  `memes`, `reactions`, `images` and `clips` folders (names don't matter). Run `engine library scan`, then
  `engine library search "<what's in one>"` for a few. Is the right file first? Try it with and without
  the picture-search model (`engine models get clip --yes`).
- [ ] Online sources: turn on Wikimedia Commons, and Pexels/Freesound with your own free keys. Build a
  short where you name a famous place or person. Was the right picture used? Open the `.credits.txt` next
  to the render and check the credit and licence against the file's Commons or Pexels page.
- [ ] Links as references: add 2–3 YouTube Shorts / TikTok / Instagram links to a preset and run Learn
  style. They should download (Settings › Storage › Reference downloads), measure and appear in the
  report like files do.
- [ ] Inserts in a build: make a preset from one with inserts in its references (or set
  `inserts.enabled`) and build 3–4 shorts from a VOD where you name things. For each insert ask:
  - Does it fit the line?
  - Is it on time?
  - Would you have put one there?

  Then check the misses:
  - Every dropped insert should be in the build's report with a reason.
  - No short should have a black gap where an insert was left out.
- [ ] Slots to fill: in Resolve, open a build with a "Slot to fill" marker. The placeholder on V3 should
  be disabled, and the marker's note should name the line. Drop your own picture on it and enable it.
- [ ] Friends' names: on a stream where you talk about friends by first name, check that no stranger's
  picture (a town, a footballer with the same first name) appears.
- [ ] Callbacks: index a stream with its chat export (TwitchDownloader JSON) and build shorts with a
  preset that uses screenshots and clips.
  - **Chat cards:** do they show the message you were reading or answering, starting when you start
    reading it?
  - **Instant replays:** does a replay after a scream show what you screamed at, framed like the
    gameplay?
  - **Never shown:** a link, or a message you didn't read out or answer.
- [ ] Simpler panel (design/proposals/SimplerPanel.md): open each tab cold, as a new user would.
  - Is the main thing to do obvious without scrolling?
  - Can you still find every setting you'd want? (Fine-tune, What it learned, All N measurements,
    More settings.)
  - Note anything you had to hunt for, and anything folded that you change often.

## Phase 6 (CHECKPOINT 6): polish

- [ ] Polish in Resolve, end to end: build a short, open it in Resolve and set In/Out over a moment.
  - In the Polish tab, choose Read selection, then try:
    - "no zoom here";
    - "make the captions bigger";
    - "black and white for this bit";
    - "cut the pause".
  - Each should make a new `_v{n}` timeline in about a second. The old timeline should be unchanged, and
    nothing outside your range should move except for what a cut ripples.
- [ ] Undo: revert to an earlier version in the version list. Resolve should switch to that timeline.
  Polish again: the new version should build on the one you reverted to.
- [ ] Hand edits (ADR 0034, and the ADR 0003 check):
  - **Trivial:** trim a caption and drag a sound effect in Resolve, then polish something else. The trim
    and the move should still be there in the new version.
  - **Footage:** trim a V1 clip by hand, then polish. You should get a fresh timeline and a warning, and
    your edited timeline should be unchanged.
- [ ] Review markers: add two noted duration markers ("swap the meme", "too long"). Read selection
  should list each one with its note.
- [ ] Preset suggestions: shrink zooms three times on different shorts made with one preset. The Polish
  tab should offer to make that preset's zooms smaller. It must not change the preset until you choose
  Update.
- [ ] Wording: ask for changes the way you'd naturally say them. Note any request it misread or refused
  when it shouldn't have.


## Phase 7: hardening

Claude installed the .pkg on 2026-12-26 (your password, four times) and checked:
- **The basics:** the CLI, the engine agent, the panel plugin and the menu-bar app all landed. The engine
  runs on its bundled Python.
- **A real job:** index → detect → build → OTIO export on a test video, through the login agent.
- **Resilience:** launchd restarts a killed engine in about 2 s, and an upgrade restarts the menu-bar app.
- **The popover:** it reconnects, Build the best moment works, and Play opens the render.

That found and fixed three bugs that only an installed copy hits (Homebrew PATH, a write into the
read-only engine folder, the old app staying open on upgrade), plus a slow style check. What's left for
you below: logging out and in, and the Resolve panel inside Resolve.

- [ ] Installer: build it (`cd ai-clipper && uv run python -m installer.build`), then double-click
  `dist/ContentAutomator-<version>.pkg`. It asks for your password, because it's unsigned and installs into
  /Library. Afterwards:
  - **CLI:** `content-automator agent status` should show it loaded with a pid.
  - **Panel:** restart Resolve. The panel should connect without you starting anything in Terminal.
  - **Menu-bar app:** it should open by itself after the install, from `/Applications`.
  - **After a restart:** log out and back in. The engine and the menu-bar icon should both be back.
- [ ] First run on the installed copy: download the speech model and Qwen from the Models step. Then index
  a VOD: it shouldn't stop to download anything.
- [ ] OTIO export (M7.3). Run `uv run python -m engine export otio --job <job> --deliverable <d>`, then
  import `Renders/<job>/<timeline>_otio/<timeline>.otio` from that folder:
  - **Free DaVinci Resolve:** File › Import › Timeline. Nothing should be offline. Captions should be on
    V4, and sound effects on A2 at their hits.
  - **Premiere Pro:** File › Import the `.xml` beside it. Premiere isn't installed here, so this is
    untested.
  - **Both:** compare the result against the printed "redo by hand" list.
- [ ] Menu-bar app (M7.2). Build it (`cd panel && pnpm exec tauri build`), then open
  `panel/src-tauri/target/release/bundle/macos/Content Automator.app`. It has no Dock icon, only one in the
  menu bar (⌘-drag it out from behind the notch if your menu bar is full).
  - **Popover:** click the icon. Index a VOD should open a file picker, and Play on a ready render should
    play it.
  - **I'm streaming:** turn it on. The icon should change to pause bars.
  - **Window and Quit:** Open the full window, close it (the icon stays), then Quit.
  - **Open at login:** right-click the icon and tick it. Log out and in: the icon should come back. Untick it,
    and it shouldn't come back the next time.
- [ ] Windows (M7.4, ADR 0038): only a spike so far, so there's nothing to install. If you have a Windows PC
  with Resolve Studio, note its GPU (NVIDIA, Intel or AMD). That decides the video encoder the port
  targets first.

## New edit

Claude tested the engine side on a real index (2026-12-26): a new style from one reference, a saved
style, an explicit window and style changes all finished with a style score. The screens are tested with
a fake engine at 360 and 560 px, with axe. Claude also installed the build: the installed engine made a
New edit, and the popover's New edit button opens the window. Your install hasn't done its first-run
setup yet, so that comes up first. What needs you:

- [ ] **The whole flow, with your own videos.** Open the menu-bar app and click New edit. Then:
  - drop one or two reference videos (or paste a link) and name the style;
  - drop a VOD and write a sentence, e.g. "a 60-second funny short of the part where I lose, big
    captions";
  - check the chips say what you meant, then click Edit video.

  It should end with an edit you'd post after small fixes. Note anything it got wrong, and in which step.
- [ ] **A folder of VODs.** Click "Use your recordings folder" (or Choose folder), describe a part you know
  is in one of them, and click Edit video. It should edit that part from the right video. The first time,
  it reads each new video (a few minutes an hour of footage); a second edit of the same folder should
  start in about a minute.
- [ ] **Dragging from Finder.** Drop a video on each drop zone, in both places:
  - the Resolve panel (Workspace › Workflow Integrations);
  - the menu-bar window.

  Both should take the file. If one says "Dropping doesn't work here", the Choose file button still
  should.
- [ ] **Open in Resolve.** With Resolve open on a project, click Open in Resolve on a finished edit. The
  timeline should appear in that project and become the current one.
- [ ] **Use … instead.** Click one of the other moments. It should make a new edit of that part, in the
  same style, without learning the style again.


## Phase 8: the chat UI

### The panel's window (ADR 0041; tested only against a stand-in for Resolve)

- [ ] **Opening Resolve** with the panel free: it slides over and attaches to the window with the timeline, not
  the Project Manager.
- [ ] **Following:** drag and resize Resolve. The panel keeps up without a visible gap.
- [ ] **The glass** looks right over a real timeline, a white window and a black one, in light and dark.
- [ ] **Focus:** click between Resolve and the message box. Typing goes where you clicked, and Resolve's
  shortcuts work again after one click on Resolve.
- [ ] **Minimize** and come back from the tab. The tab doesn't cover anything you need.
- [ ] **Full screen** (macOS), a **second display**, and Resolve's **dual-screen layout**.
- [ ] **Resolve's own dialogs** (Project Settings, a file picker) show in front of the panel.
- [ ] **Workspace › Workflow Integrations › Content Automator** opens the Mac app's panel. With the Mac app
  removed, it shows a window of its own.
- [ ] **Quit Resolve:** the panel comes loose in the same place, with the same chat.
- [ ] **The menu-bar icon** while another app covers Resolve: Resolve and the panel come to the front.

### The chat (ADR 0042)

- [ ] **A real edit:** "a short of my best moment" on your last streams, with Resolve closed and again with it open.
- [ ] **The replies** sound right to you: short, plain, and true about what was made.
- [ ] **How you'd really say it:** try ten requests in your own words. Note any it asks about or gets wrong.
- [ ] **Close every window** during an edit. The notification arrives, and the chat has the finished edit.
- [ ] **Dropping from Finder** onto the panel, over Resolve and free, with one video, several, and a folder.
- [ ] **Add footage** picks videos and folders in the same dialog, and the dialog shows in front of the panel.
- [ ] **Open in Resolve** on an older card of the same video opens that version, not the newest.
- [ ] **VoiceOver:** each new reply is read once, and the working line says its step and the time left.
- [ ] **Close the lid** during an edit and open it again. The edit goes on.

### Changing an edit (ADR 0043)

- [ ] **Ten changes in your own words,** on a real edit. Note any it misses or gets wrong: they become test cases.
- [ ] **A range in Resolve:** set In and Out, plus button, "Use the range in Resolve", ask for a change, Apply. Only
  that part changes, and the new timeline opens.
- [ ] **Notes in Resolve:** three markers with notes and a length, then "do my notes". The plan has a line for each.
- [ ] **An edit by hand:** move or restyle something in Resolve, then ask for a change. Your edit is still there, and
  the reply says so.
- [ ] **An older timeline:** switch Resolve to version 1 after a change, and use a range. It says the part is from
  version 1 and changes nothing.
- [ ] **Resolve closed:** plus button, "Pick a part of this edit". The video plays in the panel, the picture follows
  the handles, and the change lands where you picked.
- [ ] **Undo and versions:** Undo, then the list behind the title. With Resolve open, its timeline switches too.
- [ ] **VoiceOver:** the picker's handles read as Start and End with their times.

### Without Resolve (ADR 0044)

- [ ] **Quit Resolve while an edit is being built** in it. The edit still arrives, as a video, and the reply says why.
- [ ] **Quit Resolve with an edit open:** the panel comes loose, one line says Resolve is closed, and the main button
      says Play. Open Resolve again: the line goes and the button says "Open in Resolve".
- [ ] **Play** in the panel, with sound: over Resolve, free, and at the smallest size. Minimize while it plays: it stops.
- [ ] **Notifications:** start your first edit. macOS asks if the app may show them. Allow it, close the panel and wait.
      Clicking the notification opens that chat. There's only one for each edit.
- [ ] **Not allowed:** say no (or turn them off in System Settings). You still get the plain one.
- [ ] **"Export the timeline"** and import the .otio in Resolve, and the .xml in Premiere if you have it.

### Loose wording (ADR 0045)

- [ ] **Five changes said as sloppily as you'd type them.** Where it offers buttons, is what you meant one of them?
- [ ] **Say one of those again** after pressing its button. It should just know.

### Plan lines (ADR 0046)

- [ ] **Ask for four sloppy changes at once.** Leave out a wrong line with its x. The rest stays and applies.
- [ ] **"You said…"** under a line helps you see a wrong guess, and isn't there when it's obvious.

### Clips and questions (ADR 0047)

- [ ] **"Show me the best moments from last night"** on a real stream. Are they moments you'd post? Is the reason true?
- [ ] **"Clips where I talk about…"** something you remember, and something that never happened.
- [ ] **Play a clip** with Resolve open (on its timeline) and closed (in the panel, with sound).
- [ ] **Tick three and build.** Three videos arrive, and "make the second one shorter" changes the right one.
- [ ] **Five questions about a stream** you remember well. Are the times and quotes right?
- [ ] **VoiceOver:** each clip reads its title, time and reason, and says when it's picked.

### Styles and Settings (ADR 0048)

- [ ] **Learn a style** from a video or several clips by one creator, in Settings and by dropping them in the chat.
- [ ] **"From now on…"** with something you always end up changing. Make an edit: is it there? Undo it: is it gone?
- [ ] **Make the same change on three edits.** It should ask once if you want it in your style.
- [ ] **What edits include:** turn zooms off, make an edit with no style, then ask for one with zooms. You get them.
- [ ] **DaVinci Resolve:** with it open and "Open edits in Resolve" off, an edit arrives as a video. With it closed and
      "Build in Resolve anyway" on, you get a timeline when you open Resolve.
- [ ] **Appearance:** Light, with the panel free. Open Resolve: it turns dark, and light again when Resolve closes.
- [ ] **A Twitch link with markers,** for a stream where OBS started a few minutes before or after. Are the markers in
      the right place?
- [ ] **VoiceOver:** in the list of styles, each one says if it's picked, and its arrow says "Open" and the name.

### Twitch clips and essential edits (ADR 0049)

- [ ] **Paste a link to one of your own Twitch clips** with "remove the silence and make it vertical", once with your
      usual style and once with "No style". Is it the clip, and does the edit feel right?
- [ ] **Two or three clip links in one message.** Each becomes its own edit.
- [ ] **A link to a whole stream.** It says it doesn't download those, and what to do instead.
- [ ] **Listen to the cuts:** "cut out the part where I…", "cut the ums", "end it right after I say…". No word is
      clipped and nothing you wanted is gone.
- [ ] **Something that isn't in the video:** it says so, and the edit stays as it was.
- [ ] **With Resolve open and "Open edits in Resolve" on,** a new edit with "cut the first 5 seconds" arrives as a timeline,
      already cut.
