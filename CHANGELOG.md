# Changelog

## Unreleased: phase 8 (the chat UI)

- **One panel (ADR 0041).** It sits on DaVinci Resolve's right edge while Resolve is open and moves with it. With
  Resolve closed it's a small round window of its own.
  - **Out of the way:** over Resolve it minimizes to a tab on the edge, which shows when an edit is being made.
  - **Never interrupts:** if Resolve opens while you're typing, it waits for a pause before it moves.
  - **The menu-bar icon** opens it. "I'm streaming", Open at login and Quit are in the icon's right-click menu,
    and the old popover is gone.
- **A new look (design/system-v2):** a see-through grey panel, the Rubik typeface, light and dark.

- **The chat (ADR 0042).** The panel opens on "What do you want to edit?" with your newest edits above it.
  - **Say it in a sentence:** it answers right away, says what it understood, shows the step it's on and the time
    left, and ends with the video. "Stop", "how long left?" and "no, the other bot game" work while it's busy.
  - **Your streams by day:** "last night", "Friday's stream" and "my last 2 streams" pick the recordings.
  - **Add things:** the plus button, dropping files anywhere, or pasting a link or a path. A linked video is a style
    to copy, and a Twitch link brings that stream's chat.
  - **It keeps going** with every window closed and after a restart. A notification says when an edit is ready.
  - **Past edits** each have a chat, also those made before there were chats.
- **Change an edit by asking (ADR 0043).** "Bigger captions from 0:04 to 0:09 and no zoom at 0:15" gets one plan to
  apply or discard.
  - **Only one part:** use the In and Out range or the notes on Resolve's markers. With Resolve closed, pick the part
    on the video itself, in the panel. Several parts can each have a note.
  - **Going back:** "undo that", Undo on the change, "go back to version 1", or the list of versions behind the
    chat's title.
  - **The same moment again:** "now a square one", "make it 30 seconds".
  - **Ask about it:** "what did you change?", "how long is it?".
  - **In your own words (ADR 0045):** a small model on this Mac reads loose wording. When it isn't sure, it says what it
    didn't get and offers what you may have meant as buttons. It remembers what you pick.
  - **Leave out one line (ADR 0046):** each line of a plan has its own button to drop it. When a line is a guess, your
    own words are under it.
- **The shape you ask for wins.** "Make it vertical" with a square usual style now makes a vertical video without that
  style, and says so. A plain "short" still uses your usual style.
- **Clips to pick from (ADR 0047).** "Show me the funniest moments from last night" lists them with a picture, the time
  and why each stood out. Play them, tick the ones you want, and it builds them all.
  - **By what happens:** "clips where I talk about the bridge". When nothing matches, it says so.
  - **Several at once:** "three shorts from Friday's stream".
- **Ask about a stream (ADR 0047).** "What did I say about the bridge?", "what happened at 1:20:00?", "how many times did I
  say no way?". Answers come with times and quotes, from what's on this Mac.
- **Styles by asking (ADR 0048).** "From now on, bigger captions" or "never use zooms" changes your usual style, with an
  Undo. Learn, rename, copy, list and delete styles in the chat too. Deleting asks first.
  - **It notices:** make the same change three times and it asks if you want it in your style.
  - **Empty spots:** when an edit has a place for a picture and nothing to put there, it asks what should go in it.
- **Settings are pages (ADR 0048).** Nine rows that show what's set, and a page for each style: what it includes, the
  videos it learned from, fine-tuning, the last check, and its name.
  - **What edits include:** switch captions, zooms, sounds, pictures and music on or off for every edit.
  - **DaVinci Resolve:** choose if edits open there, or are built there while it's closed.
  - **Appearance:** dark, light, or the same as your Mac.
- **Twitch clip links (ADR 0049).** Paste a link to a Twitch clip and say what you want: "remove the silence and cut the
  first 5 seconds". It gets the clip and edits it, with your style or without one. Up to five at once.
  - **Whole streams are never downloaded.** Add the recording, or say which day's stream you mean.
