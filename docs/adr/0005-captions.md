# ADR 0005: Styled captions (spike d, §6.2-2)

- Status: **accepted** (measured 2026-12-19, including Resolve placement and a rendered composite)
- Probes: `spikes/d_captions/render_cards.py`, `spikes/resolve_probe.py --captions DIR`, `spikes/resolve_render_check.py`

## Options

| Option | Style accuracy | Portability | Notes |
|---|---|---|---|
| Resolve subtitle track | low | Resolve only | `CreateSubtitlesFromAudio` is auto only (returned False on a speechless test clip) |
| Text+ via Fusion per card | high | Resolve only | per-card comp; fragile |
| **Pre-rendered alpha clip per card** | exact | Resolve, FFmpeg, OTIO, Premiere | one IR item = one cached file |

## Evidence

- Homebrew ffmpeg (8.1.2, and 9.1 after the upgrade) has **no libass/drawtext/freetype**. Cards are drawn
  with Pillow and encoded with `prores_ks -profile:v 4444 -pix_fmt yuva444p10le`. ffprobe reads back
  `prores 4444 yuva444p12le`.
- Render time for 40 cards × 1.2 s at 60 fps:

  | Canvas | Workers | Wall time |
  |---|---|---|
  | 1080×1920 | 1 | 48–56 s |
  | 1080×1920 | 8 | 45 s (I/O bound) |
  | **1080×320 band** | **8** | **7.2–9.7 s** |

- Resolve: 40 cards `ImportMedia` 0.02 s, `AppendToTimeline` on **V4 at `recordFrame`** 0.06 s, `Tilt` set.
  **A headless render shows the cards compositing over V1 with alpha** (`spikes/results/resolve_render_sheet.png`).
- A 10 px stroke fills narrow letter apertures (the "C" in Arial Black). That's a style knob
  (`captions.stroke_px`).

## Decision

Pre-rendered alpha band clips: one per caption card on V4, Pillow plus `prores_ks`, a process pool, cached by
hash of (text, style, timing, fps). Positioned with `Tilt` in Resolve and overlay `y` in FFmpeg. Pillow
(HPND, ~5 MB) becomes a runtime dependency in M1.5. Fonts come from the style pack or the system, never
downloaded silently.
