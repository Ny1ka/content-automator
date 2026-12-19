# ADR 0008: capabilities.json (spike g)

- Status: accepted
- Date: 2026-12-19 · Probe: `ai-clipper/spikes/g_capabilities/probe.py` (run; output in `ai-clipper/spikes/results/capabilities.json`)

## Decision

At daemon startup (and on demand), write `~/Library/Application Support/content-automator/capabilities.json`
with `schema_version`, `machine`, `ffmpeg`, `resolve`, `ai` and `tools` sections. Features check
**capabilities, not versions**. Examples: captions need `ffmpeg.encoders.prores_ks`; the FFmpeg
compiler needs `ffmpeg.encoders.h264_videotoolbox`; the Resolve compiler needs
`resolve.api_connect.ok`; Tier 1 needs `ai.apple_foundation_models.available` (once measurable).

Rules learned from this Mac:
- Check that tools **execute**, not just that they exist. ffmpeg exists here but fails at dyld load; the
  probe reports the missing library and the fix (`brew upgrade ffmpeg`).
- Record filter availability: libass, drawtext and freetype are absent here, which drove ADR 0005.
- Resolve API presence is recorded via `dir()`; behavior is verified by spikes or contract tests, never
  assumed from presence.
- The probe is read-only and never changes Resolve state.

## First measured baseline (this Mac)

M3 Pro · 36 GB · 11 cores · macOS 26.5.2 · 66 GB free · Resolve 21.0.3 (closed; scripting pref Local;
WI plugin root missing) · ffmpeg 8.1.2 (broken link; VideoToolbox and ProRes encoders present; no
libass/drawtext) · FoundationModels and Vision frameworks present · Xcode 15.4 · whisper
tiny/small/medium cached · no yt-dlp, no mlx.