- **The edits people ask for most (ADR 0049):** "cut out the part where…", "remove the silence", "trim the last 10 seconds",
  "end it right after I say gg", "cut the ums", "only keep the part about…". They work in the first message and as a change
  to an edit, with a style or without. When a part isn't in the video it says so and cuts nothing.
- **Without Resolve (ADR 0044).** Everything in the chat works with Resolve closed.
  - **Edits play in the panel.** "Where's the file?" shows it in Finder.
  - **If Resolve closes halfway,** the edit is finished as a video instead of failing.
  - **For another editor:** "export the timeline" saves files to import in Resolve and Premiere.
  - **A notification opens its chat** when you click it. macOS asks once if the app may show them.
- **A bigger optional model (ADR 0050).** Qwen3.5 9B (6.8 GB, for Macs with 24 GB of memory or more) takes the place of the
  2B. It finds "the part where I talk about…" far more often. Macs that have the 2B keep using it until then.
- **The old screens are gone (ADR 0051).** Jobs, Clips, Presets, Polish and New edit are all in the chat and Settings.
  - **First run is the first chat,** and can be skipped at once.
  - **Downloads** show how far they are and can be stopped, where you start them.
  - **A saved Twitch chat** (TwitchDownloader's file) can be added to a message with its stream.
  - **Who to give credit to** is said with the edit, and saved in a text file next to the video.
- **Plans survive a restart,** and applying one twice makes one version.
- **A style is optional.** With "No style", your words decide. New installs start there; yours stays as it is.
- **New RPCs:** `chat.list`, `get`, `send`, `act`, `stop`, `rename`, `delete`, `versions`, `use_version`, and
  `chat.event`. `clips.find` and `clips.video` find and play moments. `twitch.clip` and `twitch.haveClip` get a clip, and `polish.essentials` places cuts. `polish.request` takes several `parts`. `edit.render` makes the video of a version that has none,
  and `notify.here` lets a window show the notifications itself.
- **New:** `presets.values`, `presets.putBack` and `settings.event`; `settings.set` takes `include`, `resolve` and `appearance`.
- **Fixed:** Twitch clips and markers are lined up with your own recording when OBS started before or after the stream.
- **Fixed:** a video with an odd frame rate, like many Twitch clips, couldn't be edited from its first to its last frame.
- **Fixed:** switching the on-device AI off in Settings only reached changes to an edit after a restart.
- **Fixed:** two clips with the same title no longer become versions of one edit.
- **Fixed:** with a plan open, "make the zoom sooner at 0:16" applied that plan instead of changing the zoom.
- **Fixed:** quitting Resolve during an automatic build could start it again in the background.
- **Fixed:** a job that was running when the Mac went to sleep could fail as "couldn't read any of those videos" and
  leave the engine with one worker fewer.

## Unreleased: New edit

- **New edit (ADR 0040, design/proposals/NewEdit.md):** one screen from references to a finished edit.
  - **The steps:** pick a saved style or drop reference videos, then drop the footage and say how to edit
    it in a sentence. One button does the rest: learn, index, find the part, build, apply the style
    changes, render and check.
  - **Before it runs:** the sentence is read back as chips, with no AI: format, length, which part and
    style changes.
  - **When it's done:** the edit with its style match, Play / Open in Resolve / Show in Finder, the
    other matching moments as "Use … instead", and changes to the whole edit in words.
  - **Where it is:** the first tab of the Resolve panel and the menu-bar window, and the popover's main
    button.
  - **New RPCs:** `edit.understand`, `edit.footage`, `edit.start` and `edit.resolve`.
- **New edit on a folder:** the footage can be several videos or a whole folder. Use the recordings
  folder from Settings in one click, or choose or drop one. It reads new videos lightly, finds the right
  part in any of them, then fully indexes and edits only the one it picks.
- **A DropZone component (design/proposals/DropZone.md):** drop files from Finder in Resolve's plugin and
  in the menu-bar app, or use its button or link field.


## Unreleased: phase 7 (hardening)

- The engine can run as a login agent (M7.1, ADR 0035).
  - **Commands:** `engine agent install|uninstall|status`.
  - **Behaviour:** it starts at login and restarts if it crashes. Only one engine ever runs.
- A macOS installer (M7.1): `uv run python -m installer.build` builds one offline .pkg (154 MB). It holds
  its own Python, the engine, the panel plugin and the login agent.
  - **Signing:** scripted, but it needs a Developer ID.
- First run offers the speech-to-text model next to Qwen, so the first index doesn't stop for a 1.5 GB
  download.
- The Qwen download works from an installed copy (it uses the bundled uv and Python).
- The menu-bar app's popover (M7.2, design/proposals/MenuBar.md). It shows what's running, what's next
  and what's ready, plus Index a VOD and an "I'm streaming" switch.
  - **Themes:** it follows the Mac's light or dark appearance.
  - **Native shell:** a Tauri menu-bar app, `Content Automator.app` (4.8 MB, ADR 0036). Build it with
    `pnpm exec tauri build` in `panel/`. Its icon shows idle, working or paused.
  - **Open at login:** a checkbox in the icon's right-click menu.
  - **Installer:** the .pkg puts the app in `/Applications`, turns on Open at login and opens it.
- The Resolve plugin's window can't navigate away from the panel or open pop-ups (end-of-spec review,
  docs/reviews/2026-12-24-end-of-spec.md).
- Fixes from the first real install (2026-12-26):
  - **Engine PATH:** the login agent now has Homebrew on its PATH. Without it, every job failed for want
    of ffprobe.
  - **Read-only install:** the legacy transcript and analysis caches no longer write into the installed
    engine's folder.
  - **Upgrades:** the menu-bar app reopens on the new version.
  - **Style check speed:** zoom checks are 2–12× faster with identical results (ADR 0023). A clip of
    constantly moving footage used to stall its build for minutes.
- An "I'm streaming" pause that works without OBS (`paused_by_hand`). The engine status says why it's
  paused.
- OpenTimelineIO export for free Resolve and Premiere (M7.3, ADR 0037):
  - **Command:** `engine export otio --job J --deliverable D [--copy-media]`.
  - **Output:** one folder, the `.otio` plus a `media/` folder.
  - **Picture:** when the edit has zooms, crops or a facecam, it's rendered as one file. Captions, inserts
    and sound stay as separate tracks.
  - **What it can't carry** comes back as a list to redo by hand.
  - **Premiere:** an FCP 7 XML twin of the timeline is written beside it (M7.5, ADR 0039). A UXP panel is
    planned.
- A Windows spike (M7.4, ADR 0038). The unit tests run on a Windows CI runner: 336 pass. The rest come
  down to fonts, the test harness and the macOS-only parts. The ADR maps each to its Windows answer.
- CI installs again: it runs on macOS 26 runners. The engine job had failed at Install since phase 3.

## Unreleased: phase 6 (polish)

- Polish ops (M6.1, ADR 0031): the closed set of edits a polish request turns into (remove, set a value,
  retime, trim, extend, add, swap media, regenerate a pass, colour, volume).
  - Only the selected range changes. Items that cross its edge are split there.
  - This is checked on every result. 600 random edits a run in the tests confirm that nothing outside the
    range moves except by the ripple.
- Polish requests (M6.2, ADR 0032): common asks ("no zoom here", "captions bigger and yellow", "cut the
  pause", "music quieter", "add a vine boom on 'what'") are understood with no AI.
  - **Everything else:** one on-device model call.
  - **Unclear asks:** a vague or ambiguous request gets one question back instead of a guess.
  - **Plan preview:** every plan says, in plain words, what will change and what moves.
  - **Eval:** 52 + 16 test requests (`eval/results/m67_polish.md`). 100% of the main suite and 15/16 of the
    held-out requests come out right.
- Polish applies as a new version (M6.3, ADR 0033).
  - **In Resolve:** the previous timeline is duplicated and only the changed items are swapped (0.65 s on a
    test edit).
  - **Without Resolve:** an FFmpeg render (10.5 s for a 40 s short, request to file).
  - **Undo:** revert to any version. Nothing is deleted, and the next polish builds on the version you
    reverted to.
  - **Command:** `engine polish request|versions|revert`.
- The Polish tab in the Resolve panel (M6.4). It follows the ScreenPolish mockup: range, timeline, item
  chips, conversation, plan preview, composer and versions.
  - **Asking:** click items to aim a request at them. A question comes with one-click answers. A plan
    holds the composer until you apply or discard it.
  - **Review pass:** duration markers with a note can be planned and applied together.
  - **Slots and versions:** open "Fill this slot" markers from the tab; revert to any version.
- Preset suggestions (M6.6). After the same correction three times on one preset, the Polish tab offers to
  change the preset. Nothing changes until you choose Update. A built-in preset asks you to duplicate it
  first.
- Hand edits are safe (M6.5, ADR 0034). Before a polish patches a timeline, it checks whether you changed
  it by hand.
  - **Caption, insert, sound or music moved, trimmed or deleted:** those edits are kept as their own
    version, and the polish goes on top.
  - **Footage changed or something added:** the polish goes to a fresh timeline, and yours stays as it is.
  - **Slot markers:** a removed or filled slot takes its "Fill this slot" marker with it.
- Colour effects can cover part of an edit (black and white over a moment) in both FFmpeg and Resolve.
  FFmpeg renders apply voice gain.

## Unreleased: phase 5 (media library and inserts)

- Media library (M5.1, ADR 0027). Your media folder (Settings › Folders › Media library) gets `memes`,
  `reactions`, `images`, `clips`, `sfx` and `music` folders and is indexed on this Mac: names, folders,
  text in the picture, what Vision sees, and, with the optional picture-search model, what the picture
  looks like.
  - **Picture search model:** MobileCLIP S0, 110 MB, one-time download (`engine models get clip --yes`).
    On 43 test pictures with meaningless file names it found the right one first 95% of the time;
    without it, 47%.
  - **Commands:** `engine library scan|status|search "<words>"`.
  - **Self-made media:** text cards, chat cards and emoji stickers, made on this Mac with no rights to
    worry about.
- Online media sources (M5.2, ADR 0028), each off until you turn it on:
  - Wikimedia Commons through Wikidata: the actual picture, flag or map of a named place, person or
    thing.
  - Pexels photos and video, and Freesound effects, with your own free keys (kept in the Keychain).

  Only licences that allow use in a monetised video are kept. Every file keeps its source, licence and
  credit line.
- Learn Style takes links now: YouTube, TikTok, Instagram and other video links are downloaded small
  (yt-dlp), measured, and listed under Settings › Storage.
- Fixed: HTTPS calls failed with a certificate error on this Python (python.org builds ship without CA
  certificates). This affected Twitch sign-in too.
- Inserts in edits (M5.3, ADR 0029). A preset whose references use pictures, memes or text cards now
  puts them in its shorts, on the lines where the references would.
  - **What gets inserted:** a named thing's own picture (from your library, or from Commons when it's
    turned on), memes from your `reactions`/`memes` folders on real reactions, and self-made text cards
    for "3 hours later".
  - **When it isn't sure:** it leaves the insert out, and the footage plays as normal.
    - A picture the line points at ("look at this") becomes a slot to fill instead: a text card with
      the name, or in Resolve a disabled placeholder with a red marker.
    - A bare first name never pulls a stranger's picture off Wikipedia.
  - **Credits:** every render with others' media gets a `.credits.txt` with their credit lines.
  - **Resolve:** inserts are placed on V3, with the credit, licence and line in a marker.
  - **Format:** the edit format is now 1.1. Older edits still open.
- Callbacks from your own stream (M5.4, ADR 0030), in presets whose references use screenshots, cards
  or clips:
  - **Chat cards:** when you read out or answer a chat message, the message shows as a chat card. This
    needs a chat export added to the index.
  - **Instant replays:** when you scream or gasp at something, the gameplay just before it plays again.

## Unreleased: phase 4 (style packs)

- Detect Clips hears laughs, screams, gasps and cheers (ADR 0022), using Apple's built-in sound classifier:
  on this Mac, no download. A new `sounds` index step takes under a minute for a 2-hour VOD. On the
  ranking VOD, 10 of the top 15 moments were judged good, up from 4. Clips show "Laughing ×4" and similar.
- Presets (M4.1): make your own from a built-in one, edit its values, add up to 10 reference videos,
  rename, duplicate, delete (to a trash folder), and share as a `.zip`. Any preset can be the default
  for new shorts. CLI: `engine presets …`. Built-ins are now named Vertical short, Square short and
  Long-form.
- Reference measurement (M4.2, ADR 0023). `engine measure <videos…>` reads reference videos on this Mac
  and prints what they show and the preset values that follow:
  - cuts and jump cuts
  - smooth and punch zooms, including on a picture-in-picture facecam
  - facecam layout
  - captions: words per card, position, size, font, colours, case
  - loudness, music and colour

  On two shorts with a known edit it finds every zoom at the right scale, every cut, whether captions
  pop in, the effect reused at each zoom, the right font and size, and colours within a few levels. A
  soft whoosh mixed under talking is still missed.
- Inserted media in references (M4.3, ADR 0024). Measuring finds the memes, screenshots, photos, clips
  and text cards a creator cuts in, with:
  - where each sits (full frame, a band or a box)
  - what was said just before it
  - the effect it starts on

  It turns these into "this kind of line gets this kind of media" rules for the preset. On two shorts
  with five known inserts each, it found all ten with none false, and labelled every one right. Inserts
  no longer throw off the layout, cut and zoom readings.
- Creator presets: a preset learns from up to 50 references (was 10), so many clips of one creator can
  make one preset. Measuring now notes which values all the references agree on: the creator's signature.
- Learn Style (M4.4, ADR 0025): `engine learn <preset>` (or `presets.learn` from the panel) measures a preset's
  references and sets its values. It writes `style.md` (at most 400 words, each rule tagged "Always" or
  "Varies") and a `report.html` with frames from the references. Effects are pooled across references,
  so a creator's quiet whoosh is found from three zooms per clip. Re-learning uses cached measurements
  (seconds). Learning twice gives the same preset: ties between references no longer depend on hash order.
- Style check and auto-retry (M4.5, ADR 0026). Every rendered build is measured like a reference and
  compared with the preset's references: cuts, shot length, zoom rate and size, caption words, height and
  size, sound effects and loudness. Tolerances come from how much the references vary. It gives a style
  score (shown in Presets with the metrics under it, and in Jobs) and flags black or frozen frames,
  clipping, gaps on V1, captions off the frame and names to spell-check. Before rendering, the plan is
  checked and re-planned up to twice when cut or zoom rates are out of range; the preset is never changed.
  `engine check <video> --preset …` re-checks any render; `engine build --no-check` skips it.
- Learned pause lengths now shape the edit: a preset's "Longest pause kept" (measured or set by hand) was
  never applied. Built-in presets keep their tuned padding.
- Zooms can trigger on reactions (laughs, screams, gasps, cheers) and on emphasised words.
- Captions with the pop animation now pop in on the render (they were drawn static).
- Finished renders land on the preset's loudness target (they were about 0.9 LU loud), never past
  −1 dBTP.

## Unreleased: phase 3 (context and clips)

- Clip-detection eval and fixes (ADR 0020).
  - `uv run python -m eval.m35_eval` scores Detect Clips, Find and segments against the labels, next to
    the old cloud Modes A/B. On a transcript-only test it finds as many named topics as Mode B (2 of 4),
    with lower precision. Segment boundaries are closer than Mode A's.
  - Find by description now matches word forms ("internships" finds "interns", "OperaGX" finds
    "opera") and reads each window's full transcript: 3 of 4 named topics at rank 1.
  - Segment labels no longer get thrown away over one wrong game name, and ordinary Title Case words
    in titles no longer count as invented names.
  - Saved AI answers are checked again before they're reused.
- README rewritten around v2. The v1 pipeline docs moved to `docs/LEGACY_PIPELINE.md`.

- Long-form segments, structure and music (ADR 0019).
  - Find long-form segments four ways: detected activities, Twitch markers, pasted chapter
    timestamps, or a description ("the Door Dash Wrapped part"). CLI: `engine segments <vod> <source>`.
  - A new `longform_16x9` preset: full frame 1080p60, rare zooms, no captions, breaks and setup cut
    out, music under the voice.
  - Music comes from your Library's `music/` folder, chosen by mood (a sidecar `.json` or words in
    the filename). It loops, fades and ducks under your voice in the render; in Resolve it goes on A3.
  - Optional cold open (hook first) and beat-synced cuts for future presets.
  - Long renders are made in parts and joined, with one audio mix at the end.

