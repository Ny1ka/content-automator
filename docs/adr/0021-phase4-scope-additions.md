# ADR 0021: Phase 4 scope additions from the gap check

Status: accepted for A and the "added to scope" list; B–E proposed (they need Nyika's approval).
Date: 2026-12-21. Research: `docs/research/phase4-gap-check.md`.

## Context

Before Phase 4, Nyika asked whether the spec misses anything that would make reference-style editing
more accurate or faster without an AI subscription. The check found that the measurement-first design
matches the market. It also found two gaps: clip-picking accuracy (M3.5: 27% precision, with no
labels to tune on) and audio events.

## Decision

1. **Project-file analyzer (M4.2).** Learn Style also accepts the user's own editor projects, starting
   with CapCut drafts (`draft_info.json`), and reads exact cut, zoom, caption, transition and audio
   parameters. It runs only on a folder the user selects, reads locally and changes nothing.
   It also exports VOD→clip source ranges as labels for the Detect Clips eval.
2. **Wider M4.2 measurements:** caption animation and font match, transition types, trigger timing
   relative to words, loudness and laughs, the pacing curve with hook density, and beat-cut alignment.
3. **Proposed, not adopted:** Apple SoundAnalysis audio events (B), parakeet-mlx ASR (C), TransNetV2
   (D) and sherpa-onnx diarization (E). Each is a new model under CLAUDE.md, so each waits for Nyika.

## Consequences

- `style.json` gains `transitions` and `provenance` (where each value came from: project file, measured
  or hand-set). Pixel measurement remains the path for references downloaded from links.
- Until B is approved, Detect Clips keeps its current signals.
