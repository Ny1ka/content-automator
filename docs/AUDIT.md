# Audit: the repo at the start of v2 (M0.1)

Date: 2026-12-19 · Branch: `phase-0/foundation` · Base: `b18a5e0` plus the WIP commit `2a5581c`
Scope: every file under `ai-clipper/`, plus the root `README.md`. Compared against `docs/MASTER_PROMPT.md`.

## 1. What exists

About 3,900 lines of Python in `ai-clipper/`, organized as three "layers". Tests are standalone
scripts. There is no test runner, lint, typecheck, CI or packaging.

| Area | Files | What it does | State |
|---|---|---|---|
| Layer 1: transcription | `transcription/{transcribe,audio,silence,cache,types}.py` | faster-whisper word timestamps in 20-min chunks with 15 s overlap. ffmpeg `silencedetect` coarse pass (-30 dB / 6 s) and a voice-band pass (200–3000 Hz, -34 dB / 0.1 s). JSON cache keyed by path+size+mtime. | Works; validated on a real 2h8m VOD (PHASE1_REPORT). `medium` runs at ~3× realtime on CPU. |
| Layer 2: analysis | `analysis/{client,schemas,anthropic_backend,gemini_backend,cache,transcript_format}.py`, `config/prompts/*_v1.md` | Modes A (segments), B (clip candidates, 20-min sliding windows plus overlap dedupe), C (find a described moment), D (off-topic ranges with a cut/review policy enforced in code). Pydantic validation with retries; failures logged; per-window cache. | Works, but **cloud-only** (Anthropic or Gemini key required). |
| Layer 3: cutting | `cutting/keep_ranges.py`, `cutting/decision.py` | Deterministic cut points: word gaps are primary, audio energy only nudges boundaries. Two modes: `silence` (dead-air removal) and `tighten` (compress 0.4–2.5 s gaps, keep beats, voice guard). `decision.py` subtracts Mode D cuts, snaps them to word edges, builds markers and a report, and maps source time to timeline time. | Solid and well documented. Constants are tuned (do not touch without an eval). |
| Execution | `execution/{backend,mock_backend,resolve_backend,ffmpeg_backend,tools,types,resolve_env}.py` | `ResolveBackend` Protocol (10 ops), an in-memory mock, a real backend (cut + render, with fades done by an ffmpeg post-pass), and an ffmpeg trim/concat renderer. | The real backend implements only `create_timeline`/`import_media`/`cut_segments`/`add_fade`/`export`; the rest raise `NotImplementedError`. |
| Resolve scripts | `execution/resolve_scripts/{01_cut_segments,03_reframe,04_named_clips}.py` | Run from Resolve's Workspace › Scripts menu (they need the injected `bmd`). 01 appends keep ranges in batches of 200 and adds markers. 03 tries `SmartReframe()` (still unverified). | 01 is used for real edits. 03 is unverified. |
| CLIs | `cli/*.py`, `make_ranking_edit.sh` | transcribe, analyze (a/b/d), find_clips (c), build_keep_ranges, build_decision, ffmpeg_cut, render (Resolve). | Each one patches `sys.path`. No single entry point. |
| Eval | `eval/expected/stream_vod_2026-07-18.{json,md}`, `score_segments.py`, `score_clips.py`, `smoke_test_*.py`, `decisions/*.json` | Hand labels for one VOD (3 segments, 4 clip topics, coverage only). Scoring prints to stdout and writes no results file. | The labeled VOD `stream_vod_2026-07-18.mp4` is **not** in `eval/vods/` on this Mac. The two VODs present are unlabeled. |

## 2. What to reuse (and how)

- **Transcription:** keep as is. In the Index stage (M1.2) it becomes the "transcript" artifact. Re-key its
  cache onto the content hash used by `index/<vod_hash>/` (see the risks below). `mlx-whisper` gets an
  evaluation in an ADR (M1.2).
- **`keep_ranges.py`:** keep its behavior and constants byte for byte. It becomes Pass 1 (Trim). It needs an
  adapter that turns `keep_ranges` (float seconds) into IR `clip_…` items in rational frames. Round once, at
  the adapter boundary.
- **`decision.py`:** `snap_to_word_edges`, `subtract` and `TimelineMap` are exactly what Pass 2 (Structure:
  remove off-topic stretches) and Polish ripple need. Lift them into the pass, then delete the duplicates
  later.
