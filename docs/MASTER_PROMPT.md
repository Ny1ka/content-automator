# MASTER PROMPT — content-automator v2: on-device AI stream editor (DaVinci Resolve first)

> **How to use this file (for Nyika):** put it in the repo at `docs/MASTER_PROMPT.md`, and unzip
> `content-automator-design-system.zip` at the repo root (it creates `design/system/`, so
> `design/system/README.md` exists). Open Claude Code in the repo root and say: *"Read
> docs/MASTER_PROMPT.md in full, then execute Phase 0 exactly as written. Stop at the Phase 0 checkpoint
> and report."* Start each later phase the same way ("execute Phase N").
> Keep this file as the single source of truth. If the spec changes, edit this file, and the agent records
> the change in `docs/adr/`.

---

## 0. Your role

You are the lead engineer building **content-automator v2**: an on-device video editor for streamers.
It turns a stream VOD into finished long-form YouTube videos and short-form clips. The edits follow
user-defined **style presets** learned from reference videos, and they are built directly inside
**DaVinci Resolve Studio** on macOS (Apple Silicon).

You are working in the existing repo `github.com/Ny1ka/content-automator` (code in `ai-clipper/`).
Evolve it; don't rewrite it from scratch. Work in the phases in §10 and commit at the milestones listed
there.

> **Checkpoint policy (Nyika, 2026-12-19; overrides "stop at every checkpoint" wherever it appears
> below).** A **CHECKPOINT** is a **progress report**, not a stop. At each one, report what was built,
> what you tested yourself and how (keep testing everything you can: real VODs, Resolve via the
> scripting API and headless, screenshots, evals), and what only a human can verify. Then continue to
> the next phase without waiting. Don't ask Nyika to test anything mid-spec. Add every human-only
> check to `docs/HUMAN_TEST_PLAN.md`; Nyika tests the whole spec once, when it's finished.
> "Mockup first" screens still get a static mockup in `design/proposals/`, but you decide and build;
> the mockup goes in the report. Phase branches stack on each other and are pushed at every
> milestone; they merge to `main` after Nyika's final test, unless Nyika says otherwise. The
> "Ask Nyika before…" rules (§10.1 and `CLAUDE.md`) still apply.

---

## 1. Product goals (non-negotiable — every design decision is checked against these)

1. **Lightweight.** Small install, low idle footprint, doesn't make the Mac unusable while it works.
   Use no PyTorch at runtime unless an ADR justifies it. Download models on demand, never bundle them
   in the base install.
2. **Fast.** Index each VOD once and cache it. Everything after indexing (planning, polishing,
   re-rendering) should feel interactive. Work on proxies, never on full-res frames, for analysis.
3. **Edits accurately to reference videos.** A style preset learned from references must produce
   output whose *measured* editing statistics (cut rate, zoom rate and size, caption density and
   placement, SFX density, media-insert rate) match the references within tolerance (§7.9).
4. **Understands what's happening in the video.** Decisions use the transcript, chat, audio events,
   on-screen text, and visual context (who/what is on screen, game state), not silence detection alone.
5. **No AI subscription required.** Default config makes **zero paid or network AI calls**. All AI runs
   on-device, is free, and either ships with the OS or is a one-time optional download.
   Cloud models are opt-in only (bring-your-own key), off by default, and never required for any feature.
6. **AI does the least work possible.** Deterministic code does everything that can be measured or
   computed. The model only makes small, schema-constrained choices from candidates that code prepared
   ("pick", "classify", "write a short query", "map this request to operations"). The system must
   still produce a usable edit with **all AI disabled** (heuristic fallbacks).
7. **Presets.** Users create, save, duplicate, edit, import/export, and select style presets
   (e.g., "YT long-form", "9:16 funny short", "1:1 GeoGuessr clip"), each learned from reference links.
8. **Polish, not redo.** The user can select a time range and ask for a change in chat. Only that
   range changes. Everything outside it stays identical (§7.8).
9. **Non-destructive.** Never modify or delete the user's source media or their own timelines.
   Every generated or polished result is a new timeline version.
10. **A clean, consistent UI built from the design system.** Every screen follows `design/system-v2/`
   (tokens, components, screen mockups, content rules). The UI shows scope and reasons: what will
   change, why a clip was picked, how close an edit is to its references (§7.10).

---

## 2. Existing repo — keep and build on it

Read every file in `ai-clipper/` before changing anything. Today it has:

- `transcription/`: faster-whisper word-level transcripts (20-min chunks, 15s overlap) plus ffmpeg
  `silencedetect`, with caching. **Keep.**
- `analysis/`: LLM modes A (full-VOD segments), B (clip candidates, sliding windows), C (find a
  described moment), all pydantic-validated with Anthropic and Gemini backends. **Keep the schemas
  and the validation discipline**, add an on-device backend and make it the default, and turn Mode B
  into "rank candidates" (§7.4).
- `cutting/keep_ranges.py`: deterministic cut-point selection (word gaps primary, audio energy only
  nudges). **Keep as-is; it becomes pass 1 of the edit.** Don't change its tuned constants without an
  eval showing improvement.
- `execution/backend.py`: the `ResolveBackend` Protocol (`create_timeline`, `import_media`,
  `cut_segments`, `add_fade`, `reframe`, `add_pip`, `add_bw_effect`, `insert_media_at_cut`, `add_sfx`,
  `export`) plus mock, ffmpeg, and Resolve backends and `resolve_scripts/`. **Evolve it** into the
  "compiler" from the Edit IR to Resolve (§6). Keep the mock backend; it becomes the contract-test
  double.
