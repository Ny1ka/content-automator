# ADR 0005: Styled captions (spike d, §6.2-2)

- Status: **proposed**. Rendering is measured. Resolve placement is pending a live run.
- Date: 2026-12-19 · Probes: `spikes/d_captions/render_cards.py` (run), `spikes/resolve_probe.py --captions DIR`

## Options

| Option | Style accuracy | Portability | Notes |
|---|---|---|---|
| Resolve subtitle track | low (track-wide styling, limited fonts and effects) | Resolve only | `CreateSubtitlesFromAudio` is auto only; no per-card style |
| Text+ via Fusion title per card | high | Resolve only | per-card Fusion comp; the slowest to build, version-fragile |
| **Pre-rendered alpha clip per card** (ProRes 4444) | exact (we draw every pixel) | Resolve, FFmpeg compiler, OTIO, Premiere | one IR item = one file, cached by content hash |

## Finding: this ffmpeg can't draw text

The Homebrew ffmpeg 8.1.2 here has **no libass, no drawtext, no freetype** (`capabilities.ffmpeg.filters`).
So the cards are drawn with **Pillow** (RGBA frames: stroke, fill, emphasis colour, a 4-frame pop
scale-in, then a hold) and piped to `prores_ks -profile:v 4444 -pix_fmt yuva444p10le`. ffprobe confirms
`prores 4444, yuva444p12le`: **alpha survives**.

## Measured (40 cards × 1.2 s, 60 fps, M3 Pro)

| Canvas | Workers | Wall time | Per card | Size per card |
|---|---|---|---|---|
| 1080×1920 (full frame) | 1 | 48.5–55.8 s | 1.3 s | 7.5 MB |
| 1080×1920 | 8 | 45.4 s | (I/O bound) | 7.5 MB |
| 1080×320 band | 1 | 10.9 s | 0.26 s | 5.6 MB |
| **1080×320 band** | **8** | **7.2–8.8 s** | 1.4–1.7 s | 5.6 MB |

So a band canvas plus parallel workers fits the "≤ 60 s to build a short" budget with room to spare, and
re-rendering one card during polish is ~0.25 s. The band is positioned with the item's `Tilt` in Resolve,
and with overlay `y` in the FFmpeg compiler.

Visual check: `spikes/results/` lists the runs. A rendered frame ("it's ECUADOR", white plus #FFD400
emphasis, 10 px black stroke) reads correctly. Note: a 10 px stroke fills narrow letter apertures (the
"C" in Arial Black). That's a style-pack knob (`captions.stroke_px`), not a renderer bug.

## Decision (proposed)

Adopt pre-rendered alpha band clips: one per caption card on V4, Pillow plus `prores_ks`, rendered in
a process pool and cached by hash of (text, style, timing). Pillow (HPND license, ~5 MB) becomes a
runtime dependency in M1.5. Fonts come from the style pack's `assets/fonts/` or system fonts, never
downloaded silently.

## Pending

Live probe: import 40 cards, `AppendToTimeline` on V4 at `recordFrame` (timed), `Tilt` placement, and a
visual check that Resolve composites the alpha over V1.