- **Analysis schemas and validation discipline:** keep. Mode D's "policy enforced in code, never trusted
  from the prompt" pattern (`_enforce_cut_policy`) is the template for every Model Router task. Mode B
  becomes "rank candidates" (§7.4). Its `ClipType` enum (funny/informational/wholesome/sad/scary) must
  grow to the spec's types (funny/crazy/cool/wholesome/informational/trend-edit).
- **Cloud backends:** keep as Tier 3 (opt-in, off by default).
- **`MockResolveBackend`:** keep as the contract-test double. Its op surface becomes the compiler's
  target, not the planner's.
- **`01_cut_segments.py` knowledge:** batching of 200, marker frame-collision nudging, the
  timeline-vs-clip fps distinction, and the AddMarker start-frame retry. All of these move into
  `resolve_api/`.
- **Prompts:** keep `_v1` files frozen. New prompts get new version suffixes.

## 3. Gaps vs. the master prompt

| Spec | Today | Gap |
|---|---|---|
| §1.5 zero paid/network AI by default | Analysis needs `ANTHROPIC_API_KEY` or `GEMINI_API_KEY`; `_resolve_provider` raises without one. | **Blocking.** Needs a Model Router with Tier 0 heuristics plus on-device tiers, and cloud made opt-in. |
| §5 ≤ 3k-token prompts | Modes A/C send the *whole* transcript; B/D send 20-min windows (~4–6k words). | Prompts must be redesigned around code-prepared candidates (new prompt versions). |
| §6 Edit IR (rational time, ids, provenance, versions) | Float-second `keep_ranges` rounded to 3 dp; fps is a float; no ids/provenance/versions. | New `edit_ir/` package (M1.1). |
| §6.3 single `resolve_api/` module, typed errors, `capabilities.json` | Resolve calls live in `resolve_backend.py` *and* 3 scripts; `resolve_backend` imports `DaVinciResolveScript` at import time; return values partly checked. | New `resolve_api/` (M2.1). The scripts stay as manual tools until replaced. |
| §7.1 Index (proxy, audio events, shots, OCR, faces, embeddings, Twitch) | Transcript plus silences only. | Most of M1.2 and M3.1. |
| §7.3 style packs / Learn Style | None. | Phase 4. |
| §7.5 passes 2–10 | Trim only (plus fades via ffmpeg). | Phases 1, 3–5. |
| §7.7 panel, daemon, job queue | None. Everything is a one-shot CLI. | Phases 1–2. |
| §7.8 Polish | None. | Phase 6. |
| §8 bench, NFR numbers | Only the transcription timing in PHASE1_REPORT (~48 min for 2h8m with `medium` on CPU). | `bench/` (M1.6). **Index target (3h VOD ≤ 30 min) is not met** by today's transcriber. |
| §9 tests | 2 smoke scripts with a hand-rolled `check()`. The transcription one downloads whisper models and needs ffmpeg. | pytest/hypothesis/golden/contract suites (M0.2 onward). |
| §10 tooling | `pyproject.toml` has no dependencies; `requirements.txt` holds pins; no ruff/pyright/pre-commit/CI. | M0.2. |
| Logging | `print`/stderr progress lines. | Structured JSONL job logs (M1.3). |
| Config | Constants scattered per module (intentionally commented). | pydantic-settings (M1.3), with tuned constants kept where they are. |
| Render | libx264 software encode. | VideoToolbox for the FFmpeg compiler (M1.5). |

## 4. Risks and defects found

1. **(Resolved 2026-12-19 by `brew upgrade ffmpeg` → 9.1.)** **This Mac's ffmpeg was broken.** `/opt/homebrew/bin/ffmpeg` (8.1.2_1) links `libx265.216.dylib`, but
   `opt/x265` now points at 4.3, so every ffmpeg/ffprobe call fails at load. Transcription, silence
   detection and both renderers are down until `brew upgrade ffmpeg` (or `brew reinstall ffmpeg`).
   Spikes worked around it with `DYLD_LIBRARY_PATH=/opt/homebrew/Cellar/x265/4.2/lib`. The engine
   should probe ffmpeg at startup and say this plainly (M1.3).
