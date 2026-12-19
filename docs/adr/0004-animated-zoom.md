# ADR 0004: Animated zooms (spike c, §6.2-1)

- Status: **proposed**. The pre-render path is measured. The two Resolve-native paths are pending a live run.
- Date: 2026-12-19 · Probes: `spikes/c_zoom/prerender_zoom.py` (run), `spikes/resolve_probe.py` steps `c_static_zoom_property`, `c_fusion_keyframed_zoom`

## Options

| Option | Accuracy | Speed | Editability in Resolve | Status |
|---|---|---|---|---|
| A. Static `ZoomX/ZoomY/Pan/Tilt` via `SetProperty` on a split item ("punch-in") | exact | instant | full (Inspector) | API documented; the probe sets and reads it back |
| B. Dynamic Zoom (`DynamicZoomEase`) | **not controllable**: only the ease is settable; the start/end rectangles have no API | n/a | yes | rejected for animated zooms |
| C. Fusion comp per item (`AddFusionComp` + keyframed Transform `Size`/`Center`) | exact keyframes, any easing | unknown (probe times `AddFusionComp`) | yes (Fusion page) | probe written |
| D. Pre-render the zoomed segment with ffmpeg | exact | **measured** | low (baked; can't re-trim the source) | works |

### Measured: option D (this Mac, M3 Pro)

- A 3 s 1080p60 segment zoomed 1.00→1.25 with smoothstep in 0.25 s, a hold, and an ease out, anchored
  top-right: **1.07–1.13 s** with `h264_videotoolbox` (≈ 2.7× realtime), **0.66–0.86 s** to ProRes 422
  via `prores_videotoolbox`.
- Verified numerically: a test-pattern bar 320 px wide reads 348 px at t = 0.1 s (z = 1.088),
  400 px across the hold (z = 1.25), and 353 px easing out.
- **Gotcha found:** ffmpeg `crop` evaluates `w`/`h` once at init, so a `crop+scale` zoom silently
  renders a *static* frame. Use `zoompan` with `d=1` and the `it` (input time) variable. The FFmpeg
  compiler and its tests must assert the measured zoom, not only "the command succeeded".

## Decision (proposed)

1. **Punch-in zooms (hard cuts to a scale)** are the most common stream-edit zoom. They become option A:
   split the A-roll item at the zoom boundaries and set static transform properties. They're native,
   instant and editable. This needs only the documented API.
2. **Animated zooms:** option C if the live probe shows `AddFusionComp` plus keyframes are reliable and
   cost ≲ 0.5 s per item. Otherwise option D, with the pre-rendered clip on V1 replacing that span (the
   IR keeps the zoom as data, so polish can regenerate it).
3. **The FFmpeg compiler** (headless shorts) uses the `zoompan` expression from this spike.

## Pending

Live probe results for A and C, plus Nyika's visual check of the Fusion zoom in the viewer.