- `eval/`: expected outputs for a real VOD and scoring scripts. **Keep and extend** (§9).
- `config/prompts/`: prompt templates. Keep them versioned (`_v1`, `_v2`…). Never edit a prompt in
  place once an eval has used it.

Note: `03_reframe.py` marks `SmartReframe()` as unverified. Treat every Resolve API call the same way
until a spike or integration test proves it works on the installed version.

---

## 3. Platform & constraints

- **Target:** macOS 15+ on Apple Silicon (M1 or newer), **DaVinci Resolve Studio 21.1+**. Resolve
  21.1 made advanced scripting Studio-only. Workflow Integration plugins are Studio-only too.
- **Later, not now:** Windows, Premiere Pro (UXP plugin), free Resolve via OTIO export. Design the
  seams for them (§6.4) but don't build them until Phase 7.
- **Languages:** Python 3.11+ for the engine (existing code). TypeScript + React for the Resolve
  panel (Workflow Integration plugins are Electron apps that use Resolve's JS API). A small Swift
  helper CLI is allowed *only* if Apple's on-device model or Vision framework can't be reached from
  Python.
- **Package manager:** `uv` for Python; `pnpm` for the panel.
- **Network:** offline by default after model download. Allowed network calls: model downloads (with
  user consent), `yt-dlp` for reference links the user pasted, Twitch API for the user's own chat/clips/
  markers, and opt-in media sources (§7.6). No telemetry.

---

## 4. Architecture overview

```
┌─────────────── DaVinci Resolve Studio ────────────────┐
│  Timeline(s)  ◄── compiled from Edit IR (versioned)    │
│  Workflow Integration panel (React/Electron)           │
│   • Jobs • Presets • Detect Clips • Polish chat        │
└──────────────┬────────────────────────────────────────┘
               │ localhost JSON-RPC / WebSocket (token-authenticated)
┌──────────────▼────────────────────────────────────────┐
│  Engine daemon (Python, launchd user agent)            │
│  Index → Understand → Find → Plan → Assemble(IR)       │
│        → Compile(Resolve) → Render → Style check       │
│  Model Router (Tier 0–3)   Job queue   Cache (SQLite)  │
└───────────────────────────────────────────────────────┘
  CLI (`ca …`) calls the same engine API. The panel is just one client.
```

- **Engine daemon:** one long-lived process owning the job queue, caches, and model sessions (loaded
  lazily, unloaded after idle). Runs at low QoS (`taskpolicy`/`nice`). Pauses on request
  ("I'm streaming" toggle).
- **Clients:** the Resolve panel (primary UI), the CLI (scripting and tests), and later a standalone
  menu-bar app for remote/headless use.
- **Remote use:** jobs keep running with the panel closed. When Resolve isn't running, the engine either
  (a) launches Resolve headless (`-nogui`) to build and render timelines, or (b) renders shorts
  directly with FFmpeg from the same IR. Notify on completion with a macOS notification.

---

## 5. AI layer — the Model Router

All AI goes through one interface: `ai.run(task, inputs, schema) -> validated_output | Fallback`.
Every task declares its fallback. Tiers, tried in the configured order:

| Tier | What | Cost | Default |
|---|---|---|---|
| 0 | Heuristics/rules (keyword grammar, scoring formulas) | free | always available, always the fallback |
| 1 | **Apple Foundation Models** (on-device system model; guided generation; image attachments on current OS). Reach it through Apple's Python SDK (`python-apple-fm-sdk`) or a tiny Swift CLI | free, ships with macOS, 0 MB | **on** if the Mac supports Apple Intelligence |
| 2 | **Bundled open model via MLX** (`mlx-lm` / `mlx-vlm`): a small vision-language model in the 2–4B range under a **permissive license (Apache-2.0 preferred, e.g. the Qwen3-VL small sizes)** | free, one-time optional download | **on** if Tier 1 unavailable or the task needs it |
| 3 | Bring-your-own cloud key (Gemini/Anthropic; existing backends) | user pays | **off**; never required |

Rules:
- **Context budget:** design every prompt to fit **≤ 3,000 input tokens**. Apple's on-device model has
  a small shared context window, so input + output must fit. Chunk, summarize, or pre-filter with code
  instead of sending more.
- **Structured output only:** guided generation or JSON-schema-constrained decoding, then pydantic
  validation. On validation failure: one repair retry, then the Tier 0 fallback. Never parse prose.
- **Cache** every AI result by hash of (task, prompt version, inputs, model id).
- **Budgets per job (targets):** ≤ 3 model calls per short, ≤ 12 per long-form video, ≤ 1 per polish
  request (0 when the phrase grammar matches).
- **Model choice is an ADR.** At implementation time, check the current best small, permissively
  licensed VLM and its MLX support. Record license, size, and measured speed in
  `docs/adr/` and `THIRD_PARTY.md`. Never bundle a model whose license forbids redistribution.
- **Eval before swap:** changing a model or prompt version requires running the eval suite (§9) and
  recording results.

---

## 6. Core data model — the Edit IR

The **Edit IR** (`edit_ir/`) is the single source of truth for every generated edit. Resolve
timelines are *compiled outputs* of it. Requirements:

- **JSON, versioned schema** (`schema_version`), pydantic models, round-trip tested.
- **Frame-accurate rational time** (`frame` + `fps` as a rational). Never accumulate floats.
- **Stable IDs** for every item (`clip_…`, `zoom_…`, `cap_…`, `sfx_…`, `media_…`, `music_…`), plus
  **provenance**: which pass created it, from which rule in which style pack, with which inputs.
  Polish and explanations depend on this.
- **Track map convention:**

  | Track | Content |
  |---|---|
  | V1 | A-roll (source VOD segments) |
  | V2 | Facecam / PiP layer |
  | V3 | Media inserts |
  | V4 | Captions (one item per caption card) |
  | V5 | Graphics / overlays |
  | A1 | Source audio (voice + game) |
  | A2 | SFX |
  | A3 | Music |

- **Granularity is chosen for polishability:** one item per caption card, per SFX hit, per media
  insert, per zoom. Never one giant overlay clip.
- **Effects as data:** zoom/pan keyframes, B&W, fades, LUT, volume automation, and ducking are all
  typed fields, not opaque strings.
- **Versions:** `edits/<job>/<deliverable>/v{n}.ir.json` plus a `changes.log.jsonl` describing each
  polish (request, ops, diff summary). `v{n}` maps to Resolve timeline `<name>_v{n}`.

### 6.1 Compilers (IR → output)

- `compile/resolve.py`: builds a Resolve timeline from IR via the scripting API. It applies **patches**
  (only the items that changed) when the target timeline is a known previous version.
- `compile/ffmpeg.py`: direct render for headless shorts (VideoToolbox hardware encode).
- `compile/otio.py` (Phase 7): OpenTimelineIO export for free Resolve / Premiere.

### 6.2 Things the Resolve API may not do (each needs a spike + ADR before building on it)

1. **Animated zooms/keyframes.** Candidates: the Dynamic Zoom item property, a Fusion composition per
   item (`AddFusionComp`) with keyframed Transform, or pre-rendering the zoomed segment to an
   intermediate. Choose with evidence (accuracy, speed, editability).
2. **Styled captions.** Candidates: a Resolve subtitle track (limited styling), Text+ via Fusion, or
   **pre-rendered alpha clips per caption card** (ProRes 4444, rendered with libass/cairo to match
   the style exactly). Expect the pre-rendered option to win on accuracy and portability. Prove it.
3. **Mapping IR items ↔ Resolve timeline items** for patching and drift detection: sidecar map keyed
   by (track, record frame range, source path, source in/out), optionally plus item markers with
   `customData` = IR id. Verify what survives the user's manual edits.
4. **Resolve's own async AI APIs** (21.1.1+: transcription, scene-cut detection, Smart Reframe,
   subtitle creation). They're free, built-in building blocks. Release notes don't give signatures,
   so introspect the installed API, wrap behind feature flags, and keep our own fallbacks.