- Detect Clips and the Clips tab (ADR 0018).
  - Finds the top moments in an indexed VOD. The on-device model labels each one (type, title,
    hook, tight boundaries).
  - Each clip shows why it was picked ("Chat ×4.8", "Loud reactions ×2.0", "3 viewer clips") with a
    thumbnail.
  - Review with J/K/A/R, preview a clip in Resolve with Space (In/Out on a review timeline), and
    build every approved clip with one button.
  - CLI: `engine detect <vod>`.

- Context timeline and segments (ADR 0017).
  - Every index now writes `context/timeline.json`: 20 s windows with speech, loudness, chat,
    on-screen text without overlays, scene and layout.
  - It also writes `context/segments.json`: topic segments found from changes in what's said and
    shown, plus stream markers. Each is labelled by the on-device model (activity, game, title,
    summary) from a short summary, with checks that reject invented names and games.
  - Adjacent segments merge into activities.

- Twitch ingest (ADR 0016).
  - A chat replay from a TwitchDownloader export, plus markers and viewer clips from your own
    channel through the official Twitch API.
  - Connect in Settings with a short device code. Tokens are kept in the Keychain.
  - New job takes an optional Twitch link and chat file; on the CLI, `index --twitch/--chat`.
  - Chat spikes, laughs and viewer clips become Detect Clips signals.
  - Everything is optional, and nothing touches the network unless you connect Twitch and add a
    link.

