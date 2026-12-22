# The v1 pipeline (AI Clipper)

> This was the project README before v2. The v1 layers below still run and still matter: v2 builds on
> them (`transcription/`, `cutting/keep_ranges.py` is pass 1 of every edit, `analysis/` is the opt-in
> cloud tier). For the current project, see the [main README](../README.md).

Turn a raw stream/VOD into a trimmed YouTube edit and a batch of short vertical
clips — automatically. AI Clipper transcribes the video, uses an LLM (Claude
or Gemini) to decide what's worth keeping, mechanically trims dead air with
silence + word-gap detection, and renders the result with either plain
**ffmpeg** or **DaVinci Resolve**.

> The project lives in [`ai-clipper/`](../ai-clipper/). All commands below are
> run from inside that directory.

## What it does

1. **Transcribe** the VOD with word-level timestamps (local, via
   [faster-whisper](https://github.com/SYSTRAN/faster-whisper) — no API key
   needed for this step).
2. **Analyze** the transcript with an LLM to decide what's clip-worthy —
   which stretches of a long VOD belong in a single trimmed-down YouTube
   edit, and/or which short moments work as standalone vertical clips.
3. **Build keep-ranges** — a mechanical (non-LLM) pass that finds the exact
   in/out points to cut, using transcript word-gaps refined by ffmpeg's
   audio-energy silence detection.
4. **Render**, either:
   - **directly with ffmpeg** (`cli/ffmpeg_cut_cli.py`) — no other software
     required, or
   - **through DaVinci Resolve** — a script writes a decision JSON, you run a
     small script *inside* Resolve to build the timeline, then export/grade/
     reframe using Resolve's own tools.

## Architecture

```mermaid
flowchart TD
    subgraph L1["Layer 1 — Transcription (local, no API key)"]
        A[VOD file] --> B["faster-whisper\nword-level transcript"]
        A --> C["ffmpeg silencedetect\n-30dB / 6s coarse pass"]
        B --> D[(transcript.json)]
        C --> D
    end

    subgraph L2["Layer 2 — Analysis (LLM: Claude or Gemini)"]
        D --> E{"Mode A\nfull-VOD segments"}
        D --> F{"Mode B\nshort clip candidates"}
        D --> G{"Mode C\nfind a described moment"}
        D --> G2{"Mode D\noff-topic detection"}
        E --> H["keep: true/false\nper activity segment"]
        F --> I["20-40s clips\n70s hard cap, deduped"]
        G --> J["one clip per\nnatural-language query"]
        G2 --> J2["cut | review ranges\n+ category, confidence"]
    end

    subgraph L3["Layer 3 — Execution (mechanical, deterministic)"]
        H --> K["build_keep_ranges\nword-gap (primary) +\naudio-energy -40dB/2s (refine)"]
        C -.refines boundaries.-> K
        K --> K2["--pause-mode tighten (opt-in)\ncompress 0.4-2.5s gaps to 0.2s\nkeep longer gaps as beats\nvoice-band guard protects laughter"]
        K --> L[(decision.json\nkeep_ranges)]
        K2 --> Q["build_decision\nkeep_ranges MINUS cut ranges\nsnap to word edges"]
        J2 --> Q
        Q --> L2[(decision.json\n+ markers + report)]
        L2 --> M
        I --> L
        J --> L
        L --> M{Render backend}
        M -->|"no Resolve needed"| N["ffmpeg trim + concat + fade\ncli/ffmpeg_cut_cli.py"]
        M -->|"frame-accurate, Resolve tools"| O["Resolve scripting API\n01_cut_segments.py / render_cli.py"]
        N --> P[Rendered MP4]
        O --> P
    end
```

**Text version of the flow:**

```
VOD
 ├─ faster-whisper  → word-level transcript (segments + words + timestamps)
 └─ ffmpeg silencedetect (-30dB / 6s) → coarse "silences" list
        │
        ▼
transcript.json  ──► LLM analysis (Claude Sonnet or Gemini) ──►
        │                                   Mode A: segments{start,end,label,keep}
        │                                   Mode B: clips{start,end,type,confidence,reason,sfx_points}
        │                                   Mode C: named_clips (one per free-text query)
        │                                   Mode D: offtopic{start,end,category,confidence,action,reason}
        ▼
build_keep_ranges (mechanical, no LLM)
   - transcript word-gaps ≥ 2.0s are the PRIMARY cut signal
   - a fine audio-energy pass (-40dB / 2s) only nudges the cut boundary,
     it never vetoes a cut
   - padding, min-cut, min-keep guards applied
   - OR --pause-mode tighten: compress 0.4-2.5s gaps to 0.2s, keep
     gaps ≥ 2.5s in full as beats, voice-band guard protects laughter
        ▼
build_decision (mechanical, no LLM)   ◄── Mode D cut ranges
   - keep_ranges MINUS cut ranges, boundaries snapped to word edges
   - review ranges stay in the timeline (yellow marker, report line)
        ▼
decision.json  { source_file, keep_ranges, flagged_for_review,
                 offtopic_cuts, markers, report }
        │
        ├─── ffmpeg_cut_cli.py ─────────────► rendered .mp4  (no Resolve)
        │
        └─── 01_cut_segments.py (run inside  ► Resolve timeline + markers
             Resolve's Scripts menu) / render_cli.py   → export, reframe, grade, etc.
```

## How highlights are decided

### Transcription + silence (Layer 1)

`transcription/transcribe.py` runs faster-whisper over 20-minute chunks (15s
overlap, so no sentence is lost at a chunk boundary) and produces word-level
timestamps. Alongside it, `transcription/silence.py` runs ffmpeg's
`silencedetect` filter once over the whole file:

```python
# transcription/silence.py
DEFAULT_NOISE_DB = -30
DEFAULT_MIN_DURATION = 6.0
```

These defaults were tuned against a real 2h8m stream VOD: at the spec's
original 1.5s minimum, ordinary speech pauses were getting flagged as
"silence" (568 false positives). Raising the minimum to 6.0s left only the
real dead-air stretches.

### Mechanical cut-point selection (Layer 3, `cutting/keep_ranges.py`)

This is the part that decides *exactly* where a cut starts and ends, and it's
deliberately **not** an LLM call — it's a deterministic pass over the
transcript so cut points are frame-accurate and reproducible. The key design
decision, from the module's own docstring:

> The streamer talking is what defines a highlight-worthy moment, not
> ambient loudness, so transcript word-gaps are now the PRIMARY signal and
> are accepted on their own. The audio-energy pass is downgraded to an
> optional boundary-refinement nudge — it can no longer veto a cut.

This mattered in practice: game audio/music playing under a pause kept the
track above the amplitude floor, so gating purely on audio energy (the
original spec) missed most real "streamer isn't talking" gaps. In code:

```python
# cutting/keep_ranges.py
GAP_THRESHOLD = 2.0          # min transcript word-gap to even consider a cut
BOUNDARY_TOLERANCE = 0.3     # disagreement w/ audio-energy beyond this snaps to audio-energy
TRAILING_PAD = 1.0           # silence kept after the last word
LEADING_PAD = 0.4            # silence kept before the next word
MIN_CUT = 1.5                # don't bother cutting less than this much
MIN_KEEP = 1.0                # merge/reject keep-ranges shorter than this (flicker-cut guard)
ENERGY_NOISE_DB = -40.0      # fine-grained audio-energy refinement pass
ENERGY_MIN_DURATION = 2.0
```

For every gap between two consecutive words that's ≥ `GAP_THRESHOLD`: if a
detected audio-energy silence overlaps that gap, its start/end only replaces
the word-boundary anchor when they disagree by more than
`BOUNDARY_TOLERANCE` seconds — otherwise the transcript's own timing wins.
Padding is then applied (and scaled down if the gap's too short to fit the
full pad), and any resulting keep-range under `MIN_KEEP` gets merged into its
neighbor so you never get a flicker-cut.

#### Pause tightening (`--pause-mode tighten`, opt-in)

The default mode above removes *dead air*. For a full-length edit where the
goal is pacing rather than length, `--pause-mode tighten` instead **compresses**
pauses, Descript-style, and leaves long ones completely alone:

| word gap | what happens |
|---|---|
| under `--tighten-min-gap` (0.4s) | left alone — natural speech rhythm |
| 0.4s up to `--tighten-max-gap` (2.5s) | squeezed to `2 × --tighten-pad` = 0.2s total (0.1s after the last word, 0.1s before the next) |
| 2.5s and over | kept **in full** — at that length a pause is a deliberate beat |

Two things make this safe:

- **The voice guard.** The transcript only knows about *words*, so laughter, a
  reaction, or an "ohhhh" sits inside what looks like an empty gap —
  compressing it would clip the reaction. A voice-bandpassed activity pass
  (`transcription/silence.py:detect_voice_silences`, 200–3000 Hz then
  `silencedetect` at 0.1s granularity) blocks compression on any gap holding
  ≥ `--voice-run` (0.25s) of sustained sound. The bandpass is what makes this
  work on a single mixed track with game audio and music under everything —
  the same problem that defeated the raw `-40dB` pass. It costs ~10s for a
  2-hour VOD and is cached. `--no-voice-guard` disables it; don't.
- **Floors low enough to survive.** `min_cut`/`min_keep` drop to 0.05s/0.1s in
  this mode. The silence-mode floors (1.5s/1.0s) would merge every trim away
  and the mode would silently be a no-op. The `MAX_REMOVED_FRACTION` warning
  still fires at 40%.

Because the beat rule keeps *every* gap over 2.5s, a VOD with genuinely dead
stretches can still drag. `--dead-air-gap 10` is the escape hatch: gaps at or
above it get cut out (with the silence-mode pads) instead of kept. Off by
default. Measured on the 2h08m test VOD: tightening alone cuts 7.3%, adding
`--dead-air-gap 10` takes it to 24%.

### LLM analysis (Layer 2, `config/prompts/`)

Four prompt modes, all forced into a structured tool call (no free-text
parsing) and validated against a pydantic schema (`analysis/schemas.py`):

| Mode | Prompt | Output | Purpose |
|---|---|---|---|
| **A** | `mode_a_segments_v1.md` | contiguous `{start, end, label, keep}` covering the whole VOD, no gaps | Long-form VOD → trimmed YouTube edit (drop dead air/AFK stretches, keep everything else) |
| **B** | `mode_b_clips_v1.md` | `{start, end, type, confidence, reason, sfx_points}` | Short-form clip candidates (funny / informational / wholesome / sad / scary) |
| **C** | `mode_c_find_clips_v1.md` | one `{name, start, end, found, reason}` per free-text query | "Find the clip where X happened" — locate a specific remembered moment |
| **D** | `mode_d_offtopic_v1.md` | `{start, end, category, confidence, action, reason}` | Find stream housekeeping and unrelated detours to cut from a topic-driven edit |

Mode D takes a `--topic` describing what the video is about, and judges
everything against it. Categories it will cut: `thanks`, `alerts`, `welcome`,
`promo`, `brb`, `tech_check`, `chat_unrelated`. Two guardrails, enforced in
code and not just asked for in the prompt:

- `action: cut` requires confidence ≥ `CUT_CONFIDENCE_MIN` (0.75); below that
  it's downgraded to `review`.
- `tangent` — off-topic but entertaining — is **always** `review`, never cut,
  at any confidence. A good tangent is often the best part of the video.

Checked twice: once in `analysis/client.py:_enforce_cut_policy` and again in
`cutting/decision.py`, so a hand-edited or stale off-topic file can't sneak an
unreviewed cut onto the timeline.

Mode B runs over sliding 20-minute windows (2-minute overlap) so a 2+ hour
VOD never has to fit in one context window, then deduplicates near-duplicate
candidates found in the overlap:

```python
# analysis/schemas.py — hard constraints Mode B output must satisfy
CLIP_MIN_SOFT = 20.0   # target: 20-40s clips
CLIP_MAX_SOFT = 40.0
CLIP_MAX_HARD = 70.0   # schema-level rejection above this — not just a style note
```

Dedup is a plain overlap check (`analysis/client.py:_dedupe_clips`), not a
second LLM pass — two candidates merge when their windows overlap by more
than half of the shorter clip's length, and the higher-confidence one wins.
Kept mechanical on purpose: it's a "which one is bigger" decision, not one
that needs the model's understanding of content.

Mode D uses the same windowing, but merges the overlap differently: clips
*compete* (pick the better one), whereas off-topic ranges describe
*territory*, so two overlapping flags of the same category become one range
spanning both — and `review` beats `cut` when the two windows disagree, since
one window seeing content there is reason enough not to auto-cut it.

Mode C skips windowing entirely — it gets the *full* transcript in one call,
since locating one described moment benefits from full context and isn't an
exhaustive scan.

### Merging the two layers (`cutting/decision.py`)

Layers 2 and 3 answer different questions — Layer 3 asks *where is there
slack between words* (mechanical), Layer 2 asks *which stretches aren't the
subject* (judgment). `cutting/decision.py` is the only place they meet, and
the meeting is a plain set subtraction: `keep_ranges` minus the `cut` ranges.
`review` ranges are never removed — they stay in the timeline as a yellow
marker and a line in the report.

Order matters, and it only works one way. Pause tightening runs **first**, on
the raw word gaps, and off-topic cuts are subtracted from its output. Doing it
the other way would hand the tightener gaps that are artifacts of its own
joins rather than real pauses in the speech. Subtracting afterward can only
remove more, never re-introduce a pause.

Boundaries from the model get snapped onto word edges in two steps: expand
outward to whole words (so a cut never leaves half a shoutout audible), then
pull the cut point into the surrounding silence, stopping `JOIN_PAD` (0.1s)
from the neighbouring word — so an off-topic join lands with the same 0.2s of
air as a tightened pause instead of announcing itself as a jump cut.

One number worth knowing how to read: per-category seconds are reported as
both *runtime removed* and *source span*, which are not the same once
tightening has run. A 26s shoutout full of pauses only buys back 21s of
runtime, because the pause pass already took the rest. The report leads with
runtime removed.

## Two render pipelines

Both consume the same `decision.json` shape:
`{"source_file": "/path/to/vod.mp4", "keep_ranges": [{"start": 0.0, "end": 8.0}, ...]}`
(or a raw Mode A decision — `{"segments": [...]}` — which both backends
convert by dropping `keep: false` segments).

### Option 1 — FFmpeg direct (no other software)

```bash
python -m cli.ffmpeg_cut_cli decision.json out.mp4 --fade-sec 1.0
```

Trims each `keep_range` with ffmpeg's `trim`/`atrim` filters, concatenates
them back to back, fades in/out, and encodes with `libx264`/`aac`. Fully
self-contained — good default if you don't have DaVinci Resolve installed.

### Option 2 — DaVinci Resolve (frame-accurate, access to Resolve's toolset)

Two ways to drive Resolve:

1. **Manual, via the Scripts menu** (`execution/resolve_scripts/`) — run from
   Resolve's `Workspace → Scripts → Edit` menu (these scripts only run inside
   Resolve's own embedded Python interpreter, not from a terminal):
   - `01_cut_segments.py` — cut a VOD down to its keep_ranges on a new
     timeline, and place markers if the decision has them. It finds its input
     from, in order: a path argument, `$AI_CLIPPER_DECISION_JSON`,
     `decision_path.txt` next to the script (written automatically by
     `build_decision_cli`), then the constant at the top — so the normal
     pipeline needs no hand-editing. Appends in batches of 200, since pause
     tightening turns a 2-hour VOD into thousands of ranges and one API call
     each would take minutes.
   - `03_reframe.py` — cut one clip and reframe it 16:9 → 1:1 with Resolve's
     `SmartReframe()`.
   - `04_named_clips.py` — cut every clip from a Mode C named-clips JSON onto
     its own named timeline.
2. **Scripted, via `render_cli.py`** — drives Resolve Studio's scripting API
   directly from the terminal (Resolve must be open with a project loaded,
   and *"External scripting using"* enabled in Preferences → General):
   ```bash
   python -m cli.render_cli vod.mp4 decision.json out.mp4 --fade-sec 1.0
   ```

Resolve's scripting API has no fade primitive, so fades there are applied by
rendering the cut timeline and running one ffmpeg pass over the export — the
LLM never touches pixels either way, and Resolve still does the actual
frame-accurate cutting.

## Setup

**Prerequisites**
- Python 3.11+
- [ffmpeg](https://ffmpeg.org/) / ffprobe on your `PATH` (`brew install ffmpeg` / `apt install ffmpeg`)
- One API key: [Anthropic](https://console.anthropic.com/) (`ANTHROPIC_API_KEY`) or [Gemini](https://aistudio.google.com/apikey) (`GEMINI_API_KEY`) — pay-as-you-go keys, not a Claude.ai/Claude Code subscription
- *(optional, only for the Resolve pipeline)* DaVinci Resolve **Studio** (the scripting API needs Studio, not the free version)

**Install**

```bash
git clone <this-repo>
cd ai-clipper
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# edit .env and paste in ANTHROPIC_API_KEY or GEMINI_API_KEY
```

## Usage

```bash
# 1. Transcribe (local — no API key needed for this step)
python -m cli.transcribe_cli vod.mp4 --out transcript.json

# 2a. Mode A — decide what to keep for a trimmed full VOD → YouTube edit
python -m cli.analyze_cli transcript.json a --out mode_a.json

# 2b. Mode B — find short vertical-clip candidates
python -m cli.analyze_cli transcript.json b --out mode_b.json

# 2c. Mode C — find a specific moment you remember
python -m cli.find_clips_cli transcript.json named_clips.json \
    --query "the clip where my teammate said the guy was 1hp"

# 2d. Mode D — find stream housekeeping / off-topic detours to cut
python -m cli.analyze_cli transcript.json d --out mode_d.json \
    --topic "Nyika and Devin rank streamers into tiers, arguing over each placement"

# 3. Build precise cut points for one window (mechanical, no LLM)
python -m cli.build_keep_ranges_cli vod.mp4 transcript.json 0 3600 decision.json

# 4. Render — pick one:
python -m cli.ffmpeg_cut_cli decision.json out.mp4          # no Resolve needed
python -m cli.render_cli vod.mp4 decision.json out.mp4      # via Resolve scripting API
```

`analyze_cli`, `find_clips_cli`, and `build_keep_ranges_cli` all cache their
results under `eval/cache/`, keyed off the VOD's path/size/mtime — re-running
the same step is free until you pass `--force`. Mode B and D also cache
*per window*, so if a long run dies partway (a transient API 503, say), just
re-run the same command — it picks up where it stopped.

### Recipe: full-length talking VOD → YouTube edit

Tighten the pacing, cut the housekeeping, and hand Resolve one decision file
covering the whole VOD:

```bash
VOD="eval/vods/my stream.mp4"
DUR=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$VOD")

# 1. transcribe (slow, local, cached — ~0.5x realtime on CPU)
python -m cli.transcribe_cli "$VOD" --out transcript.json

# 2. pause tightening over the WHOLE VOD (0 -> duration)
python -m cli.build_keep_ranges_cli "$VOD" transcript.json 0 "$DUR" \
    keep_ranges.json --pause-mode tighten

# 3. off-topic detection — be specific in --topic, everything is judged against it
python -m cli.analyze_cli transcript.json d --out offtopic.json \
    --topic "Nyika and Devin rank streamers into tiers, arguing over each placement"

# 4. merge into one decision + a markdown report, and point Resolve at it
python -m cli.build_decision_cli transcript.json keep_ranges.json \
    decision.json --offtopic-json offtopic.json
```

`ai-clipper/make_ranking_edit.sh` wraps steps 2–4 of that (it derives the
duration itself and passes any extra flags through to the tightening step), so
once a transcript exists the whole edit is one command:

```bash
./make_ranking_edit.sh                      # beats kept in full, as specified
./make_ranking_edit.sh --dead-air-gap 10    # also cut dead stretches over 10s
./make_ranking_edit.sh --tighten-pad 0.15   # looser pacing (0.3s pauses)
```

Then in Resolve: open a project, `Workspace → Scripts → Edit → 01_cut_segments`.
It reads `decision.json` via the pointer file step 4 wrote, builds the
timeline, and marks it up — **red** at each off-topic cut, **yellow** spanning
each range to review. `decision_report.md` has the runtime before/after, the
pause-trim count, seconds cut per category, and every review range with
timestamps.

## Repo layout

```
ai-clipper/
├── transcription/      Layer 1 — faster-whisper transcription + ffmpeg silence detection
├── analysis/            Layer 2 — LLM backends (Claude/Gemini), prompts→schema validation, caching
├── config/prompts/       Mode A/B/C/D prompt templates
├── cutting/              Layer 3 — mechanical keep-range builder (word-gap + audio-energy),
│                          pause tightening, and the Layer 2 + 3 merge into one decision.json
├── execution/            Render backends: ffmpeg-only, DaVinci Resolve (API + manual scripts)
├── cli/                  Command-line entrypoints for every step above
├── common/               Shared env loading + progress reporting
└── eval/                 Scoring harness + smoke tests + local cache/decisions (gitignored)
```

## Notes

- Every stage is deterministic and cacheable except the two LLM calls
  (Mode A/B/C); nothing here retries silently on a schema-invalid LLM
  response more than twice before raising (`analysis/client.py`).
- The mechanical keep-range builder warns (doesn't fail) if a window would
  have more than 40% of its content cut — a signal to sanity-check the
  thresholds before trusting the output on unusual audio.
- `execution/resolve_scripts/*.py` must be run through Resolve's own
  `Workspace → Scripts` menu, not `python script.py` from a terminal —
  Resolve injects the `bmd` global those scripts rely on.
