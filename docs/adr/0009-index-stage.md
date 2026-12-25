# ADR 0009: Index stage (M1.2)

- Status: accepted
- Date: 2026-12-19 · Code: `ai-clipper/index/` · Measured on the ranking VOD (HEVC 1080p60, 2 h 21 min, M3 Pro)

## Context

§7.1 asks for a once-per-VOD index: a proxy, the transcript, audio events, shots, OCR, faces and
embeddings, cached by content hash and resumable. Phase 1 may not add models or network calls without
Nyika's OK, so each stage uses tools that are already on the Mac (FFmpeg, numpy, Apple Vision).

## Decisions

1. **Stage runner.** `index/<vod_hash>/manifest.json` records each stage's version, params hash, status
   and summary. A stage is skipped when all of these hold: it is recorded as done, its version and
   params hash match, and its outputs still exist. Long stages also resume internally. The proxy
   resumes per segment, and vision resumes from the first frame with no result. Optional stages
   (vision, layout) can fail without failing the job.
2. **Proxy: 360p at 2 fps, made from keyframes only when that's enough.** Software HEVC decode beat
   VideoToolbox on this Mac (4.1 s vs 8.6 s per 60 s). This VOD has a keyframe every 0.47 s, so
   `-skip_frame nokey` gives 2 fps for about half the decode cost. 300 s segments run 4 at a time and
   are joined with stream-copy concat; each segment's duration is pinned in the concat list so a
   segment that comes out one frame short can't shift later timestamps. Measured: **122 s** for the
   full VOD (16,996 frames).
3. **Transcript: reuse, never re-run by surprise.** Lookup order: an explicit file, then the legacy
   cache (keyed on path + size + mtime), then any legacy transcript with the same file name and
   duration within 0.5 s, preferring the largest model. Whisper runs only if all of those miss.
   The ranking VOD's mtime had changed since it was transcribed, so only the third lookup found its
   cached `medium` transcript (19,725 words).
4. **Audio events are Tier 0 for now.** EBU R128 momentary loudness at 10 Hz comes from FFmpeg
   `ebur128`. "Loud spikes" are sections at least +8 LU above a 30 s rolling median and above
   −32 LUFS, lasting at least 0.3 s. Onsets come from spectral flux with an adaptive (median + MAD)
   threshold and a relative floor. **Deferred: a YAMNet-class audio classifier (laughter, screams,
   applause).** It needs a new model, so it waits for Nyika's OK.
5. **Silences** come from the legacy detectors, called unchanged on the source file, so Pass 1 gets
   the same inputs as before. I added `-vn` to the legacy energy detector because it was decoding the
   whole HEVC video just to read the audio. That doesn't change its output.
6. **Shots:** FFmpeg `scdet` (threshold 10) on the proxy. Cut times are accurate to ±0.5 s, which is
   enough for context windows. Resolve's scene-cut API stays an option for Phase 2.
7. **Vision: one Swift helper (`index/vision_helper/main.swift`) over Apple Vision.** It runs face
   rectangles on every frame, fast OCR every 4th frame, `VNClassifyImageRequest` labels every 4th
   frame, and `VNGenerateImageFeaturePrint` (768-d) on every frame. Feature prints are the Phase 1
   **visual embeddings**: they're built into macOS (0 MB) and good for similarity, outliers and
   shot grouping. **Deferred: CLIP/SigLIP-class text-image embeddings** for text search; that's a new
   model and needs Nyika's OK. The helper is compiled once per source hash into the data dir. It
   deep-copies each decoded frame so Vision work can't starve AVFoundation's decoder pool; that
   starvation caused a "Cannot Decode" failure about 2 h 16 min into the first real run. It also
   restarts the reader after a decode error. Measured: about 170 frames/s.
8. **Layout:** the facecam is the densest cluster of small, persistent faces. A radius-3 grid flood
   fill keeps two people side by side in one cluster. The zone is expanded and snapped to the frame
   edges. Each frame is `full_cam` (a face taller than 15% of the frame), `corner_cam` (a face in the
   zone) or `screen`. Majority smoothing over 4.5 s, with runs of at least 2 s, gives
   `layout.json` runs.

## Consequences

- No new dependencies beyond numpy, which was already installed. `swiftc` (Xcode CLT) is needed for
  the vision stage; without it, vision and layout are skipped and recorded as skipped.
- Twitch chat, viewer clips and markers (§7.1) are Phase 3 (M3.1). They need OAuth and network.
