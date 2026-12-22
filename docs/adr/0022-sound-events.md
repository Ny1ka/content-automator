# ADR 0022: Laughs, screams, gasps and cheers from Apple's built-in sound classifier

- Status: accepted (2026-12-21). Nyika approved the classifier (it counts as a new model under CLAUDE.md).
- Code: `ai-clipper/index/sound_helper/main.swift`, `index/sounds.py`, the `sounds` stage in `index/stages.py`,
  `engine/find.py` (`SOUND_WEIGHTS`), `engine/detect.py` (badges). Eval: `uv run python -m eval.sounds_eval`.

## Context

M3.5 measured Detect Clips precision at 27%, and the index had no idea what a laugh sounds like. Stream
highlights are mostly reactions, and reactions are mostly audible. The spec listed an audio classifier as
deferred (a YAMNet-class ONNX model, a new download).

## Decision

- Use SoundAnalysis' built-in `version1` classifier (303 classes). It ships with macOS 12+, runs on device
  and needs no download, no Python dependency, and no network. A small Swift helper (compiled once by
  `swiftc`, like the Vision helper) reads `audio.wav` in 1 s windows with a 0.5 s hop and prints the
  classes at confidence ≥ 0.15.
- An optional `sounds` index stage folds the classes into four kinds:
  - laugh: laughter, belly laugh, giggling, chuckle, snicker
  - scream: screaming, shout, yell, battle cry
  - gasp
  - cheer: cheering, applause, crowd

  It writes `sounds.npy` (per-second confidence per kind) and `sounds.json` (merged events). "sigh" is
  left out: on the ranking VOD it fired 447 times at ≥ 0.5, mostly on mic breathing.
- Tier 0 gets four signals with starting weights laugh 2.0, scream 1.5, gasp 0.8 and cheer 1.0. Detect Clips
  badges read "Laughing ×4" or "Screaming", and replace "Loud reaction" when they explain it.

## Results (142-min ranking VOD, this Mac)

- Classifier runtime: **46 s** for 142 min (about 185× real time). Detect Clips: 23 s end to end.
- Tier 0 top 15, judged blind (both lists were pooled and shuffled, then each pick judged by transcript on
  whether it stands alone as a short; `eval/judgements/sounds_ranking.json`):

| | Judged good | Top 5 |
|---|---|---|
| without sound signals | 4/15 | 4/5 |
| with sound signals | **10/15** | 4/5 |

## Limits

- One VOD, judged by Claude from transcripts (a laugh can't be heard in a transcript, which, if anything,
  undercounts the new picks). Nyika's review at the final test replaces this judgement. The weights and
  thresholds are starting values that this eval kept, not fitted ones.
- Laughs in a video the streamer reacts to count too. The classifier can't tell who laughed.
- Nothing here is tuned on Nyika's past edits (ADR 0021).

## Segment-label stability (the M3.5 open limit), re-checked

ADR 0020 said Tier 1 segment labels vary run to run. Re-measured on the ranking VOD: 3 fresh runs with an
empty AI cache, 18 segments each.
- **Chained labels** (the prompt names the previous segment's label, as shipped): all 18 segments identical
  in all 3 runs. 3 activities, 18/18 by Tier 1. 46–55 s per run.
- **Independent labels** (the previous line from measured words only): also identical across runs, but 2
  segments fell back to Tier 0 ("other"), which split the stream into 7 activities.

So the variation ADR 0020 saw came from the inputs changing between code versions, not from the model
sampling differently. Chaining stays, and voting isn't needed. The limit is closed.