2. **(Resolved: it is Studio, ADR 0002.)** **Resolve here is 21.0.3, and the edition was unconfirmed.** The spec targets Studio 21.1+ (21.1 made
   advanced scripting Studio-only). Workflow Integration plugins are Studio-only. Spike (a) records what
   this install allows.
3. **Xcode SDK is 14.5** (`xcrun --show-sdk-version`), while the OS is 26.5. A Swift helper that imports
   `FoundationModels`/new Vision APIs cannot be compiled until Xcode 26 is installed. This affects spike (e)
   only if the Python SDK route fails.
4. **The cache key uses path+size+mtime** (`transcription/cache.py`). Moving or renaming a VOD forces a
   ~50 min re-transcribe, and the cache lives in the repo (`eval/cache/`). §7.1 wants content-hash keys
   under `index/<vod_hash>/`. Plan: a fast partial hash (size + first/middle/last 4 MB), which keeps the
   speed win and survives renames. Each index-stage cache has its own parameter key (as
   `get_voice_silences` already does).
5. **The same cache is keyed two ways.** `build_keep_ranges_cli` keys energy silences by a hash of the
   *path only* (`_energy_cache_path`), so an edited file at the same path returns stale silences.
6. **Float time.** `keep_ranges` rounds to 3 dp and Resolve frames are computed per range with
   `round(sec*fps)`. That is fine per range, but at 59.94 fps 1 ms is 0.06 frame, so ranges can land
   ±1 frame. The IR's rational time fixes this.
7. **Hard-coded user path** in `01_cut_segments.py` (`~/nyikacode/content-automator/...` fallback when
   `__file__` is undefined).
8. **Import-time side effects:** `execution/resolve_backend.py` mutates `sys.path`/env and imports the
   Resolve module on import. `common/env.py` loads `.env` on import.
9. **`smoke_test_transcription.py` downloads whisper `tiny` and `small`** on first run (a network call,
   ~500 MB). It must be marked as an integration test, kept out of CI.
10. **Eval coverage is thin:** one labeled VOD, coverage-only, and that VOD is missing locally. Precision,
    recall and F1 (§9) need new labels from Nyika.
11. **`yt-dlp` is not installed.** Learn Style needs it (Phase 4); it is a user-consented runtime
    dependency.
12. **Disk:** 63 GB free. Proxies, index artifacts and an optional ~2–4 GB VLM fit, but per-VOD index size
    must be reported (bench).

13. **Unpinned PyAV breaks transcription.** faster-whisper 1.2.1 calls `av.open(metadata_errors=...)`,
    which PyAV 19 removed. A fresh resolve picks av 19.1 and every transcription fails. Pinned
    `av==18.0.0` (the version the Phase 1 gate ran on) in M0.2.
14. **Stale assertion in `smoke_test_transcription.py`.** It expected 2 silences from `transcribe()`
    on a fixture with 3 s and 4 s gaps, but the default coarse pass was retuned to 6 s on 2026-07-21. The
    test failed before v2 work began. Fixed in M0.2 to assert that the default pass is attached.
15. **Legacy typing:** pyright in basic mode reports 19 findings in pre-v2 modules (TypedDict list
    invariance, the untyped Resolve module, `object`-typed registries). None is a runtime bug.
    Pyright covers v2 packages (strict) and `tests/`. A legacy file joins it when it is next
    changed for a real reason.

## 5. Environment baseline (this Mac)

| Item | Value |
|---|---|
| Machine | Apple M3 Pro, 11 CPU cores, 36 GB RAM |
| OS | macOS 26.5.2 (25F84) |
| Resolve | DaVinci Resolve 21.0.3 (build 21.0.30007); edition confirmed by spike (a) |
| Python | 3.13.0 (`ai-clipper/.venv`), `uv` 0.11.17 |
| Node / pnpm | Node 25.8.1, pnpm present |
| Xcode | Installed, SDK 14.5 (too old for FoundationModels) |
| ffmpeg | 8.1.2 (broken dylib link, see risk 1) |
| Frameworks on OS | `FoundationModels.framework`, `Vision.framework` present |
| Free disk | 63 GB |

Measured numbers (spike timings, model speeds) are in the spike ADRs (`docs/adr/0002`–`0008`) and in
the CHECKPOINT 0 summary.