## Unreleased: phase 2 (Resolve compiler and panel)

- `resolve_api/` (ADR 0011): the only package that talks to Resolve. Every call is checked and
  logged; `None`/`False` raise typed errors. Record frames are relative and half-open like the IR.
  Includes a fake Resolve, a project guard, headless launch, and contract tests that run the same
  assertions against the fake and the real Resolve Studio 21.0.3.
- Resolve compiler (`compile/resolve.py`, ADR 0012): IR → `<deliverable>_v{n}` timeline with bins,
  the track map, Inspector layer transforms, Fusion zooms, blurred fills, caption cards on V4, SFX on
  A2, CDL saturation/LUT, IR-id item markers and a `v{n}.map.json` sidecar. Gaps are reported as
  warnings. `ca build --resolve [--resolve-project] [--render-with resolve]`, headless if Resolve is
  closed.
- Fixed (FFmpeg compiler): crops are now exact (were rounded to even source pixels, about 5 px off on
  the facecam layer), and output is tagged BT.709.
- Headless builds and notifications (ADR 0015): build jobs from the panel (Build shorts on an indexed
  VOD), Resolve when it's open and FFmpeg when it isn't, or `Resolve -nogui` on request, which quits
  afterwards. macOS notifications when jobs finish or fail. Pause while live reads OBS's logs and holds
  jobs. Resource mode sets background priority or two workers. Show in Finder for renders.
