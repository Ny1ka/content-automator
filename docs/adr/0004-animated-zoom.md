# ADR 0004: Animated zooms (spike c, §6.2-1)

- Status: **accepted** (measured 2026-12-19; Resolve paths verified by headless render and pixel measurement)
- Probes: `spikes/c_zoom/prerender_zoom.py`, `spikes/resolve_probe.py`, `spikes/resolve_render_check.py`

## Evidence

| Option | Result |
|---|---|
| A. Static `ZoomX/ZoomY/Pan` via `SetProperty` | all `True`; read back 1.25/1.25/200; **render shows the punch-in** (bars 320 → 400 px, panned) |
| B. Dynamic Zoom | only `DynamicZoomEase` is settable (it was); start/end rectangles have no API. Rejected |
| C. Fusion comp + Transform | `AddFusionComp` 11 ms. **Static `Size 2.0` renders** (bars 320 → 640 px). **Keyframed `Size` renders** when keyed with `xf.Size = comp.BezierSpline(); xf.Size[f] = v` **without `comp.Lock()`** (1.0 → 2.0 measured across the ramp). With `Lock()` and `SetInput(name, v, t)`, values read back correctly but the **render is unzoomed** (silent failure) |
| D. Pre-render with ffmpeg | 3 s 1080p60 zoom in 1.07–1.13 s (VideoToolbox), numerically verified. `crop+scale` silently renders a static frame; `zoompan d=1` with `it` works |

## Decision

1. **Punch-in zooms** use option A: split the A-roll at the zoom bounds and set static transform properties.
   Native, instant, editable in the Inspector.
2. **Animated zooms** use option C: one Fusion comp per zoom item, MediaIn → Transform → MediaOut, with
   `Size`/`Center` splines keyed via `Input[frame]`. ~11 ms per item, editable on the Fusion page, nothing
   pre-rendered. The keyframe frame base (comp frames vs timeline rate) gets pinned down in the M2.2
   contract test.
3. **The FFmpeg compiler** (headless shorts) uses the `zoompan` expression from the spike.
4. Every compiler test asserts the **measured** zoom in rendered pixels, not API return values. Both silent
   failures found here (ffmpeg crop, Fusion Lock) returned success.
