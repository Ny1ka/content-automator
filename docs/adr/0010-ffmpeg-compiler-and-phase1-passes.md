# ADR 0010: FFmpeg compiler and Phase 1 passes (M1.5)

- Status: accepted
- Date: 2026-12-19 · Code: `ai-clipper/passes/`, `ai-clipper/compile/ffmpeg.py`, `ai-clipper/styles/builtin/`

## Decisions

1. **Passes are pure `(IR, PassContext) -> IR` functions.** Each one re-validates the IR through
   `with_items`, so a pass can never emit overlaps, out-of-range sources or captions whose words fall
   outside the card. Every item carries provenance: the pass, the style rule, and the inputs (keep
   range, trigger reason, scene).
2. **Pass 1 (trim)** calls the legacy `build_keep_ranges` unchanged, with the index's legacy
   silences. Seconds become frames once, at the source rate. Record time is the integer-frame sum of
   the kept durations.
3. **Pass 3 (layout).** `facecam_top` (9:16): the facecam crop goes in the top 38% and the screen
   crop below it, shifted away from the facecam column. Full-camera scenes are fitted (`contain`)
   over a blurred fill, because a 9:16 crop of two people sitting far apart cuts both of them in half.
   `square_pip` (1:1): the screen fills the frame and the facecam is a 40%-wide PiP in its own corner.
4. **Pass 4 (zoom).** Triggers are loud spikes and strong cue phrases. Zooms are rate-limited by
   minimum gap and per-minute cap, and target the facecam layer (V2) when one is on screen.
   **Pass 5 (captions):** 3–4 words or up to N characters per card, broken at pauses and cuts.
   Emphasis goes on cue words and on words at least 6 LU above the window's median loudness.
   **Pass 7 (SFX):** a whoosh or pop on each zoom, rate-limited. The built-ins are generated with
   FFmpeg on first use (no binary assets). **Pass 9:** saturation and LUT effects, plus the LUFS target.
5. **The FFmpeg compiler builds one filtergraph.** Each V1 clip is a seeked input and becomes a
   segment: a black base, then the V1 layer, then the V2 layer. Zooms run per layer through
   `zoompan d=1` with a global-time expression (ADR 0004), so a zoom that spans a cut stays
   continuous. Segments are concatenated, then `eq` applies color, caption PNG bands (Pillow,
   ADR 0005) overlay with `enable=between(t,…)`, SFX go through `adelay` into `amix`
   (`normalize=0`), and `loudnorm` sets the level. Encoding is `h264_videotoolbox`.
6. **Hand-written presets** `shorts_9x16` and `shorts_1x1` use the Phase 4 `style.json` schema
   (a subset) so Learn Style can write the same files later.

## Not yet

- Caption pop animation (cards are static), music (Pass 8, Phase 3), media inserts (Pass 6,
  Phase 5), two-pass loudnorm.
