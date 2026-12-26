# ADR 0023: Measuring reference videos

- Status: accepted (2026-12-21).
- Code: `ai-clipper/styles/measure/` (`reference.py`, `layout.py`, `motion.py` + `motion_helper/main.swift`,
  `verify.py`, `cuts.py`, `captions.py`, `audio.py`, `color.py`, `measure.py`). CLI: `engine measure <videos…>`.
  Eval: `uv run python -m eval.m42_measure_eval RENDER IR […]`, results in `eval/results/m42_measure.md`.

## Context

M4.2 turns 1–10 reference videos into numbers a preset can use: cut rate, zooms, captions, layout, audio
and SFX, colour and loudness (spec §7.3 step 2). References are the only source of style (ADR 0021).
The numbers must be right for any creator's videos, so they're checked against edits whose truth is known.
Two shorts the engine built from the same 50 s window serve as ground truth: Vertical short (facecam on
top, smooth zooms, Arial Black captions) and Square short (picture-in-picture facecam, punch zooms on it,
Impact captions). Every item's time, scale and style is in their IR.

## Decision

A reference is indexed by the same pipeline as a VOD, with its own settings: 30 fps, 960 px tall,
Whisper small, accurate OCR 6 times a second, no Twitch or segment stages. Indexes live in
`references/` in the data folder. On top of that, three more files are written:
- `layout_ref.json`
- `motion.jsonl`, from a new Swift helper running Vision homographic registration per band on the
  540 px wide proxy. It has a `--width` option, but registering at 360 px lost a zoom and the jump cut
  and let page changes through as cuts.
- `frames.json`, FFmpeg `signalstats` per frame

No new dependency, model or network call.

- **Layout.** Faces come from the Vision stage.
  - A facecam strip is found by where activity changes just below the face. On the Vertical short this
    gives a split at 0.381 (truth 0.38).
  - A small face off to one side means a PiP (`square_pip` for a 1:1 reference).
- **Zooms: registration finds, pixels check.** Registration runs on several bands: the whole frame,
  the thirds, each side of a split, or a box 2.5 face-heights wide around a PiP face. A zoom on one part
  shows in the band that holds it.
  - Smooth zooms are runs of same-sign scale steps. The weak head and tail are trimmed so drift doesn't
    dilute the rate.
  - Steps must be a similarity, with h normalized by h[8]. Page changes register as sheared,
    stretched fits.
  - Vision breaks on big one-frame jumps: a 1.25× punch reads as a sheared mess. So every zoom is
    checked on the frames themselves (`verify.py`):
    - zoom the earlier frame by s, line them up by phase correlation, and compare (NCC)
    - keep the zoom when some s explains the band much better than a plain shift (≥ 0.8, and ≥ 0.1
      better)
  - Punches come from rows where a band jumped without registering cleanly. Pixels measure the factor;
    registration reads about 4% low.
- **Cuts.** Three sources, merged within 0.2 s:
  - FFmpeg's scene cuts
  - luma spikes
  - every band failing to register

  Then:
  - With a facecam, a change while the facecam holds still is the screen changing (a page, a menu),
    not an edit, so it's dropped.
  - Jump cuts on a still shot are a small luma bump plus a one-frame jump of the person inside the
    facecam.
  - A small PiP facecam barely moves at a jump cut, so its pixels are checked too: a one-frame change
    3.5× its ±0.5 s median and 3× both neighbouring frames, at a pause in the voice. Cutting dead air is
    what a jump cut is for. A frame the stream dropped mid-sentence, or a page turning over several
    frames, changes the facecam box the same way but fails one of the two.
  - Frames inside a confirmed zoom are not cuts.
  - A fade is a change spread over 4+ frames in every layout band that changed. A caption popping in
    on a cut spreads the change in its own band only.
- **Captions.**
  - **Which text counts.** OCR lines whose words are spoken nearby, in the captions' band and case.
    Text that stays put longer than a card is UI.
  - **Cards.** Samples join one card when their letters match (OCR drops spaces: "NOT AS" / "NOTAS").
  - **Words per card.** The most common count. OCR-merged words are split by what was said.
  - **Font and size.** Fill pixels are bright pixels next to the dark stroke that differ from a median
    background plate. Each installed font draws the OCR'd text at the fill's ink height. The best
    overlap names the font, and that font's ink height per px gives `size_px`.
  - **Colours.** A vote in coarse bins, then the mean of the winning bin. The accent is taken from the
    purest half of saturated pixels.
  - **Pop-in.** OCR every fifth frame rarely lands inside a 4-frame pop, so it's read from the pixels:
    the frame a card appears in changes the caption band, and a card that grows in keeps changing it for
    two more frames by at least a quarter as much. A card that cuts in doesn't.
- **Audio.** Loudness is read from the file itself (`audio.wav` is 16 kHz mono). SFX use the
  SoundAnalysis classes of ADR 0022. Music share comes from the classifier, and beat alignment from
  `passes.beats`.
  - **Repeated effects** (`repeats.py`). An editor reuses one sample for every zoom, so the original
    audio (48 kHz) around each pair of zoom starts is whitened-cross-correlated (GCC-PHAT). A peak within
    ±50 ms of lag zero, 12 standard deviations over the correlation 80–300 ms away, is the same sound at
    both. The spread is taken near zero because the window taper makes the correlation swing widest
    there; over all lags, independent noise scored 9–10 and passed.
    - Independent noise peaks at 8 at most. Random moment pairs on the eval renders reach 12 0.8–1.6% of
      the time. A pop at two zooms scores 18–23, even with each zoom start a frame off.
    - Which effect it is: each available effect's normalized matched filter at the matched zooms. The
      best one becomes `sfx.on_zoom`. A reference with its own sample still gets the nearest.
    - The share of zooms with a repeat counts toward `triggers.sfx` alongside the classifier.