- Panel talks to the engine (ADR 0014): live Resolve status in the header, the Jobs tab with real
  queue, progress, ETA, cancel and try again, New job → index a VOD, a Settings sheet, and first run.
  New daemon methods for settings, Resolve, AI and storage status, the Tier 2 download job, folders
  and VOD lists. Browsers authenticate with a `ca.token.*` subprotocol. `ca build` honours the AI
  model switches and the Renders folder.
- Panel foundation (`panel/`, ADR 0013): React + TypeScript + Vite, all 30 design-system components
  ported to `src/ui` with tests, tokens generated from `tokens.json`, a token guard, a `#/gallery`
  route, Playwright screenshot baselines at 360/560 px, axe, keyboard and reduced-motion checks, a
  file://-safe build, and the Workflow Integration plugin shell with a package script.
- `capabilities.json` moves out of the spike into `engine/capabilities.py` (schema 2). The daemon
  rewrites it at startup; `ca caps` rewrites it on demand.

## Unreleased: phase 1 (engine core)

- Edit IR v1 (`edit_ir/`): rational frame time, prefixed stable ids, provenance, typed effects,
  zoom/pan keys, immutable versions with `changes.log.jsonl`, item diff, committed JSON Schema.
- Index (`index/`, ADR 0009): resumable content-hashed stages: proxy, audio, transcript reuse,
  legacy silences, loudness and loud-spike events, onsets, shots, Apple Vision faces/OCR/labels/
  embeddings, facecam layout.
