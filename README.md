# Content Automator

An on-device video editor for streamers. It turns a stream VOD into finished long-form YouTube videos
and short-form clips. The edits are built directly inside **DaVinci Resolve Studio** on macOS (Apple
Silicon), and they follow **style presets** learned from reference videos you like.

> **Status: the v2 spec is built.** All seven phases are done and merged (December 2026). Next comes
> real-world testing on actual streams ([`docs/HUMAN_TEST_PLAN.md`](docs/HUMAN_TEST_PLAN.md)). Branding
> is still deliberately minimal. The full spec is [`docs/MASTER_PROMPT.md`](docs/MASTER_PROMPT.md).

## The idea

Editing a stream into a YouTube video and a stack of shorts takes hours of scrubbing, cutting, zooming,
captioning and mixing. Content Automator does that first pass for you, the way a professional editor
would, and leaves the result as a normal Resolve timeline you can keep editing.

What makes it different:

- **It runs on your Mac, for free.** No AI subscription. The default setup makes zero network AI
  calls: it uses Apple's on-device model, an optional local Qwen model, and plain code. Cloud models are
  an opt-in extra you'd bring your own key for, and nothing requires them.
- **Code does the work; AI only makes small choices.** Measuring, cutting, timing and layout are
  deterministic code. The model only picks from options code prepared ("which of these two cuts?",
  "what type of clip is this?", "write a title"). With all AI turned off it still makes a usable edit.
- **It understands the stream, not just the silences.** Decisions draw on the transcript, Twitch chat
  replays, viewer clips, stream markers, loudness and reactions, on-screen text, and who or what is on
  screen.