### 6.3 Resolve API access rules

- One module (`resolve_api/`) owns all Resolve calls. Nothing else imports the Resolve scripting module.
- Every call is wrapped: check the return value (many calls return `False`/`None` instead of raising),
  log it, and raise a typed error.
- A `capabilities.json` is produced at startup by probing the installed Resolve version. Features
  check capabilities, not version strings.

### 6.4 Seams for later

The compilers, the `resolve_api/` module, and the panel's engine client are the only
platform-specific parts. Keep Premiere/Windows assumptions out of the engine.

---

## 7. Feature specs

### 7.1 Ingest & Index (run once per VOD; everything else reuses it)

Input: a VOD file (and optionally its Twitch VOD id). Output: `index/<vod_hash>/`, containing:

- **Proxy:** 360p @ 2 fps video for vision analysis, 16 kHz mono WAV for audio analysis (FFmpeg,
  hardware decode).
- **Transcript:** existing faster-whisper pipeline (word timestamps). Evaluate `mlx-whisper` in an
  ADR for speed on Apple Silicon. Keep whichever wins on accuracy and speed.
- **Audio events:** loudness curve (EBU R128 momentary), onsets, a small audio classifier (YAMNet-class,
  ONNX) for laughter, screaming, applause, music/speech regions.
- **Shots:** shot boundaries (PySceneDetect or TransNetV2-class ONNX; or Resolve's scene-cut API when
  available).
- **On-screen text:** Apple Vision OCR on sampled frames (Swift helper or pyobjc). Optional per-game
  HUD regions.
- **Faces/layout:** Apple Vision face detection to locate the facecam region and track it.
- **Visual embeddings:** a small image-text embedding model (CLIP/SigLIP-class, ONNX or Core ML) per
  sampled frame, for semantic search and "does this look like gameplay vs. facecam vs. browser".
- **Twitch data (if the VOD id is given, with the user's OAuth):** chat replay (message rate, emote
  categories), viewer-created clips (`vod_offset`), stream markers.
- Every artifact is cached by content hash and is resumable: a crash or interrupt resumes from the
  last completed stage.

### 7.2 Understand (context layer)

Build `context/timeline.json`: a compact **event timeline** that code builds and the model reads. Use
windows of ~10–30 s, each with transcript excerpt, speaker energy, chat spike and emote mix, audio
events, OCR highlights, shot/scene label (from embeddings: "GeoGuessr round", "Just Chatting",
"reacting to video"), and game-state hints.

- **Segment labeling:** group windows into segments (activity changes: game switch, scene change,
  stream markers). The model labels a segment only from a ≤ 3k-token summary, never from raw
  transcript dumps.