- **Across references** (`aggregate`): numbers take the median with min and max, and choices take the
  most common value. `style_patch` maps only what was measured onto StylePack fields. The rest stays as
  the base preset.
  - Caps like words per card and max chars come from the most common value or the maximum, since cards
    end early at pauses.
  - The minimum gap between zooms is half the shortest gaps seen.
  - SFX turn on only when recognized effects line up with zooms.

## Results (eval/results/m42_measure.md)

| | Vertical short (truth) | Square short (truth) |
|---|---|---|
| Zoom-ins found | 3/3, 0 false | 3/3, 0 false |
| Zoom scale | 1.18 (1.2), smooth | 1.25 (1.25), punch |
| In / out / hold | 0.13 / 0.27 / 1.63 s (0.15 / 0.25 / 1.6) | punch / punch / 1.2 s (1.2) |
| Cuts | 1/1 (the jump cut), 0 false | 1/1 (the jump cut, from pixels), 0 false |
| Layout | facecam_top, split 0.38 (0.38) | square_pip |
| Captions | 3 words, y 0.70, 81 px (84), Arial Black, upper, #FBD602 (#FFD400) | 4 words, y 0.82, 72 px (72), Impact, upper, #4BD3FE (#4FD1FF) |
| Caption pop | pop: 12 of 12 cards grew in (pop) | none: 1 of 11 (none) |
| Effects at zooms | whoosh under speech: not found | pop at 3/3 zooms, named "pop" (pop) |
| Loudness | −14.1 LUFS (−14) | −14.0 LUFS (−14) |

These are the second truth renders (`m42truth2`), compiled after the pop-in and loudness fixes below.
Pack fields equal to the preset: 21/34 and 28/34. On the first renders, without pop, all three readings
of pop-in stayed under 0.1.

A 50 s reference takes about 3 minutes from scratch (OCR and motion registration are most of it). A cached
reference re-measures in seconds.

## Limits

- **Effects far under the voice.** `eval/results/sfx_under_speech.md` mixes each builtin effect under
  four minutes of real speech:
  - Down to 12 dB under the voice, both effects are found at 60–100% of events, depending on how many
    there are. At 18 dB under, it's 10–67%. Without the effect, nothing is found.
  - From five events up, the match uses every event at once (leave-one-out, coherence-weighted;
    `repeats.coherent`).
  - Learn Style pools events across references, because a creator reuses one sample in every video.
  - The whoosh on the truth renders above was missed because it sat about 22 dB under the voice: the
    builtin whoosh was 18 dB quieter than the pop. It's now 13 dB louder (`passes/context.py`, recipe
    v2), so new edits carry an audible whoosh. The classifier hears in-game clicks as effects, so only
    zoom-aligned hits count.
- **A jump cut away from a pause, on a still screen, is missed.** The pixel check needs the voice to
  pause there. A creator who cuts mid-word with no camera motion leaves nothing to see but the luma
  bump.
- Repeats need two or more zooms with the same sample at the same offset. Effects on other events
  (inserts, captions) are M4.3.
- Smooth zoom scale reads about 2% low (1.18 vs 1.2). In/out times are ±1 frame at 30 fps.
- Zoom detection assumes the zoom is centred on a band, or a shift away from that. Rotation, whip pans
  and speed ramps aren't measured. Transitions other than cut, dip and fade aren't classified.
- The truth renders came from the engine's own presets and fonts. A reference from the wild with fonts
  not installed here gets the nearest installed font. Real references are the human test
  (docs/HUMAN_TEST_PLAN.md).
- Fixed in the compiler along the way: captions now pop in (`cards.pop_filter`, a 0.12 s scale from
  0.8 in the FFmpeg overlay and baked into each Resolve caption clip). Finished renders get a plain
  gain trim to the target loudness, capped at −1 dBTP (`compile.ffmpeg.trim_loudness`). They had
  landed 0.9 LU hot.

## Faster zoom checks (2026-12-26)

The first real `.pkg` install found a build stuck in its style check for minutes. The output was a
10 s clip of footage that moves every frame, so nearly every frame became a punch candidate. Each
candidate's `verify.fit` tried 41 factors both ways at full size, with fresh FFTs every time: up to 400
candidates at 0.4–1.3 s each. Gameplay moves constantly, so real VODs could hit the same thing.

`fit` now:
- reuses each pair's fixed-side spectrum and window;
- skips the sweep when a plain shift already matches above `1 − FIT_GAIN`, since no zoom could then
  pass;
- sweeps half-size frames coarse to fine (every 4th factor, then the best one's neighbours);
- measures the winning factor on the full frames, so `passes` and its thresholds are unchanged.

No constant changed. Results on fresh `m42` truth renders (`eval.m42_measure_eval`, the same renders,
cached index):

| | Old `fit` | New `fit` |
|---|---|---|
| Results | 3/3 zoom-ins and 1/1 cuts per render; scale 1.192 and 1.252 | Identical, line for line |
| Measure time, 9:16 / 1:1 | 19.5 s / 39.0 s | 13.5 s / 16.1 s |
| One fit, worst case (768×427 band) | 1.31 s | 0.11 s |
| The stuck build (candidate 1, AI on) | still in the check after 4 min | 45 s, done |
