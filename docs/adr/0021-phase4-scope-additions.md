# ADR 0021: Phase 4 scope additions from the gap check

Status: accepted for the wider measurements; B–E proposed (they need Nyika's approval).
Date: 2026-12-21. Research: `docs/research/phase4-gap-check.md`.

## Context

Before Phase 4, Nyika asked whether the spec misses anything that would make reference-style editing
more accurate or faster without an AI subscription. The check found that the measurement-first design
matches the market. It also found two gaps: clip-picking accuracy (M3.5: 27% precision) and audio events.

## Decision

1. **References are the only style source.** A preset's style comes from the reference videos (links
   or files) the user gives it, and adapts to whatever is given. The user's own past edits are not a
   source or a baseline. Nyika decided this on 2026-12-21, so the draft idea of reading CapCut projects
   was dropped.
2. **Wider M4.2 measurements on references:** caption animation and font match, transition types,
   trigger timing relative to words, loudness and laughs, the pacing curve with hook density, and
   beat-cut alignment.
3. **Proposed, not adopted:** Apple SoundAnalysis audio events (B), parakeet-mlx ASR (C), TransNetV2
   (D) and sherpa-onnx diarization (E). Each is a new model under CLAUDE.md, so each waits for Nyika.

## Consequences

- `style.json` gains `transitions` and `provenance` (per value: builtin, hand or measured).
- Until B is approved, Detect Clips keeps its current signals.