- **Visual captions on demand:** the VLM captions only keyframes of *candidate* windows and inserted
  media (tens of frames, not thousands).
- This layer is what lets the planner "know what's going on". Every downstream decision cites the
  windows it relied on (stored in IR provenance).

### 7.3 Style packs (presets)

A style pack is a folder (portable, shareable, diff-able):

```
styles/<slug>/
  style.json      # measured parameters (schema below), schema-versioned
  style.md        # plain-language rules the model reads (short; fits the context budget)
  assets/         # sfx/, music/, luts/, fonts/, caption_template.json, overlays/
  refs.json       # reference links + per-reference measurements + analyzed date
  feedback.jsonl  # polish corrections recorded for this pack (§7.8)
```

`style.json` covers at least: format (aspect, resolution, layout template, length range), pacing
(shot-length distribution, max dead air, hook rules), zoom (triggers, scale range, in/out durations,
easing, per-minute rate), captions (words per card, position, size, font, colors, stroke, animation,
emphasis rules), SFX (event→sound mapping, density, gain), music (mood by clip type, ducking dB,
beat-sync on/off), transitions, color (LUT, saturation/contrast targets), media inserts (rate,
duration range, **trigger→media-type rules**, placement relative to the trigger line, accompanying
SFX), loudness target, and tolerances for the style check.

**Learn Style (input: 1–10 reference links or files) — mostly measurement, not AI:**
1. Download with `yt-dlp` (user-supplied links only). Make a proxy.
2. Measure: shots/cut rate; zooms (frame-to-frame scale/translation estimation with OpenCV; trigger
   correlation with loudness and emphasized words); captions (OCR: size, position, words per card,
   dominant colors, pop timing vs. word timestamps); layout (face/facecam boxes, crops); audio
   (stems only if needed, onsets → SFX hits, match SFX against the pack's assets with audio
   embeddings; music level vs. voice); color stats; loudness.
3. **External media detection:** shots whose visual embedding is an outlier vs. the creator's
   A-roll/facecam → candidate inserts. For each: keyframe + the transcript line before it + duration +
   SFX at its start. The VLM labels only these keyframes (meme image, reaction GIF, movie clip,
   screenshot, photo of a place, text card). Code then aggregates into trigger→media-type rules with
   frequencies.
4. **One model call** condenses the measurements into `style.md` rules (≤ 400 words). With AI off,
   a template fills `style.md` from the numbers.
5. Produce a **style report** (HTML or panel view) that shows what was learned with example frames, so
   the user can sanity-check and tweak values by hand.

Preset management: create/duplicate/rename/delete, edit values in a form, add/remove references and
re-learn, import/export as `.zip`. A preset is selected per deliverable.

### 7.4 Find: Segments and Detect Clips

**Segments mode (long-form):** the user gives timestamps, descriptions (existing Mode C), or uses
Twitch stream markers placed during the stream. Output is a list of segments, each assigned a preset.

**Detect Clips (short-form):**
1. Score every window with free signals (Tier 0): chat rate z-score + emote category, viewer-clip
   overlap, loudness/laughter/scream events, transcript cue phrases, OCR game events. Weights are
   configurable, with defaults tuned against `eval/expected/`.
2. Non-maximum suppression → top-K candidate windows (default K=15).
3. **One small model call per candidate:** classify the type (funny / crazy / cool / wholesome /
   informational / trend-edit, extendable), set tight in/out boundaries within allowed slack, write
   the hook line and a title, and pick a preset by type mapping. Input is the candidate's own context
   only.
4. Dedupe (existing overlap logic), rank, and present to the user with a thumbnail, transcript snippet,
   and signals. One click to edit a selection or "edit all above threshold".

### 7.5 Plan & Assemble (the professional editor's passes)

Each pass is a pure function `(IR, context, style) -> IR` with unit tests and provenance. Order:

1. **Trim:** `keep_ranges.py` (existing) inside the segment/clip window.
2. **Structure:** optional hook-first reorder for shorts (style rule); remove off-topic stretches in
   long-form (from segment labels).
3. **Layout/reframe:** apply the layout template (e.g., facecam top / gameplay bottom for 9:16) using
   tracked face boxes. Optionally use Resolve Smart Reframe if capabilities allow.