- Engine (`engine/`): SQLite job queue and worker, WebSocket JSON-RPC daemon with token auth,
  the `ca` CLI (`daemon`, `index`, `jobs`, `find`, `build`), Tier 0 clip finding.
- AI (`ai/`): the Model Router with Tier 0, Apple on-device (Tier 1), Qwen3.5-2B via MLX
  (Tier 2, optional venv), and a Tier 3 stub that stays off. Budgets, cache, repair-then-fallback.
- Passes 1, 3, 4, 5, 7, 9 (`passes/`) driven by hand-written style packs (`styles/builtin/shorts_9x16`,
  `shorts_1x1`), and the FFmpeg compiler (`compile/ffmpeg.py`, ADR 0010): one filtergraph, zoompan
  zooms, Pillow caption cards, SFX, loudness normalization, VideoToolbox encode. `ca build`.
- Bench (`bench/run_bench.py`): synthetic fixture plus the real VOD, baseline with a 20% regression
  threshold. First numbers: 2 h 22 min VOD indexed in ~4.4 min cold; a 31 s short renders in 25 s.
- Fixed: the legacy energy silence detector decoded the whole video stream; it now reads audio only
  (`-vn`), with the same output.

## Unreleased: phase 0 (foundation)

- Audit of the pre-v2 code against the master prompt (`docs/AUDIT.md`).
- Tooling: uv project, ruff, pyright (strict on v2 packages), pytest with network blocked by default,
  pre-commit hooks, GitHub Actions on macOS.
- Fixed: transcription broke on a fresh install (PyAV 19 is incompatible with faster-whisper 1.2.1;
  pinned 18.0.0). A stale transcription smoke assertion predated the 6 s silence retune.
- `CLAUDE.md`, ADR 0001 (architecture), ADRs 0002–0008 (spikes), `THIRD_PARTY.md`.
- Spikes, all measured: Resolve Studio headless (connect, marks/markers, mapping, static and Fusion zoom,
  caption placement, render), caption cards, pre-rendered zoom, Apple on-device model (pick-from-options
  wins), Qwen3.5-2B via MLX, capabilities.json.