- **Edits match the style you point it at.** A preset ("9:16 funny short", "YT long-form", "1:1
  GeoGuessr clip") is learned only from reference videos you give it: one or two similar videos, or
  many clips from one creator to capture what they always do. The editor measures cuts, zooms,
  captions, sound effects, music and media inserts, then checks its own output against the references.
- **External media, safely.** Memes, pictures and clips come from your own library first, then from
  opt-in free sources (Wikimedia Commons, Pexels, Freesound) or links you paste. When it isn't confident
  about an insert, it leaves a marked slot for you to fill rather than guessing.
- **Polish, not redo.** Select a time range in Resolve and ask for a change in chat ("no zoom here,
  make the captions bigger"). Only that range changes, and every change is a new timeline version you
  can revert.
- **Non-destructive.** It never modifies your source media or your own timelines.

## How it works

```mermaid
flowchart LR
    VOD[Stream VOD<br/>+ chat, markers, viewer clips] --> I[Index<br/>once per VOD, cached]
    I --> U[Understand<br/>context timeline, segments]
    U --> F[Find<br/>Detect Clips · Segments]
    F --> P[Plan & assemble<br/>editor passes → Edit IR]
    P --> R[Resolve timeline]
    P --> M[FFmpeg render]
    R --> X[Polish<br/>range-scoped chat edits]
```

1. **Index** (once per VOD): proxy, word-level transcript, audio events and loudness, shots, on-screen
   text, faces, layout (where the facecam is), and Twitch chat, markers and viewer clips. All of it is
   cached, so everything afterwards is fast.
2. **Understand:** a context timeline in 20 s windows, split into topic segments ("Fortnite with
   friends", "talking about Riot internships") and merged into activities.
3. **Find:**
   - **Detect Clips** scores every moment with free signals (chat spikes, laughter, loud reactions,
     cue phrases, viewer clips) and picks the top candidates. One small model call per candidate then
     sets tight boundaries, the hook line, the type and the title.
   - **Segments** finds where each long-form video starts and ends, from detected activities, stream
     markers, pasted timestamps, or a plain description ("the Door Dash Wrapped part").
4. **Plan & assemble:** the passes a professional editor makes, each recorded with the rule that made
   it:
   - trim pauses
   - structure (cut breaks, open on the hook)
   - layout and reframe
   - zooms
   - captions
   - media inserts (and callbacks: chat cards, instant replays)
   - SFX
   - music (picked by mood, ducked under your voice)
   - color and loudness

   The result is an **Edit IR**: a versioned, frame-exact description of the edit.
5. **Compile:** the same IR becomes a Resolve timeline (bins, tracks, Fusion zooms, captions, SFX,
   music), or an FFmpeg render when Resolve is closed. Long edits render in parts and are joined at the
   end. It can also export **OpenTimelineIO** (for free Resolve) with an **FCP 7 XML** twin (for
   Premiere), as one folder with its media beside it.
6. **Style check:** the finished edit is measured like a reference and scored against its preset. If it
   drifts too far, the plan is retried before you see it.
7. **Polish:** chat edits scoped to a range, as a diff against the IR applied to a duplicated timeline.
   Phrases like "no zoom here" are handled by a grammar; the model only steps in for the rest, and asks
   when unsure. Repeated fixes turn into a suggested preset update.

The engine is a local Python daemon with a job queue. It starts at login (a launchd agent), and the
Resolve panel, the menu-bar app and the CLI are all clients of it. Jobs keep running with the panel
closed, Resolve can be driven headless, and you get a macOS notification when a build finishes. An
"I'm streaming" switch (or going live in OBS) pauses jobs so the stream gets the whole Mac.

## The Resolve panel

A Workflow Integration plugin inside Resolve (React + TypeScript), built from the design system in
[`design/system-v2/`](design/system-v2/). It works at 360 px wide. Main actions come first and finer settings
are folded away ("Fine-tune", "More settings"); see
[`design/proposals/SimplerPanel.md`](design/proposals/SimplerPanel.md).

**New edit** is the front door (ADR 0040). Pick a style or drop reference videos, drop your footage,
and say how to edit it in a sentence. It reads the sentence back before it runs, then learns, finds the
part, edits, and checks the result against the style. The other tabs are for finer work.

| New edit | Working | Done |
|---|---|---|
| ![New edit](docs/images/panel-edit-360.png) | ![New edit, working](docs/images/panel-edit-working-360.png) | ![New edit, done](docs/images/panel-edit-done-360.png) |

Screenshots from the panel's own tests:

| Jobs | Clips (review detected clips) | Segments (long-form) |
|---|---|---|
| ![Jobs tab](docs/images/panel-jobs-360.png) | ![Clips tab](docs/images/panel-clips-360.png) | ![Segments view](docs/images/panel-segments-360.png) |

| Presets (learned styles) | Polish (chat edits on a range) | Settings |
|---|---|---|
| ![Presets tab](docs/images/panel-presets-360.png) | ![Polish tab](docs/images/panel-polish-360.png) | ![Settings](docs/images/panel-settings-360.png) |

## The menu-bar app

A small Tauri app (`Content Automator.app`, about 5 MB) for when Resolve is closed or you're away from
the desk. It uses the same screens: start a New edit, see what's running, index a VOD, review clips in the full window,
play finished renders, and pause for a stream. It follows the Mac's light or dark appearance, and it can
open at login.

| Dark | Light | First run |
|---|---|---|
| ![Menu-bar popover, dark](docs/images/panel-menubar-dark-360.png) | ![Menu-bar popover, light](docs/images/panel-menubar-light-360.png) | ![First run](docs/images/panel-firstrun-model-360.png) |

## Progress

| Phase | What | Status |
|---|---|---|
| 0 | Audit, tooling, Resolve spikes | Done |
| 1 | Engine core: index, Edit IR, daemon, AI router, FFmpeg shorts | Done |
| 2 | Resolve compiler, panel (Jobs, Settings, first run), headless mode | Done |
| 3 | Twitch ingest, context and segments, Detect Clips, long-form segments, music, eval | Done |
| 4 | Style packs, Learn Style from reference videos (and creator presets), style check | Done |
| 5 | Media library and inserts (local first, opt-in Commons, Pexels, Freesound, links), callbacks | Done |
| 6 | Polish: range-scoped chat edits, versions, undo, drift, preset suggestions | Done |
| 7 | Installer and login agent, menu-bar app, OTIO and Premiere XML export | Done |
| + | New edit: references, footage and a sentence on one screen (ADR 0040) | Built; your test is next |

Not done yet, and recorded in their ADRs:
- **Signing and notarization:** the installer is unsigned until there's a Developer ID (ADR 0035).
- **Windows:** a spike only; the unit tests run on Windows CI (ADR 0038).
- **A Premiere panel:** Premiere gets an XML import for now (ADR 0039).

Each milestone is recorded in [`CHANGELOG.md`](CHANGELOG.md), each decision in [`docs/adr/`](docs/adr/), the
evals behind tuned numbers in [`ai-clipper/eval/results/`](ai-clipper/eval/results/), and the end-of-spec
review in [`docs/reviews/`](docs/reviews/).

## Try it

Requirements: macOS 14+ on Apple Silicon, and DaVinci Resolve **Studio** for the Resolve features.
FFmpeg renders and the OTIO export work without it.

**Install** (one offline package: the engine with its own Python, the Resolve panel, the menu-bar app
and the login agent):

```sh
cd ai-clipper && uv sync
uv run python -m installer.build          # → dist/ContentAutomator-<version>.pkg (add --no-menubar to skip Rust)
```

Double-click the `.pkg`. It's unsigned for now, so macOS asks for your password. On first run the panel
offers the speech model and the optional local Qwen model.

**From source** (needs [uv](https://docs.astral.sh/uv/) and Homebrew `ffmpeg`):

```sh
cd ai-clipper
uv sync

uv run python -m engine index "~/Movies/my stream.mp4"         # add --twitch <link> --chat <export.json>
uv run python -m engine detect "~/Movies/my stream.mp4"        # top moments, labelled on this Mac
uv run python -m engine segments "~/Movies/my stream.mp4" detected
uv run python -m engine build "~/Movies/my stream.mp4" --candidate 1 --preset shorts_9x16
uv run python -m engine build "~/Movies/my stream.mp4" --window 2144-2531 --preset longform_16x9 --resolve

uv run python -m engine presets new --name "Funny short" --base shorts_9x16
uv run python -m engine presets add-ref funny_short --ref "https://…"   # or a file; add as many as you like
uv run python -m engine learn funny_short                             # learn the style from the references
uv run python -m engine check --preset funny_short render.mp4         # score an edit against it

uv run python -m engine polish request --job J --deliverable D --in 4 --out 19 -t "no zoom here"
uv run python -m engine export otio --job J --deliverable D           # for free Resolve and Premiere
uv run python -m engine daemon start                                  # or: agent install (start at login)
```

The panel lives in `panel/`: run `pnpm install && pnpm package`, then the generated `install.sh`, and
restart Resolve. The menu-bar app builds with `pnpm exec tauri build` (needs Rust). See
[`panel/README.md`](panel/README.md).

Development commands (tests, lint, types) are in [`CLAUDE.md`](CLAUDE.md).

## Repo layout

```
ai-clipper/          the engine (Python, uv)
  index/ context/      indexing and the context layer
  engine/              daemon, jobs, CLI, Detect Clips, segments, panel API
  passes/ edit_ir/     the editor passes and the Edit IR
  compile/             IR → Resolve timeline, IR → FFmpeg render
  resolve_api/         the only code that touches Resolve's scripting API
  ai/                  model router: Apple on-device, local Qwen, rules; opt-in cloud
  styles/              style packs, Learn Style, style check
  media/               media library, search, opt-in sources, links
  polish/              range-scoped chat edits and versions
  twitch/              Twitch ingest
  installer/           the macOS .pkg
  transcription/ cutting/ analysis/   the v1 layers, still in use
panel/               the Resolve panel (React + TypeScript)
  src-tauri/           the menu-bar app (Rust, Tauri)
design/              design system (read-only) and proposals
docs/                spec, ADRs, audit, test plan, reviews
```

The original v1 pipeline (cloud-LLM Modes A–D, pause tightening, decision files) is documented in
[`docs/LEGACY_PIPELINE.md`](docs/LEGACY_PIPELINE.md). Those layers still run, and v2 builds on them.
