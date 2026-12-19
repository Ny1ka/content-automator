# ADR 0012: IR → Resolve timeline (M2.2)

- Status: accepted (measured on Studio 21.0.3, 2026-12-19)
- Code: `ai-clipper/compile/resolve.py`; tests: `ai-clipper/tests/test_compile_resolve.py`
- Probes (kept out of the repo): a position-encoded gradient rendered through every transform, a Fusion
  timing probe, and Resolve vs FFmpeg renders of the same IR (synthetic and the real checkpoint VOD).

## Decision

- **Bins** `CA/Source`, `CA/Inserts`, `CA/SFX`, `CA/Music`, `CA/Captions`; media reused by file path.
- **Timeline** `<deliverable>_v{n}` with its own rate and resolution (ADR 0002), V1–V5 and A1–A3 named
  by the track map. An existing timeline is never overwritten unless `replace=True` (`TimelineExists`).
- **Layers** (crop + placement + fit) are native Inspector properties computed by `layer_props`,
  using the model measured below. The layer stays editable in the Inspector.
- **Zooms:** the target layer is split at the zoom bounds and each piece gets a Fusion Transform with
  keyed `Size` about the anchor (`Pivot`). This applies to punch zooms too: Inspector zoom is already used by
  the layout, and stacking a second static zoom about an anchor needs the anchor-point properties we
  haven't measured. This supersedes ADR 0004 decision 1 for now.
- **Full-camera scenes** (`fit=contain, background=blur`): a cover-scaled copy on V1 with a Fusion
  Blur + Gain fill, the contained picture on V2 (V2 is free there; if not, the fill is skipped with a warning).
- **Captions:** the Pillow cards (ADR 0005) are encoded to alpha ProRes 4444 clips of exactly the card
  length and placed on V4 with `Tilt`.
- **SFX** on A2 as whole clips (`mediaType` audio).
- **Effects:** saturation → `SetCDL` saturation, LUT → `SetLUT`, on every V1/V2 item.
- **Not available from the API yet, reported in `warnings`:** clip/SFX gain, fades, loudness
  normalization, duck/volume effects, inserts, music, graphics.
- **Mapping:** every item carries an item marker whose customData is its IR id (`clip_…|zoom_…` on a
  zoomed piece), plus `v{n}.map.json` beside the IR (ADR 0003).
- `ca build … --resolve [--resolve-project NAME] [--render-with resolve]`. If Resolve is closed, it
  launches `Resolve -nogui` and quits it afterwards.

## Measured transform model (Studio 21.0.3)

| Quantity | Behaviour |
|---|---|
| Default fit | scale `s0 = min(W/src_w, H/src_h)`, centred (fitted size `fw × fh`) |
| `Crop*` | fitted pixels, applied before zoom, no recentring |
| `ZoomX/Y` | about the frame centre |
| `Pan` | applied after zoom; moves `Pan × fw / W` px right |
| `Tilt` | applied after zoom; moves `Tilt × fh / H` px **up** |
| Fusion comp time | **source** frames from the item's first frame (a 60 fps item on a 30 fps timeline reaches comp frame 30 at timeline frame 15) |
| Fusion spline | linear between keys, so eased ramps are sampled every 2 frames |

Verified on width-fit sources (16:9 into 9:16, 1:1 and 16:9). Height-fit sources (e.g. 4:3 into 16:9)
follow the same formulas but haven't been rendered yet.

## Evidence

- Synthetic 9:16 facecam-top build, Resolve render vs FFmpeg render of the same IR, compared on edge
  maps: best alignment within ±2 px in both layers at 30 frames in, mid-zoom, and near the end.
  This is pinned by `test_resolve_render_matches_ffmpeg_geometry`.
- Real checkpoint clip c02: identical frame count (1602). The facecam zoom scale matches exactly
  (1.00 after alignment). Facecam levels match the source (1/10/50/90/99th percentiles within 1).
- Build in Resolve: 4.3 s for 43 items; Resolve render of the 26.7 s short: 9.2 s. FFmpeg: 8.5 s.

## Fixes found on the way (FFmpeg compiler)

- `crop` now uses `exact=1`. Before, it rounded x/y down to even source pixels, which put the facecam
  layer about 5 px off. The CHECKPOINT 1 renders predate this fix.
- Output is tagged BT.709 (`-colorspace/-color_primaries/-color_trc bt709, -color_range tv`).

## Notes

- An untagged synthetic H.264 source is read differently by Resolve and by FFmpeg (BT.709 vs BT.601),
  so pixel tests compare edges, not colours. Real OBS VODs are tagged BT.709 and match.
- The compiler doesn't change project colour settings. In a non-colour-managed project (YRGB), the
  timeline/output colour-space settings had no measurable effect on these renders.