4. **Emphasis:** zooms at trigger points per style (rate-limited, never overlapping a media insert).
5. **Captions:** word timestamps → caption cards per the template; emphasis words styled.
6. **Media inserts:** the model chooses which candidate trigger lines (pre-filtered by code using the
   style's trigger rules) get an insert and writes a search query per insert. Retrieval is §7.6.
7. **SFX:** rule-based placement (on zoom, on insert, on cut types) from pack assets.
8. **Music:** select by clip type/mood from the local library, optional beat-alignment of cut points
   within ±N frames, ducking under voice.
9. **Color & loudness:** LUT, normalize to the style's LUFS target.
10. **Style check:** §7.9. Auto-retry passes whose metrics fall out of tolerance (max 2 iterations).

### 7.6 Media library & external media

- **Local first:** the user's media folders (memes, reaction clips, SFX, music) are indexed with visual
  and audio embeddings plus filename tags. Semantic search is fully local.
- **Online sources are opt-in per source**, off by default, with a license field stored per asset:
  Wikimedia Commons (places/landmarks — ideal for GeoGuessr), Pexels/Pixabay-class stock,
  Freesound-class SFX, GIF APIs if their current terms allow it. API keys, where needed, are the
  user's own and stored in the macOS Keychain.
- Retrieval = model-written query → search → rank candidates by embedding similarity to the query and
  the moment's keyframe → top-1 used, top-5 kept as alternates (polish can swap them).
- Downloaded assets are cached in the library with source URL and license. Never fetch from a URL that
  came from page content rather than the user or a configured source.
- Show a clear warning in the UI that the user is responsible for rights to inserted media. Don't
  build features whose main purpose is ripping copyrighted video.

### 7.7 Resolve integration (DaVinci first)

- **Panel** (Workflow Integration plugin, React + TypeScript): tabs for **Jobs** (queue, progress,
  logs, cancel, pause), **Clips** (Detect Clips results, approve/reject), **Presets** (manage, learn,
  style report), **Polish** (chat, §7.8), plus **Settings** and **first-run**, opened from the panel
  header. Every screen is specified in §7.10. It talks only to the engine daemon (localhost, random
  port + token in a user-only file).
- **Build:** creates project bins (`CA/Source`, `CA/Inserts`, `CA/SFX`, `CA/Music`, `CA/Captions`),
  imports media, compiles the IR to timeline `<deliverable>_v1` using the track map, and sets
  timeline settings (resolution/fps/aspect) per preset.
- **Live view:** when Resolve is open, the user watches the timeline being built. Batch API calls to
  avoid UI freezes; report progress.
- **Render:** queue render jobs with preset-defined render settings. Output files go to a configured
  folder.
- **Headless:** if Resolve isn't running and the job needs Resolve, launch it with `-nogui`, then build
  and render. Otherwise render with the FFmpeg compiler.
- **Drift safety:** before patching a timeline, compare it with the IR's expected state. If the user
  edited it manually, either reconcile (read back trivial changes such as trims into a new IR
  version) or tell the user and create a fresh version instead of overwriting their work.

### 7.8 Polish — region-scoped revisions via chat (key feature)

**User flow (in Resolve):**
1. On a generated timeline, the user selects a range with **In/Out points** (read via the timeline's
   mark in/out API), *or* drops a **duration marker with a note** (read via timeline markers; the note
   is the request). Multiple markers = a batch "review pass".
2. The Polish tab shows the range: thumbnail strip, transcript excerpt, and **chips for every IR item
   overlapping the range** ("zoom_14 1.25×", "cap_88–cap_92", "media_3 'shocked cat'", "sfx_21
   boom"). Clicking chips narrows the target.
3. The user types a request: "no zoom here", "captions bigger and yellow", "swap the meme for
   something funnier", "cut the pause before the punchline", "add a vine boom on 'what'", "make this
   B&W", "music quieter".
4. The engine shows a **plan preview** in plain language ("Remove zoom_14; caption size 64→80 and
   color → #FFD400 for cap_88–92") and a diff summary. Apply on confirm (or auto-apply, a setting).
5. Result: a new timeline `<deliverable>_v{n+1}`. The previous version is kept. **Undo** = revert to
   any earlier version. Version history is listed in the panel.

**Engine design:**
- **Closed operation vocabulary** (typed, validated). At minimum: `remove(item)`,
  `set_param(item, key, value)`, `retime(item, d_start, d_end)`, `trim(range)`, `extend(range,
  source_slack)`, `add(kind, at, params)`, `replace_media(item, query|asset)`,
  `regenerate(pass, range, overrides)`, `set_effect(range, effect, params)`,
  `set_volume(track, range, db)`.
- **Interpretation:** (1) a deterministic phrase grammar handles common asks with zero AI; (2)
  otherwise one Tier 1/2 call maps the request to ops via guided generation, given ONLY the range
  context (items in range with params, transcript excerpt, preset rules) within the context budget;
  (3) if ambiguous, ask one clarifying question in the chat instead of guessing.
- **Scope lock (hard invariant):** items entirely outside the selected range must be **identical**
  in the new IR (same ids, same params). Items crossing the boundary are split or edited only
  inside the range. Property-based tests enforce this (§9).
- **Ripple:** if an op changes duration (trim/extend), shift downstream items as a block, keeping
  sync relationships (captions↔words, SFX↔triggers, inserts↔lines). Flag the ripple in the preview.
- **Minimal compile:** apply the IR diff to Resolve as a patch on a duplicated timeline (only the
  changed items are removed/added/updated). Re-render only affected caption/overlay clips. Target:
  a typical polish applies in seconds, not minutes.
- **Learning from polish:** log every applied op to the preset's `feedback.jsonl`. When the same kind
  of correction recurs (e.g., zoom reduced ≥ 3 times in a preset), suggest a preset update in the
  panel ("Lower default zoom 1.25→1.15 for 'geo-shorts'?"). **Never change a preset without the
  user's confirmation.**

### 7.9 Style check / QC

- Run the Learn Style analyzer on the **output** and compare with the preset's reference measurements:
  cut rate, shot-length distribution, zoom rate/scale, caption density/position/size, SFX density,
  insert rate, loudness. Report per-metric pass/fail against tolerances, plus an overall style score.
- Technical QC: black frames, frozen frames, audio clipping, loudness target, caption text vs.
  transcript (catch misspelled names), items off-screen, gaps on V1.
- Results show in the panel. Failures trigger the auto-retry in §7.5 or are flagged for polish.

### 7.10 UI & design system

The design system lives in `design/system-v2/` and is the UI's source of truth. **Read
`design/system-v2/README.md` first**, then each component's `components/<Comp>/README.md` before you
build it. It contains:

- `tokens.json` (colors in a `dark` and a `light` theme, type styles, spacing, radius, shadow,
  control sizes, timing) and `tokens.css` (the same as CSS variables).
- `components/bundle.css` + `bundle.js` (a reference React implementation on `window.CA`) +
  `index.d.ts` (props). Each component folder has a `README.md` (rules, what the consumer provides) and
  a `preview.html` (open it to see the component live).
- Screen mockups: `ScreenJobs`, `ScreenClips`, `ScreenPresets`, `ScreenPolish`. These fix layout,
  order, copy tone and states for each tab.

**Rules:**
- **Port, don't import.** The panel re-implements the reference components as typed React
  modules (`panel/src/ui/<Component>.tsx`) with the **same names, props, `ca-` class names and CSS
  variables**, plus unit tests. Copy `bundle.css` into the panel as the starting stylesheet and split it
  per component. Generate the panel's `tokens.css` from `design/system-v2/tokens.json` at build time
  (a small script) so values live in one place. Never paste hex values or pixel sizes into components;
  use tokens.
- **Dark theme in Resolve**, always (`data-theme="dark"`). The light theme exists for the standalone
  app (Phase 7).
- **Layout:** PanelHeader (connection status + settings) → Tabs (Jobs, Clips, Presets, Polish) →
  screen body. Must work at 360px wide (`panel-min`) and cap content at 560px beyond ~600px.
- **Content rules from the README:** sentence case, verb-first buttons, Resolve's own vocabulary
  (In/Out points, markers, timeline, render), plain-language errors with a next step, mono timecodes.
- **Accessibility:** keyboard-operable everything (tabs, chips, clip review with J/K/A/R/Space), visible
  `focus` ring, ARIA roles as in the reference components, status never shown by color alone, all
  motion off under Reduce Motion. Contrast is already verified for the token pairs; don't introduce
  new pairs without checking them.
- **New UI needs:** if a screen needs a component the system doesn't have, first propose it (name,
  props, states, which tokens) in `design/proposals/<Name>.md` and ask Nyika. Don't invent one-off
  styles inline.

**Screens not mocked yet — design them from the system's components and rules, and show Nyika a
static mockup (an HTML page using `tokens.css` + `bundle.css` + `bundle.js`) before building:**
- **Settings** (opened from the header, a full-height sheet with a back button): model tiers and
  order with an on-device status line ("Apple on-device model: available"), resource mode
  (SegmentedControl: Background / Balanced / Fast), "Pause while I'm live" toggle, folders (VODs,
  media library, renders), Twitch connection, media sources (each opt-in with its license note),
  optional cloud key (off by default, clearly labeled as never required), storage used by caches with
  a Clear button.
- **First-run** (3 short steps, `control-lg` buttons): check Resolve Studio connection → choose
  folders → optional model download (show size, explain it's one-time and stays on the Mac) → create
  or import a first preset.
- **Learn Style flow / style report** (inside Presets): paste links → job runs (appears in Jobs) →
  report with example frames per learned rule, editable values in Fields/Sliders, Save.
- **Long-form segments** (inside Clips, a second SegmentedControl view "Segments"): list of segments
  from markers/timestamps/descriptions, each with a preset picker and a Build button.

### 7.11 Jobs, notifications, settings

- Persistent job queue (SQLite), resumable after crash/reboot, cancellable, with per-stage progress
  and ETA.
- Settings: model tiers and order, resource mode (Background / Balanced / Fast), "pause while
  streaming", media sources, folders, Twitch connection, render presets.
- macOS notifications on job completion/failure.

---

## 8. Non-functional requirements (initial targets — measure on Nyika's Mac in Phase 1, then revise in an ADR)

| Metric | Target |
|---|---|
| Base install (no models) | ≤ 300 MB |
| Optional model download (Tier 2) | ≤ 4 GB total, user-consented |
| Idle daemon RAM | ≤ 150 MB; models unloaded after 5 min idle |
| Peak RAM during jobs | ≤ 8 GB in Balanced mode |
| Index a 3-hour VOD | ≤ 30 min in Balanced mode (transcription dominates; report actual) |
| Detect Clips after indexing | ≤ 2 min |
| Plan + build one short in Resolve | ≤ 60 s (excluding render) |
| Polish request → updated timeline | ≤ 15 s typical |
| Paid/network AI calls in default config | **0** |

Add a benchmark script (`bench/`) that records these on a fixed fixture set and fails CI if a
tracked metric regresses > 20%.

---

## 9. Testing strategy

- **Unit tests (pytest)** for every pass, the op vocabulary, the phrase grammar, scoring, rational
  time math, and IR schema round-trips.
- **Golden tests:** fixed fixture inputs → snapshot IR JSON. Changes to snapshots must be reviewed and
  explained in the commit message.
- **Property-based tests (Hypothesis)** for polish: random IRs + random ranges + random ops ⇒ items
  outside the range are unchanged; no overlaps on single-item tracks; captions stay within their words;
  durations are consistent after ripple.
- **Contract tests:** one shared test suite runs against `MockResolveBackend` (always) and the real
  Resolve backend (marked `@pytest.mark.resolve`, local only with Resolve Studio open).
- **Fixtures:** tiny synthetic media generated by a script (FFmpeg test patterns, tones, TTS or
  pre-recorded speech ≤ 30 s, fake chat logs). Commit the generator, not big binaries. Real VOD
  fixtures stay local (gitignored) and are referenced by path in `eval/config.local.yaml`.
- **Evals (`eval/`):**
  - Clip detection precision/recall/F1 vs. `eval/expected/` (extend the existing labels; Nyika adds
    labels per stream).
  - Segment boundary error (seconds).
  - Style-match score for each preset on held-out clips.
  - Polish suite: ≥ 40 (request, range, expected ops) cases. Measure op accuracy for grammar-only vs.
    each model tier.
  - Every eval run writes `eval/results/<date>_<git-sha>.json`. Compare to the last run in the PR/
    commit message when a model, prompt, or pass changes.
- **CI (GitHub Actions, macOS runner):** lint, typecheck, unit, golden, property, contract-with-mock,
  benchmark-smoke. No models and no Resolve in CI; Tier 1/2 are stubbed with recorded responses.
- **UI tests (panel):** `vitest` + Testing Library for every `panel/src/ui` component (renders,
  states, keyboard, ARIA). A dev-only **gallery** route renders every component in every state in
  both themes. Playwright takes gallery screenshots in CI (dark and light, at 360px and 560px) and
  diffs them against approved baselines. `axe-core` runs on the gallery and on each screen with zero
  violations allowed.
- **Token guard:** a test fails if any panel `.tsx`/`.css` file contains a raw hex color or a pixel
  value that matches a token (use the variable).
- **Test-first for bugs:** every bug fix starts with a failing test that reproduces it.

---

## 10. Development process

### 10.1 Habits (always)

- **Read before writing.** Understand the existing module and its tests before changing it.
- **Small, focused changes.** One concern per commit. No drive-by refactors mixed with features.
- **Conventional Commits:** `feat(index): …`, `fix(polish): …`, `test(…)`, `refactor(…)`,
  `docs(…)`, `perf(…)`, `chore(…)`. The body explains *why* and notes any eval/bench changes.
- **Commit at every milestone listed below**, and whenever tests go green after a meaningful step.
  Never commit with failing tests on the main branch.
- **Branches:** `phase-N/<short-name>` per phase, each stacked on the previous one and pushed at every
  milestone. Tag `v0.N.0` at each phase end. Merge to `main` after Nyika's final test of the whole
  spec (see the checkpoint policy at the top).
- **Tooling:** `ruff` (lint + format), `pyright` (strict on new modules), `pytest`, `hypothesis`,
  `pre-commit` hooks. Panel: `eslint`, `prettier`, `tsc --noEmit`, `vitest`.
- **ADRs:** any non-obvious decision (model choice, Resolve API approach, caption method, IR changes)
  gets `docs/adr/NNNN-title.md` (context, options, decision, evidence, consequences).
- **Docs kept current:** `CLAUDE.md` (how to build/test/run, conventions, gotchas — keep it short),
  `README.md` (user-facing), `CHANGELOG.md` (per tag), `THIRD_PARTY.md` (every model/library/asset
  with license).
- **Logging:** structured logs (JSON lines) per job in `~/Library/Logs/content-automator/`. No
  print-debugging left in code.
- **Config:** typed settings (pydantic-settings). No magic constants scattered around; tuned constants
  live in one module with comments citing the eval that justified them.
- **Secrets:** never commit keys/tokens. Use the Keychain for user secrets and `.env` for dev only
  (gitignored; keep `.env.example` updated).
- **Ask before:** adding a dependency > 50 MB or any PyTorch dependency, adding a model, adding any
  network call, changing the IR schema major version, deleting existing functionality, or changing
  tuned constants in `keep_ranges.py`.
- **When stuck** on a Resolve API behavior: write a minimal probe script in `spikes/`, record findings
  in an ADR, and don't guess.
- **UI discipline:** build screens only from `panel/src/ui` components and tokens. Match the screen
  mockups in `design/system-v2/components/Screen*/`. Before building a screen that has no mockup, show a
  static mockup first (§7.10). Treat `design/system-v2/` as read-only. Propose changes in
  `design/proposals/`, and once Nyika approves, update the system files and the panel together in one
  commit.

### 10.2 Phases, milestones (= commits), and checkpoints

**Phase 0 — Audit & foundation**
- M0.1 Read the whole repo. Write `docs/AUDIT.md`: what exists, what's reusable, gaps vs. this spec,
  risks.
- M0.2 Tooling: uv project, ruff, pyright, pytest, hypothesis, pre-commit, CI workflow. Existing
  tests pass.
- M0.3 `CLAUDE.md`, `docs/adr/0001-architecture.md` (this spec's architecture, adapted to findings).
  Confirm `design/system-v2/README.md` is present and summarize the design system in `CLAUDE.md`
  (where it lives, the porting rule, the token guard).
- M0.4 Spikes (`spikes/`), each with an ADR: (a) connect to Resolve Studio 21.1+ from an external
  Python process and from a Workflow Integration plugin "hello world"; (b) read timeline mark in/out
  and markers; (c) animated zoom approach (§6.2-1); (d) caption approach (§6.2-2); (e) Apple
  on-device model call from Python with guided JSON output (and an image if supported); (f) MLX VLM
  call with JSON output; (g) produce `capabilities.json`.
- **CHECKPOINT 0:** report spike results, recommended approaches, and the measured Mac baseline. Wait
  for approval.

**Phase 1 — Engine core: Index, IR, FFmpeg shorts (no Resolve yet)**
- M1.1 Edit IR schema + rational time + round-trip tests.
- M1.2 Index stage (proxy, transcript reuse, audio events, shots, OCR, faces, embeddings) with
  caching and resume.
- M1.3 Daemon + job queue + CLI (`ca index`, `ca jobs`, `ca find`, `ca build`).
- M1.4 Model Router with Tier 0 + Tier 1 + Tier 2 + stubs; budgets; caching.
- M1.5 Passes 1, 3, 4, 5, 7, 9 from a **hand-written** preset; FFmpeg compiler renders a 9:16 and a 1:1
  short.
- M1.6 Bench script + first measured numbers.
- **CHECKPOINT 1:** Nyika reviews 3 rendered shorts from a real VOD.

**Phase 2 — Resolve compiler & panel MVP**
- M2.1 `resolve_api/` wrapper + capabilities + contract tests (mock + real).
- M2.2 IR → Resolve timeline (bins, tracks, items, zooms, captions, SFX, music) using the Phase-0
  decisions.
- M2.3 Panel foundation: Workflow Integration plugin scaffold (React + TypeScript + Vite), the
  tokens build script, and the port of the design-system components into `panel/src/ui` with tests,
  the gallery route, Playwright screenshot baselines and axe checks.
- M2.4 Static mockups of Settings and first-run (§7.10). **CHECKPOINT 2a:** Nyika approves the
  mockups before they're built.
- M2.5 Panel shell (PanelHeader with live connection status, Tabs), Jobs tab per `ScreenJobs`,
  Settings and first-run, all talking to the daemon.
- M2.6 Headless mode + notifications.
- **CHECKPOINT 2:** Nyika watches a timeline build live in Resolve from the panel, renders it, and
  reviews the panel against the design system in both widths.

**Phase 3 — Context & Detect Clips**
- M3.1 Twitch ingest (chat replay, viewer clips, stream markers) with the user's OAuth.
- M3.2 Context timeline + segment labeling.
- M3.3 Detect Clips (signal scoring → top-K → per-candidate model call) + Clips tab per
  `ScreenClips` (with the evidence signals on every card and J/K/A/R/Space review keys).
- M3.4 Segments mode (timestamps, descriptions, markers) for long-form + passes 2 and 8, including
  the Segments view (mockup first).
- M3.5 Eval: precision/recall vs. labels; compare to the old Mode B.
- **CHECKPOINT 3:** clip-detection eval results + Nyika's review of detected clips.

**Phase 4 — Style packs & Learn Style**
- M4.1 Style pack format + preset management (CLI + Presets tab per `ScreenPresets`).
- M4.2 Measurement analyzers (cuts, zooms, captions, layout, audio/SFX, color, loudness).
- M4.3 External-media detection + trigger→media rules.
- M4.4 `style.md` generation + style report (Learn Style flow, mockup first; MetricRow/StyleScore).
- M4.5 Style check (§7.9) + auto-retry loop.
- **CHECKPOINT 4:** learn 2 presets from Nyika's references; compare style scores; Nyika judges output.

**Phase 5 — Media library & inserts**
- M5.1 Local library indexing + semantic search.
- M5.2 Opt-in online sources with license capture.
- M5.3 Pass 6 (media inserts) with alternates.
- **CHECKPOINT 5.**

**Phase 6 — Polish**
- M6.1 Op vocabulary + scope-lock invariant + property tests.
- M6.2 Phrase grammar + model interpretation + clarifying questions.
- M6.3 IR diff → Resolve patch on duplicated timeline; version history + undo.
- M6.4 Polish tab per `ScreenPolish`: range read from In/Out and markers, RangeTimeline with locked
  items outside the range, item Chips as targets, ChatMessage/Composer, PlanPreview, VersionList, and
  the multi-marker review pass.
- M6.5 Drift detection/reconcile.
- M6.6 Feedback log + preset-update suggestions.
- M6.7 Polish eval suite (≥ 40 cases).
- **CHECKPOINT 6:** Nyika polishes real edits end to end.

**Phase 7 — Hardening & expansion**
- Packaging (signed/notarized installer, launchd agent, first-run model download), standalone
  menu-bar app for remote use (Tauri + the same `panel/src/ui` components; light and dark themes;
  mockup first), OTIO export, then Windows, then Premiere UXP. Each starts with its own spike + ADR.

### 10.3 Definition of done (every milestone)

- Tests for the new behavior exist and pass, CI is green, and lint/typecheck are clean.
- Default config still makes zero paid/network AI calls (a test asserts this by blocking network in
  the AI layer).
- The feature works with AI fully disabled (degraded but functional) or the limitation is documented.
- Docs/ADRs updated, `CHANGELOG.md` entry, committed with a Conventional Commit message.
- Bench numbers recorded if the milestone touches a hot path.
- UI milestones: matches the design system and its screen mockup; works at 360px and 560px;
  keyboard-only usable; axe clean; screenshot baselines updated and reviewed; no raw colors or sizes
  (token guard passes); motion stops under Reduce Motion.

---

## 11. Phase 0 — start here

1. Read this whole file, then the whole repo.
2. Create branch `phase-0/foundation`.
3. Do M0.1 → M0.4 in order, committing at each milestone.
4. At CHECKPOINT 0, reply with: the audit summary, spike results (what worked, what didn't, with
   evidence), recommended decisions for §6.2 items 1–4 and the §5 model choice, measured baseline
   numbers, and open questions for Nyika. Then stop and wait.
